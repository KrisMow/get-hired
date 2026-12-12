"""The UI's user service: start `jobpipe-ui serve` at log-on and restart it if it dies.

  jobpipe-ui install [--port 8080]   install (or update) the service and start it now
  jobpipe-ui remove                  stop the service and remove it
  jobpipe-ui show [--port 8080]      what install would write and run; changes nothing

Each OS uses its own service manager, for the current user only, as the schedule does
(`jobpipe.schedule`):
  Linux    a systemd user service (~/.config/systemd/user/jobpipe-ui.service), started
           at log-on and restarted 5 s after it fails. KillMode=process: stopping or
           restarting the service leaves a job the UI started (a run, a fetch) running.
  macOS    a launchd agent (~/Library/LaunchAgents/local.jobpipe.ui.plist), run at load
           (log-on) and kept alive when it exits with an error; it leaves the UI's jobs
           running too. Its output goes to 9-system/logs/ui-service.log.
  Windows  a Task Scheduler task (jobpipe-ui) started at log-on from a task file
           (~/AppData/Local/jobpipe/jobpipe-ui.xml), with no time limit and restarted
           every minute after a failure.

The service runs this interpreter (the vault's virtual environment). On Linux and macOS
it also gets the PATH (and JOBPIPE_AGENT_CMD, when set) of the shell that ran install, so
a run started from the UI finds the agent the same way the schedule does. E002 when the
port is not a port or the platform is unknown; E004 when the service manager refused.
"""

from __future__ import annotations

import os
import plistlib
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

from jobpipe import layout
from jobpipe.errors import ToolError
from jobpipe.schedule import _run_environment, _systemd_escape, _systemd_quote
from jobpipe.tool import Success
from jobpipe.vault import vault_root

SERVICE_NAME = "jobpipe-ui"
LAUNCHD_LABEL = "local.jobpipe.ui"
SERVICE_LOG = f"{layout.LOGS}/ui-service.log"
RESTART_SECONDS = 5


@dataclass
class Plan:
    platform: str
    port: int
    files: dict[Path, str] = field(default_factory=dict)
    install: list[list[str]] = field(default_factory=list)
    remove: list[list[str]] = field(default_factory=list)
    # Commands whose failure is expected (stopping or removing what is not there).
    tolerant: list[list[str]] = field(default_factory=list)

    def report(self, action: str) -> dict[str, Any]:
        installed = action != "remove"
        return {
            "action": action, "platform": self.platform,
            "url": f"http://localhost:{self.port}/" if installed else None,
            "files": [str(path) for path in self.files],
            "commands": self.install if installed else self.remove,
        }


def service(action: str, port: int) -> Success:
    if not 0 < port < 65536:
        raise ToolError("E002", f"--port {port} is not a port.", param="port",
                        hint="Use a port from 1024 to 65535, such as 8080.")
    vault = vault_root()
    plan = _plan(vault, port)
    if action == "show":
        return Success({**plan.report("show"),
                        "contents": {str(path): text for path, text in plan.files.items()}},
                       checks=["service_planned"])
    if action == "remove":
        for command in plan.remove:
            _call(command, tolerate=command in plan.tolerant)
        for path in plan.files:
            path.unlink(missing_ok=True)
        if any(path.exists() for path in plan.files):
            raise RuntimeError("a service file is still there after remove")
        return Success(plan.report("remove"), checks=["service_removed"])

    (vault / SERVICE_LOG).parent.mkdir(parents=True, exist_ok=True)
    for path, text in plan.files.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding=_encoding(path), newline="\n")
    for command in plan.install:
        _call(command, tolerate=command in plan.tolerant)
    if any(path.read_text(encoding=_encoding(path)) != text for path, text in plan.files.items()):
        raise RuntimeError("a service file does not hold what install wrote")
    return Success(plan.report("install"), checks=["service_manager_accepted"])


def _plan(vault: Path, port: int) -> Plan:
    platform = os.environ.get("JOBPIPE_PLATFORM") or sys.platform
    if platform.startswith("linux"):
        return _systemd(vault, port)
    if platform == "darwin":
        return _launchd(vault, port)
    if platform == "win32":
        return _task_scheduler(vault, port)
    raise ToolError("E002", f"No service manager is known for the platform {platform!r}.",
                    hint="Start `jobpipe-ui serve` by hand, or at log-on with the OS's tools.")


def _serve_arguments(port: int) -> list[str]:
    return ["-m", "jobpipe.ui.cli", "serve", "--port", str(port)]


