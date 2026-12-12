"""The schedule tool, run as a subprocess. Fake systemctl, launchctl and schtasks
commands stand in for the OS scheduler: they record their arguments and never
touch the real one. HOME points at a scratch folder, so no real unit is written."""

from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess
import sys
from pathlib import Path

import pytest

SCHEDULE = "jobpipe.schedule"
# The fake scheduler commands are shebang scripts, which Windows cannot run;
# the Windows plan is still checked here, from a POSIX test machine.
pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="POSIX fake commands")


class FakeScheduler:
    """A folder of fake OS scheduler commands, a fake home and the calls they got."""

    def __init__(self, vault) -> None:
        self.home = vault.scratch / "home"
        self.home.mkdir()
        self.bin = vault.scratch / "bin"
        self.bin.mkdir()
        self.log = vault.scratch / "scheduler-calls.jsonl"
        for name in ("systemctl", "launchctl", "schtasks"):
            self._fake(name)

    def _fake(self, name: str) -> None:
        script = self.bin / name
        script.write_text(
            f"#!{sys.executable}\n"
            "import json, os, sys\n"
            f"with open({str(self.log)!r}, 'a', encoding='utf-8') as log:\n"
            f"    log.write(json.dumps([{name!r}, *sys.argv[1:]]) + '\\n')\n"
            f"sys.exit(int(os.environ.get('FAKE_{name.upper()}_EXIT', '0')))\n",
            encoding="utf-8",
        )
        script.chmod(script.stat().st_mode | stat.S_IXUSR)

    def env(self, platform: str = "linux", **extra: str) -> dict[str, str]:
        return {
            "HOME": str(self.home),
            "PATH": os.pathsep.join([str(self.bin), os.environ.get("PATH", "")]),
            "JOBPIPE_PLATFORM": platform,
            "JOBPIPE_AGENT_CMD": json.dumps([sys.executable, "-c", "pass"]),
            **extra,
        }

    def calls(self) -> list[list[str]]:
        if not self.log.exists():
            return []
        return [json.loads(line) for line in self.log.read_text(encoding="utf-8").splitlines()]


@pytest.fixture
def scheduler(vault) -> FakeScheduler:
    return FakeScheduler(vault)


def test_install_on_linux_starts_the_run_wrapper_every_morning(vault, scheduler):
    run = vault.run(SCHEDULE, "install", env=scheduler.env("linux"))

    assert run.exit_code == 0, run.stdout + run.stderr
    units = scheduler.home / ".config" / "systemd" / "user"
    timer = (units / "jobpipe-daily.timer").read_text(encoding="utf-8")
    service = (units / "jobpipe-daily.service").read_text(encoding="utf-8")
    assert "OnCalendar=*-*-* 07:30:00" in timer
    assert "Persistent=true" in timer  # a morning the computer was off runs at boot
    assert f'ExecStart="{sys.executable}" -m jobpipe.run' in service
    assert f'"VAULT_PATH={vault.root}"' in service
    assert str(scheduler.bin) in service  # the PATH the agent is found on
    assert scheduler.calls() == [
        ["systemctl", "--user", "daemon-reload"],
        ["systemctl", "--user", "enable", "--now", "jobpipe-daily.timer"],
    ]
    assert run.body["data"]["time"] == "07:30"
    assert f"WorkingDirectory={vault.root}\n" in service  # systemd takes no quotes here


@pytest.mark.skipif(shutil.which("systemd-analyze") is None, reason="needs systemd")
def test_the_linux_units_pass_systemds_own_check(vault, scheduler):
    assert vault.run(SCHEDULE, "install", env=scheduler.env("linux")).exit_code == 0

    units = scheduler.home / ".config" / "systemd" / "user"
    check = subprocess.run(
        ["systemd-analyze", "--user", "verify",
         str(units / "jobpipe-daily.timer"), str(units / "jobpipe-daily.service")],
        capture_output=True, text=True,
    )
    assert check.returncode == 0, check.stdout + check.stderr


def test_install_follows_the_time_in_the_run_settings_note(vault, scheduler):
    vault.set_frontmatter("3-settings/run.md", {"schedule": {"time": "06:05"}})

    run = vault.run(SCHEDULE, "install", env=scheduler.env("linux"))

    assert run.exit_code == 0, run.stdout
    timer = scheduler.home / ".config" / "systemd" / "user" / "jobpipe-daily.timer"
    assert "OnCalendar=*-*-* 06:05:00" in timer.read_text(encoding="utf-8")


def test_remove_on_linux_stops_the_timer_and_deletes_its_units(vault, scheduler):
    assert vault.run(SCHEDULE, "install", env=scheduler.env("linux")).exit_code == 0

    run = vault.run(SCHEDULE, "remove", env=scheduler.env("linux"))

    assert run.exit_code == 0, run.stdout
    assert scheduler.calls()[-1] == ["systemctl", "--user", "disable", "--now",
                                     "jobpipe-daily.timer"]
    assert not list((scheduler.home / ".config" / "systemd" / "user").iterdir())


