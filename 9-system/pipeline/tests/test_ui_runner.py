"""The UI's runner: it starts a pipeline command detached, logs it under
9-system/logs/ui/, keeps its state on disk (a restarted server still sees it), stops
it with its children, and refuses a second copy. Tested with a short fake command,
and with the real run wrapper around the fake agent for a run started elsewhere."""

from __future__ import annotations

import os
import sys
import time
from dataclasses import dataclass, replace
from pathlib import Path

import pytest

from jobpipe.ui.runner import Job, JobRefused, Runner, default_jobs
from test_run_wrapper import WRAPPER, FakeAgent, wait_for

FAKE_JOB = Path(__file__).resolve().parent / "support_tools" / "fake_job.py"


@dataclass(frozen=True)
class FakeJob(Job):
    """A job whose command is the fake one: `seconds` long, ending with `exit_code`."""
    pid_file: str = ""
    seconds: float = 30.0
    exit_code: int = 0

    def argv(self) -> list[str]:
        return [sys.executable, str(FAKE_JOB), self.pid_file, str(self.seconds),
                str(self.exit_code)]


def _fake(vault, key: str = "fake", **fields) -> FakeJob:
    return FakeJob(key=key, title="Fake job", command="jobpipe-fake",
                   pid_file=str(vault.scratch / f"{key}.pids"), **fields)


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    # A child the test's process started and that ended is a zombie until reaped.
    status = Path(f"/proc/{pid}/status")
    return not (status.exists() and "State:\tZ" in status.read_text())


def _pids(job: FakeJob) -> list[int]:
    wait_for(lambda: Path(job.pid_file).exists() and
             len(Path(job.pid_file).read_text().split()) == 2)
    return [int(pid) for pid in Path(job.pid_file).read_text().split()]


@pytest.mark.skipif(sys.platform == "win32", reason="process checks through /proc")
def test_a_started_job_runs_detached_logs_live_and_stops_with_its_children(vault):
    job = _fake(vault)
    runner = Runner(vault.root, jobs=[job])
    state = runner.start("fake")
    try:
        assert state.running and state.state == "RUNNING"
        assert state.log and state.log.startswith("9-system/logs/ui/jobpipe-fake-")
        assert state.log.endswith(".log")
        wait_for(lambda: any("E104" in line for line in runner.log_tail("fake")))
        assert runner.log_tail("fake")[-2].endswith("source page 1/2: 20 offers")

        with pytest.raises(JobRefused, match="already running"):
            runner.start("fake")
        # A restarted server reads the job's state from the vault.
        again = Runner(vault.root, jobs=[job])
        assert again.status("fake").running
        assert again.status("fake").pid == state.pid

        pids = _pids(job)
        stopped = again.stop("fake", grace=5)
    finally:
        runner.stop("fake", grace=0.5) if runner.status("fake").running else None
    assert not stopped.running
    assert stopped.stopped and stopped.state == "IDLE"
    wait_for(lambda: not any(_alive(pid) for pid in pids))
    with pytest.raises(JobRefused, match="not running"):
        runner.stop("fake")


def test_a_job_that_fails_shows_failed_with_its_error_code(vault):
    runner = Runner(vault.root, jobs=[_fake(vault, seconds=0, exit_code=5)])
    runner.start("fake")
    wait_for(lambda: not runner.status("fake").running)
    state = runner.status("fake")
    assert state.state == "FAILED"
    assert state.code == "E104"
    assert state.seconds is not None and state.seconds < 10
    assert '"code": "E104"' in runner.log_tail("fake")[-2]


def test_a_job_that_ends_well_is_idle_with_its_runtime(vault):
    runner = Runner(vault.root, jobs=[_fake(vault, seconds=0)])
    assert runner.status("fake").state == "IDLE"
    assert runner.status("fake").seconds is None  # never ran
    runner.start("fake")
    wait_for(lambda: not runner.status("fake").running)
    state = runner.status("fake")
    assert state.state == "IDLE" and state.ok and state.code is None
    assert state.seconds is not None


def test_each_start_gets_its_own_log(vault):
    runner = Runner(vault.root, jobs=[_fake(vault, seconds=0)])
    first = runner.start("fake").log
    wait_for(lambda: not runner.status("fake").running)
    second = runner.start("fake").log
    wait_for(lambda: not runner.status("fake").running)
    assert first != second
    assert len(list((vault.root / "9-system/logs/ui").glob("jobpipe-fake-*.log"))) == 2


