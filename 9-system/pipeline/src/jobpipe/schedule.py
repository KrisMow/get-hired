"""The schedule: start the run wrapper every morning on the Candidate's computer.

  python -m jobpipe.schedule install   install (or update) the daily schedule
  python -m jobpipe.schedule remove    remove it
  python -m jobpipe.schedule show      what install would write and run; changes nothing

The time is `schedule.time` in 3-settings/run.md (local time). After changing it,
run install again. Dry run is not part of the schedule: every run reads
`dry_run` from 3-settings/run.md, so the Candidate switches it off there.

Each OS uses its own scheduler, for the current user only:
  Linux    a systemd user timer (~/.config/systemd/user/jobpipe-daily.timer),
           Persistent, so a morning the computer was off runs at the next boot.
           Without lingering (`loginctl enable-linger`) it runs only while logged in.
  macOS    a launchd agent (~/Library/LaunchAgents/local.jobpipe.daily.plist);
           a morning missed while asleep runs on wake. Output goes to 9-system/logs/schedule.log.
  Windows  a Task Scheduler task (jobpipe-daily), run while the user is logged on.

The scheduled run uses this interpreter (the vault's virtual environment). On
Linux and macOS it also gets the PATH (and JOBPIPE_AGENT_CMD, when set) of the
shell that ran install, so the agent command is found the same way. On Windows
the task runs with the user's own environment and the vault this code sits in: the
Harness's program must be on the user's PATH.

Install checks the Harness the run will start (jobpipe.harness): the one `agent:` in
3-settings/run.md names, or the only supported one on PATH. E003 when 3-settings/run.md
is missing or invalid; E004 when no Harness can be chosen (none or several on PATH,
or one that cannot enforce the privacy rules without `agent_privacy: unenforced`),
when its command is not on PATH, or when the OS scheduler refused.
"""

from __future__ import annotations

import argparse
import os
import plistlib
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from jobpipe import layout
from jobpipe.errors import ToolError
from jobpipe.harness import DRAFTS, agent_command, choose, supported
from jobpipe.settings import RunSettings, load_run_settings
from jobpipe.tool import Success, Tool, argument_parser
from jobpipe.vault import vault_root

SCHEDULE_NAME = "jobpipe-daily"
LAUNCHD_LABEL = "local.jobpipe.daily"
REMOVE_TIME = "00:00"  # any valid time: remove only needs the file names
SCHEDULE_LOG = f"{layout.LOGS}/schedule.log"
# Carried into the scheduled run when set in the shell that ran install.
CARRIED_ENV = ("JOBPIPE_AGENT_CMD",)


@dataclass
class Plan:
    platform: str
    time: str
    files: dict[Path, str] = field(default_factory=dict)
    install: list[list[str]] = field(default_factory=list)
    remove: list[list[str]] = field(default_factory=list)
    # Commands whose failure is expected (removing what is not there).
    tolerant: list[list[str]] = field(default_factory=list)

    def report(self, action: str) -> dict[str, Any]:
        return {
            "action": action, "platform": self.platform,
            "time": None if action == "remove" else self.time,
            "files": [str(path) for path in self.files],
            "commands": self.install if action != "remove" else self.remove,
        }


def schedule(args: argparse.Namespace) -> Success:
    vault = vault_root()
    # Removing needs no time, so a broken settings note never blocks it.
    settings = None if args.action == "remove" else load_run_settings(vault)
    plan = _plan(vault, settings.schedule_time if settings else REMOVE_TIME)
    if args.action == "show":
        return Success({**plan.report("show"),
                        "contents": {str(path): text for path, text in plan.files.items()}},
                       checks=["run_settings_read"])
    if args.action == "remove":
        for command in plan.remove:
            _call_scheduler(command, tolerate=command in plan.tolerant)
        for path in plan.files:
            path.unlink(missing_ok=True)
        if any(path.exists() for path in plan.files):
            raise RuntimeError("a schedule file is still there after remove")
        return Success(plan.report("remove"), checks=["schedule_removed"])

    assert settings is not None
    _check_agent_on_path(settings)
    (vault / SCHEDULE_LOG).parent.mkdir(parents=True, exist_ok=True)
    for path, text in plan.files.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")
    for command in plan.install:
        _call_scheduler(command, tolerate=command in plan.tolerant)
    if any(path.read_text(encoding="utf-8") != text for path, text in plan.files.items()):
        raise RuntimeError("a schedule file does not hold what install wrote")
    return Success(plan.report("install"),
                   checks=["run_settings_read", "agent_on_path", "scheduler_accepted"])


def _plan(vault: Path, time: str) -> Plan:
    platform = os.environ.get("JOBPIPE_PLATFORM") or sys.platform
    if platform.startswith("linux"):
        return _systemd(vault, time)
    if platform == "darwin":
        return _launchd(vault, time)
    if platform == "win32":
        return _task_scheduler(time)
    raise ToolError("E002", f"No scheduler is known for the platform {platform!r}.",
                    hint="Schedule `python -m jobpipe.run` by hand with the OS scheduler.")