def test_remove_works_even_when_the_run_settings_note_is_broken(vault, scheduler):
    assert vault.run(SCHEDULE, "install", env=scheduler.env("linux")).exit_code == 0
    (vault.root / "3-settings" / "run.md").unlink()

    run = vault.run(SCHEDULE, "remove", env=scheduler.env("linux"))

    assert run.exit_code == 0, run.stdout
    assert not list((scheduler.home / ".config" / "systemd" / "user").iterdir())


def test_install_on_macos_loads_a_launchd_agent(vault, scheduler):
    run = vault.run(SCHEDULE, "install", env=scheduler.env("darwin"))

    assert run.exit_code == 0, run.stdout + run.stderr
    plist = scheduler.home / "Library" / "LaunchAgents" / "local.jobpipe.daily.plist"
    text = plist.read_text(encoding="utf-8")
    assert "<key>Hour</key>\n\t\t<integer>7</integer>" in text
    assert "<key>Minute</key>\n\t\t<integer>30</integer>" in text
    assert f"<string>{sys.executable}</string>" in text
    assert "<string>jobpipe.run</string>" in text
    assert f"<string>{vault.root / '9-system' / 'logs' / 'schedule.log'}</string>" in text
    assert scheduler.calls()[-1] == ["launchctl", "load", "-w", str(plist)]


def test_install_on_windows_creates_a_daily_task(vault, scheduler):
    run = vault.run(SCHEDULE, "install", env=scheduler.env("win32"))

    assert run.exit_code == 0, run.stdout + run.stderr
    [call] = scheduler.calls()
    assert call[:2] == ["schtasks", "/Create"]
    assert call[call.index("/SC") + 1] == "DAILY"
    assert call[call.index("/ST") + 1] == "07:30"
    assert call[call.index("/TN") + 1] == "jobpipe-daily"
    assert call[call.index("/TR") + 1] == f'"{sys.executable}" -m jobpipe.run'


def test_show_changes_nothing(vault, scheduler):
    run = vault.run(SCHEDULE, "show", env=scheduler.env("linux"))

    assert run.exit_code == 0, run.stdout
    assert run.body["data"]["commands"][-1][-1] == "jobpipe-daily.timer"
    assert not scheduler.calls()
    assert not (scheduler.home / ".config").exists()


def test_a_refusing_scheduler_needs_the_candidate(vault, scheduler):
    run = vault.run(SCHEDULE, "install",
                    env=scheduler.env("linux", FAKE_SYSTEMCTL_EXIT="1"))

    assert run.exit_code == 5
    assert run.body["code"] == "E004"
    assert run.body["next_step"] == "escalate"


def test_install_refuses_when_the_agent_cannot_be_found(vault, scheduler):
    run = vault.run(SCHEDULE, "install", env=scheduler.env(
        "linux", JOBPIPE_AGENT_CMD='["no-such-agent-here", "-p"]'))

    assert run.exit_code == 5
    assert run.body["code"] == "E004"
    assert "no-such-agent-here" in run.body["detail"]
    assert not scheduler.calls()
    assert not (scheduler.home / ".config").exists()


SUPPORT_TOOLS = Path(__file__).resolve().parent / "support_tools"


def _fake_program(folder: Path, name: str) -> None:
    program = folder / name
    program.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    program.chmod(0o755)


def test_install_refuses_when_several_harnesses_are_on_path_and_none_is_chosen(vault, scheduler):
    vault.set_frontmatter("3-settings/run.md", {"agent": None})
    _fake_program(scheduler.bin, "claude")
    _fake_program(scheduler.bin, "unguarded-agent")

    run = vault.run("with_unguarded_harness", SCHEDULE, "install",
                    env=scheduler.env("linux"), pythonpath=SUPPORT_TOOLS)

    assert run.exit_code == 5, run.stdout + run.stderr
    assert run.body["code"] == "E004"
    assert "claude" in run.body["detail"] and "unguarded" in run.body["detail"]
    assert "agent:" in run.body["hint"]
    assert not scheduler.calls()


def test_install_uses_the_only_harness_on_path_when_none_is_chosen(vault, scheduler):
    vault.set_frontmatter("3-settings/run.md", {"agent": None})
    _fake_program(scheduler.bin, "claude")
    env = scheduler.env("linux")
    del env["JOBPIPE_AGENT_CMD"]

    run = vault.run("with_unguarded_harness", SCHEDULE, "install", env=env,
                    pythonpath=SUPPORT_TOOLS)

    assert run.exit_code == 0, run.stdout + run.stderr