def _systemd(vault: Path, port: int) -> Plan:
    unit = Path.home() / ".config" / "systemd" / "user" / f"{SERVICE_NAME}.service"
    text = "\n".join([
        "[Unit]",
        "Description=get-hired web dashboard (jobpipe-ui)",
        "",
        "[Service]",
        "Type=simple",
        f"WorkingDirectory={_systemd_escape(str(vault))}",  # a bare path, never quoted
        *(f"Environment={_systemd_quote(f'{key}={value}')}"
          for key, value in _run_environment(vault).items()),
        f"ExecStart={_systemd_quote(sys.executable)} {' '.join(_serve_arguments(port))}",
        "Restart=on-failure",
        f"RestartSec={RESTART_SECONDS}",
        # Stop only the server: a job it started runs in its own session and must live on.
        "KillMode=process",
        "",
        "[Install]",
        "WantedBy=default.target",
        "",
    ])
    name = f"{SERVICE_NAME}.service"
    disable = ["systemctl", "--user", "disable", "--now", name]
    return Plan(
        platform="linux", port=port, files={unit: text},
        # restart, not start: a reinstall on another port must replace the running server.
        install=[["systemctl", "--user", "daemon-reload"],
                 ["systemctl", "--user", "enable", name],
                 ["systemctl", "--user", "restart", name]],
        remove=[disable], tolerant=[disable],
    )


def _launchd(vault: Path, port: int) -> Plan:
    plist = Path.home() / "Library" / "LaunchAgents" / f"{LAUNCHD_LABEL}.plist"
    log = str(vault / SERVICE_LOG)
    agent = plistlib.dumps({
        "Label": LAUNCHD_LABEL,
        "ProgramArguments": [sys.executable, *_serve_arguments(port)],
        "WorkingDirectory": str(vault),
        "EnvironmentVariables": _run_environment(vault),
        "RunAtLoad": True,
        "KeepAlive": {"SuccessfulExit": False},
        "ThrottleInterval": RESTART_SECONDS,
        "AbandonProcessGroup": True,
        "StandardOutPath": log,
        "StandardErrorPath": log,
    }).decode("utf-8")
    unload = ["launchctl", "unload", str(plist)]
    return Plan(
        platform="darwin", port=port, files={plist: agent},
        # Unload first: launchd keeps the old agent until it is reloaded.
        install=[unload, ["launchctl", "load", "-w", str(plist)]],
        remove=[unload], tolerant=[unload],
    )


def _task_scheduler(vault: Path, port: int) -> Plan:
    # A task file, not /SC ONLOGON: only the file can lift the 72-hour time limit
    # Task Scheduler puts on a task and ask for a restart after a failure.
    task = Path.home() / "AppData" / "Local" / "jobpipe" / f"{SERVICE_NAME}.xml"
    text = "\n".join([
        '<?xml version="1.0" encoding="UTF-16"?>',
        '<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">',
        "  <RegistrationInfo>",
        "    <Description>get-hired web dashboard (jobpipe-ui)</Description>",
        "  </RegistrationInfo>",
        "  <Triggers>",
        "    <LogonTrigger>",
        "      <Enabled>true</Enabled>",
        "    </LogonTrigger>",
        "  </Triggers>",
        "  <Principals>",
        '    <Principal id="Author">',
        "      <LogonType>InteractiveToken</LogonType>",
        "      <RunLevel>LeastPrivilege</RunLevel>",
        "    </Principal>",
        "  </Principals>",
        "  <Settings>",
        "    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>",
        "    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>",
        "    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>",
        "    <ExecutionTimeLimit>PT0S</ExecutionTimeLimit>",
        "    <RestartOnFailure>",
        "      <Interval>PT1M</Interval>",
        "      <Count>999</Count>",
        "    </RestartOnFailure>",
        "    <Enabled>true</Enabled>",
        "  </Settings>",
        '  <Actions Context="Author">',
        "    <Exec>",
        f"      <Command>{escape(sys.executable)}</Command>",
        f"      <Arguments>{' '.join(_serve_arguments(port))}</Arguments>",
        f"      <WorkingDirectory>{escape(str(vault))}</WorkingDirectory>",
        "    </Exec>",
        "  </Actions>",
        "</Task>",
        "",
    ])
    end = ["schtasks", "/End", "/TN", SERVICE_NAME]
    delete = ["schtasks", "/Delete", "/F", "/TN", SERVICE_NAME]
    return Plan(
        platform="win32", port=port, files={task: text},
        install=[end, ["schtasks", "/Create", "/F", "/TN", SERVICE_NAME, "/XML", str(task)],
                 ["schtasks", "/Run", "/TN", SERVICE_NAME]],
        remove=[end, delete], tolerant=[end, delete],
    )


def _encoding(path: Path) -> str:
    # Task Scheduler reads its task files as UTF-16 (with the byte order mark).
    return "utf-16" if path.suffix == ".xml" else "utf-8"


def _call(command: list[str], tolerate: bool = False) -> None:
    try:
        done = subprocess.run(command, capture_output=True, text=True, check=False)
    except FileNotFoundError as error:
        raise ToolError("E004", f"The service manager command {command[0]!r} was not found.",
                        hint="Start `jobpipe-ui serve` by hand.") from error
    if done.returncode != 0 and not tolerate:
        raise ToolError(
            "E004", f"The service manager refused `{' '.join(command)}` (exit "
            f"{done.returncode}): {(done.stderr or done.stdout).strip()[:300]}",
            hint="Read the service manager's message; the Candidate fixes it and runs "
                 "`jobpipe-ui install` again.",
        )