def _systemd(vault: Path, time: str) -> Plan:
    units = Path.home() / ".config" / "systemd" / "user"
    service = "\n".join([
        "[Unit]",
        "Description=get-hired daily pipeline run",
        "",
        "[Service]",
        "Type=oneshot",
        f"WorkingDirectory={_systemd_escape(str(vault))}",  # a bare path, never quoted
        *(f"Environment={_systemd_quote(f'{key}={value}')}"
          for key, value in _run_environment(vault).items()),
        f"ExecStart={_systemd_quote(sys.executable)} -m jobpipe.run",
        "",
    ])
    timer = "\n".join([
        "[Unit]",
        "Description=Start the get-hired daily pipeline run every morning",
        "",
        "[Timer]",
        f"OnCalendar=*-*-* {time}:00",
        "Persistent=true",
        "",
        "[Install]",
        "WantedBy=timers.target",
        "",
    ])
    disable = ["systemctl", "--user", "disable", "--now", f"{SCHEDULE_NAME}.timer"]
    return Plan(
        platform="linux", time=time,
        files={units / f"{SCHEDULE_NAME}.service": service,
               units / f"{SCHEDULE_NAME}.timer": timer},
        install=[["systemctl", "--user", "daemon-reload"],
                 ["systemctl", "--user", "enable", "--now", f"{SCHEDULE_NAME}.timer"]],
        remove=[disable],
        tolerant=[disable],
    )


def _launchd(vault: Path, time: str) -> Plan:
    plist = Path.home() / "Library" / "LaunchAgents" / f"{LAUNCHD_LABEL}.plist"
    hour, minute = (int(part) for part in time.split(":"))
    log = str(vault / SCHEDULE_LOG)
    agent = plistlib.dumps({
        "Label": LAUNCHD_LABEL,
        "ProgramArguments": [sys.executable, "-m", "jobpipe.run"],
        "WorkingDirectory": str(vault),
        "EnvironmentVariables": _run_environment(vault),
        "StartCalendarInterval": {"Hour": hour, "Minute": minute},
        "StandardOutPath": log,
        "StandardErrorPath": log,
    }).decode("utf-8")
    unload = ["launchctl", "unload", str(plist)]
    return Plan(
        platform="darwin", time=time, files={plist: agent},
        # Unload first: launchd keeps the old schedule until the agent is reloaded.
        install=[unload, ["launchctl", "load", "-w", str(plist)]],
        remove=[unload], tolerant=[unload],
    )


def _task_scheduler(time: str) -> Plan:
    # The task runs with the user's own environment; the vault is the one this
    # code sits in (VAULT_PATH is not carried: /TR holds one command line only).
    command = f'"{sys.executable}" -m jobpipe.run'
    delete = ["schtasks", "/Delete", "/F", "/TN", SCHEDULE_NAME]
    return Plan(
        platform="win32", time=time,
        install=[["schtasks", "/Create", "/F", "/SC", "DAILY", "/ST", time,
                  "/TN", SCHEDULE_NAME, "/TR", command]],
        remove=[delete], tolerant=[delete],
    )


def _systemd_escape(value: str) -> str:
    # `%` starts a systemd specifier in every setting.
    return value.replace("%", "%%")


def _systemd_quote(value: str) -> str:
    escaped = _systemd_escape(value).replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def _run_environment(vault: Path) -> dict[str, str]:
    """What a scheduled run needs from the shell that ran install (Linux, macOS)."""
    carried = {key: os.environ[key] for key in CARRIED_ENV if os.environ.get(key)}
    return {"VAULT_PATH": str(vault), "PATH": os.environ.get("PATH", ""), **carried}


def _check_agent_on_path(settings: RunSettings) -> None:
    harness = choose(settings.agent, settings.agent_privacy)
    program = agent_command(harness, DRAFTS, settings.models[harness.name])[0]
    if shutil.which(program) is None:
        raise ToolError(
            "E004", f"The agent command {program!r} is not on PATH, so a scheduled run "
            "could not start it.", param="agent",
            hint=f"Install {harness.title}, or run install from a shell where `{program}` "
                 f"works. Supported: {supported()}.",
        )


def _call_scheduler(command: list[str], tolerate: bool = False) -> None:
    try:
        done = subprocess.run(command, capture_output=True, text=True, check=False)
    except FileNotFoundError as error:
        raise ToolError("E004", f"The OS scheduler command {command[0]!r} was not found.",
                        hint="Schedule `python -m jobpipe.run` by hand.") from error
    if done.returncode != 0 and not tolerate:
        raise ToolError(
            "E004", f"The OS scheduler refused `{' '.join(command)}` (exit "
            f"{done.returncode}): {(done.stderr or done.stdout).strip()[:300]}",
            hint="Read the scheduler's message; the Candidate fixes it and runs install again.",
        )


def _parser() -> argparse.ArgumentParser:
    parser = argument_parser("schedule", description=__doc__)
    parser.add_argument("action", choices=["install", "remove", "show"])
    return parser


TOOL = Tool("schedule", "agent", _parser(), schedule)


def main(argv: list[str] | None = None) -> int:
    return TOOL.main(argv)


if __name__ == "__main__":
    sys.exit(main())
