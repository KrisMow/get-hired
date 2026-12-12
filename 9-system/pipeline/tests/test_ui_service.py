"""`jobpipe-ui install / show / remove`: the user service that keeps the UI served.

Run as a subprocess, like the schedule's tests: fake systemctl, launchctl and
schtasks commands record their arguments and never touch the real service
manager, and HOME points at a scratch folder, so nothing is installed here."""

from __future__ import annotations

import plistlib
import shutil
import subprocess
import sys

import pytest
from test_schedule import FakeScheduler

CLI = "jobpipe.ui.cli"
pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="POSIX fake commands")


@pytest.fixture
def scheduler(vault) -> FakeScheduler:
    return FakeScheduler(vault)


def _units(scheduler: FakeScheduler):
    return scheduler.home / ".config" / "systemd" / "user"


def test_install_on_linux_serves_the_ui_from_log_on_and_restarts_it(vault, scheduler):
    run = vault.run(CLI, "install", env=scheduler.env("linux"))

    assert run.exit_code == 0, run.stdout + run.stderr
    unit = (_units(scheduler) / "jobpipe-ui.service").read_text(encoding="utf-8")
    assert f'ExecStart="{sys.executable}" -m jobpipe.ui.cli serve --port 8080' in unit
    assert "Restart=on-failure" in unit
    assert "WantedBy=default.target" in unit  # started when the user logs on
    assert "KillMode=process" in unit  # a job started from the UI outlives a restart
    assert f'"VAULT_PATH={vault.root}"' in unit
    assert str(scheduler.bin) in unit  # the PATH the run's agent is found on
    assert f"WorkingDirectory={vault.root}\n" in unit
    assert scheduler.calls() == [
        ["systemctl", "--user", "daemon-reload"],
        ["systemctl", "--user", "enable", "jobpipe-ui.service"],
        ["systemctl", "--user", "restart", "jobpipe-ui.service"],
    ]
    assert run.body["data"]["url"] == "http://localhost:8080/"
    assert run.body["data"]["action"] == "install"


def test_install_serves_on_the_port_asked_for(vault, scheduler):
    run = vault.run(CLI, "install", "--port", "8091", env=scheduler.env("linux"))

    assert run.exit_code == 0, run.stdout + run.stderr
    unit = (_units(scheduler) / "jobpipe-ui.service").read_text(encoding="utf-8")
    assert "serve --port 8091" in unit
    assert run.body["data"]["url"] == "http://localhost:8091/"


@pytest.mark.skipif(shutil.which("systemd-analyze") is None, reason="needs systemd")
def test_the_linux_unit_passes_systemds_own_check(vault, scheduler):
    assert vault.run(CLI, "install", env=scheduler.env("linux")).exit_code == 0

    check = subprocess.run(
        ["systemd-analyze", "--user", "verify", str(_units(scheduler) / "jobpipe-ui.service")],
        capture_output=True, text=True,
    )
    assert check.returncode == 0, check.stdout + check.stderr


def test_remove_on_linux_stops_the_service_and_deletes_its_unit(vault, scheduler):
    assert vault.run(CLI, "install", env=scheduler.env("linux")).exit_code == 0

    run = vault.run(CLI, "remove", env=scheduler.env("linux"))

    assert run.exit_code == 0, run.stdout
    assert scheduler.calls()[-1] == ["systemctl", "--user", "disable", "--now",
                                     "jobpipe-ui.service"]
    assert not list(_units(scheduler).iterdir())


def test_remove_when_nothing_is_installed_still_succeeds(vault, scheduler):
    run = vault.run(CLI, "remove", env=scheduler.env("linux", FAKE_SYSTEMCTL_EXIT="1"))

    assert run.exit_code == 0, run.stdout