def test_an_unknown_job_is_refused(vault):
    with pytest.raises(JobRefused):
        Runner(vault.root, jobs=[]).start("nope")


def test_the_last_runtime_comes_from_the_trace_when_the_ui_never_ran_it(vault):
    logs = vault.root / "9-system/logs"
    logs.mkdir(parents=True, exist_ok=True)
    (logs / "trace-2026-11-28.jsonl").write_text(
        '{"ts": "2026-11-28T07:31:00Z", "run_id": "r", "tool": "track_applications", '
        '"exit": 5, "code": "E104", "duration_ms": 37000}\n', encoding="utf-8")
    state = Runner(vault.root).status("replies")
    assert state.state == "FAILED" and state.code == "E104" and state.seconds == 37


def test_the_jobs_follow_the_enabled_sources(vault):
    keys = [job.key for job in default_jobs(vault.root) if job.card]
    assert keys == ["run", "approvals", "replies", "sweep", "fetch-alerts", "full-text",
                    "merge", "score", "drafts", "digest"]
    vault.set_frontmatter("3-settings/sources.md",
                          {"sources": {"hellowork": {"enabled": True}}})
    jobs = {job.key: job for job in default_jobs(vault.root)}
    assert jobs["fetch-hellowork"].command == "jobpipe-fetch-hellowork"
    assert jobs["fetch-hellowork"].title == "Fetch HelloWork"
    assert jobs["schedule"].args == ("install",) and not jobs["schedule"].card


def test_the_cards_are_every_step_of_the_daily_run_in_its_order(vault):
    """A step the run gains shows on the Runs screen, where the run runs it."""
    from jobpipe import run
    vault.set_frontmatter("3-settings/sources.md", {"sources": {
        source: {"enabled": True} for source in
        ("hellowork", "meteojob", "free_work", "wttj", "apec", "france_travail")}})
    commands = [job.command for job in default_jobs(vault.root) if job.card
                and job.key not in ("run", "drafts")]
    assert commands == [*run.BEFORE_FETCHES, *run.FETCH_COMMANDS, *run.AFTER_FETCHES,
                        run.DIGEST]
    days = {job.key for job in default_jobs(vault.root) if job.days}
    assert days == {"run", "fetch-alerts", "fetch-france-travail", "fetch-hellowork",
                    "fetch-meteojob", "fetch-free-work", "fetch-wttj", "fetch-apec"}


def test_a_fetch_started_with_days_gets_them_and_other_jobs_refuse_them(vault):
    fetch = replace(_fake(vault, seconds=0), days=True)
    other = _fake(vault, key="other", seconds=0)
    runner = Runner(vault.root, jobs=[fetch, other])
    runner.start("fake", days=7)
    wait_for(lambda: not runner.status("fake").running)
    assert any(line.endswith("arguments: --days 7") for line in runner.log_tail("fake"))
    with pytest.raises(JobRefused, match="no number of days"):
        runner.start("other", days=7)
    with pytest.raises(JobRefused, match="days must be from 1"):
        runner.start("fake", days=0)


def test_a_run_started_from_the_terminal_shows_as_running(vault, monkeypatch):
    agent = FakeAgent(vault)
    wrapper = vault.start(WRAPPER, env=agent.env("hangs"))
    runner = Runner(vault.root)
    try:
        wait_for(lambda: agent.events("start"))
        state = runner.status("run")
        assert state.running and state.outside
        assert state.pid == wrapper.pid
        with pytest.raises(JobRefused, match="already running"):
            runner.start("run")
        assert vault.run(WRAPPER, "--kill").exit_code == 0
        wrapper.communicate(timeout=10)
    finally:
        wrapper.kill()
    state = runner.status("run")
    assert not state.running
    assert state.state == "FAILED" and state.code == "E606"


@pytest.mark.skipif(sys.platform == "win32", reason="SIGTERM")
def test_stop_ends_a_run_started_from_the_terminal(vault):
    agent = FakeAgent(vault)
    wrapper = vault.start(WRAPPER, env=agent.env("hangs"))
    try:
        wait_for(lambda: agent.events("start"))
        started = time.monotonic()
        state = Runner(vault.root).stop("run", grace=5)
        assert time.monotonic() - started < 5
        wrapper.communicate(timeout=10)
    finally:
        wrapper.kill()
    assert not state.running and state.stopped