def test_install_on_macos_loads_a_launchd_agent_kept_alive(vault, scheduler):
    run = vault.run(CLI, "install", env=scheduler.env("darwin"))

    assert run.exit_code == 0, run.stdout + run.stderr
    path = scheduler.home / "Library" / "LaunchAgents" / "local.jobpipe.ui.plist"
    agent = plistlib.loads(path.read_bytes())
    assert agent["ProgramArguments"] == [sys.executable, "-m", "jobpipe.ui.cli", "serve",
                                         "--port", "8080"]
    assert agent["RunAtLoad"] is True  # started when the user logs on
    assert agent["KeepAlive"] == {"SuccessfulExit": False}  # restarted when it dies
    assert agent["AbandonProcessGroup"] is True  # jobs started from the UI live on
    assert agent["EnvironmentVariables"]["VAULT_PATH"] == str(vault.root)
    assert agent["StandardErrorPath"] == str(vault.root / "9-system" / "logs" / "ui-service.log")
    assert scheduler.calls() == [["launchctl", "unload", str(path)],
                                 ["launchctl", "load", "-w", str(path)]]


def test_remove_on_macos_unloads_and_deletes_the_agent(vault, scheduler):
    assert vault.run(CLI, "install", env=scheduler.env("darwin")).exit_code == 0

    run = vault.run(CLI, "remove", env=scheduler.env("darwin"))

    assert run.exit_code == 0, run.stdout
    path = scheduler.home / "Library" / "LaunchAgents" / "local.jobpipe.ui.plist"
    assert scheduler.calls()[-1] == ["launchctl", "unload", str(path)]
    assert not path.exists()


def test_install_on_windows_creates_a_task_at_log_on(vault, scheduler):
    run = vault.run(CLI, "install", env=scheduler.env("win32"))

    assert run.exit_code == 0, run.stdout + run.stderr
    task = scheduler.home / "AppData" / "Local" / "jobpipe" / "jobpipe-ui.xml"
    xml = task.read_text(encoding="utf-16")
    assert "<LogonTrigger>" in xml
    assert f"<Command>{sys.executable}</Command>" in xml
    assert "<Arguments>-m jobpipe.ui.cli serve --port 8080</Arguments>" in xml
    assert "<RestartOnFailure>" in xml
    assert "<ExecutionTimeLimit>PT0S</ExecutionTimeLimit>" in xml  # not stopped after 3 days
    assert scheduler.calls() == [
        ["schtasks", "/End", "/TN", "jobpipe-ui"],
        ["schtasks", "/Create", "/F", "/TN", "jobpipe-ui", "/XML", str(task)],
        ["schtasks", "/Run", "/TN", "jobpipe-ui"],
    ]


def test_remove_on_windows_ends_and_deletes_the_task(vault, scheduler):
    assert vault.run(CLI, "install", env=scheduler.env("win32")).exit_code == 0

    run = vault.run(CLI, "remove", env=scheduler.env("win32"))

    assert run.exit_code == 0, run.stdout
    assert scheduler.calls()[-2:] == [["schtasks", "/End", "/TN", "jobpipe-ui"],
                                      ["schtasks", "/Delete", "/F", "/TN", "jobpipe-ui"]]
    assert not (scheduler.home / "AppData" / "Local" / "jobpipe" / "jobpipe-ui.xml").exists()


@pytest.mark.parametrize("platform", ["linux", "darwin", "win32"])
def test_show_prints_the_unit_and_changes_nothing(vault, scheduler, platform):
    run = vault.run(CLI, "show", env=scheduler.env(platform))

    assert run.exit_code == 0, run.stdout + run.stderr
    [(path, text)] = run.body["data"]["contents"].items()
    assert "jobpipe.ui.cli" in text and "8080" in text
    assert run.body["data"]["files"] == [path]
    assert run.body["data"]["platform"] == platform
    assert not scheduler.calls()
    assert not any(scheduler.home.iterdir())


def test_a_refusing_service_manager_needs_the_candidate(vault, scheduler):
    run = vault.run(CLI, "install", env=scheduler.env("linux", FAKE_SYSTEMCTL_EXIT="1"))

    assert run.exit_code == 5
    assert run.body["code"] == "E004"
    assert run.body["next_step"] == "escalate"


def test_install_refuses_a_port_that_is_not_one(vault, scheduler):
    run = vault.run(CLI, "install", "--port", "70000", env=scheduler.env("linux"))

    assert run.exit_code == 2
    assert run.body["code"] == "E002"
    assert run.body["param"] == "port"
    assert not scheduler.calls()
    assert not any(scheduler.home.iterdir())


def test_an_unknown_platform_is_refused(vault, scheduler):
    run = vault.run(CLI, "show", env=scheduler.env("sunos5"))

    assert run.exit_code == 2
    assert run.body["code"] == "E002"
