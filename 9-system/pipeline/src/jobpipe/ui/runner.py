"""The runner: start a long pipeline command for the UI, leave it running on its own,
and see it, stop it and read its log later, from this server or a restarted one.

    runner = Runner(vault)
    state = runner.start("approvals")      # JobRefused when it is running already
    runner.status("approvals")             # JobState: running, last runtime, ok/code…
    runner.log_tail("approvals")           # the last lines of its log
    runner.stop("approvals")               # polite signal, then kill after a grace

A job is a `jobpipe-*` command with fixed arguments (default_jobs: the Runs screen's
cards, plus `schedule`, `jobpipe-schedule install`, which has no card). The cards are
the daily run, then each step it runs, in its order and grouped as it runs them
(`group`). A job that fetches (`days`) also takes `--days N` at start
(jobpipe.fetch_window): the days back to look instead of each fetch's own window.

Start runs it under a supervisor (jobpipe.ui.supervise) in its own session / process group,
so it outlives the server and the browser. Its output goes to
9-system/logs/ui/<command>-<timestamp>.log; its state (PID, start, log, how it
ended) is the supervisor's marker record under 9-system/data/ui/, and the marker's
lock says whether it still runs: the system releases it when the job ends, even
killed. Stop signals the whole group (SIGTERM; CTRL_BREAK on Windows), then kills
it (SIGKILL; taskkill /T) when it has not ended after the grace period.

The daily run is also seen when it was started elsewhere (the schedule, a
terminal): the run wrapper holds the run marker (jobpipe.run.RUN_MARKER). Such a
run shows as running, refuses a Start, and Stop sends its wrapper SIGTERM.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import signal
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Sequence

from jobpipe import layout, markers
from jobpipe.errors import ToolError
from jobpipe.fetch_window import days_value
from jobpipe.run import RUN_MARKER
from jobpipe.settings import load_run_settings, load_sources
from jobpipe.ui import data
from jobpipe.ui.commands import command_env, command_path
from jobpipe.ui.supervise import UI_DATA, marker_name

LOGS_DIR = f"{layout.LOGS}/ui"
GRACE_SECONDS = 10.0  # how long Stop waits after the polite signal before killing
START_WAIT_SECONDS = 5.0  # how long Start waits for the supervisor to hold its marker
TAIL_BYTES = 64_000
_POLL = 0.05

# The job boards' fetch commands, by Source. The alert Sources are all read by one
# command, jobpipe-fetch-alerts.
BOARD_FETCHES = {
    "france_travail": "jobpipe-fetch-france-travail", "hellowork": "jobpipe-fetch-hellowork",
    "meteojob": "jobpipe-fetch-meteojob", "free_work": "jobpipe-fetch-free-work",
    "wttj": "jobpipe-fetch-wttj", "apec": "jobpipe-fetch-apec",
}
ALERTS_FETCH = "jobpipe-fetch-alerts"


class JobRefused(Exception):
    """A start or stop the runner will not do, in words for the Candidate."""

    def __init__(self, detail: str, hint: str = "") -> None:
        super().__init__(detail)
        self.detail = detail
        self.hint = hint


@dataclass(frozen=True)
class Job:
    key: str
    title: str
    command: str  # a jobpipe-* command
    args: tuple[str, ...] = ()
    card: bool = True  # shown as a card on the Runs screen
    group: str = ""  # the part of the daily run it is, its cards' heading
    days: bool = False  # it takes --days N (a fetch, or the daily run)

    @property
    def tool(self) -> str:
        """Its name in the trace: jobpipe-fetch-alerts writes `fetch_alerts`."""
        return self.command.removeprefix("jobpipe-").replace("-", "_")

    def argv(self) -> list[str]:
        return [str(command_path(self.command)), *self.args]


@dataclass(frozen=True)
class JobState:
    job: Job
    running: bool
    outside: bool  # the daily run, started outside the UI (the schedule, a terminal)
    pid: int | None
    started: datetime | None
    ended: datetime | None
    seconds: float | None  # how long it has run, or its last runtime; None: never ran
    ok: bool | None  # how it last ended; None: never ran (or running)
    code: str | None  # the error code it last ended with
    stopped: bool  # it was last stopped
    log: str | None  # its last log, vault-relative; None for a run started elsewhere

    @property
    def state(self) -> str:
        if self.running:
            return "RUNNING"
        return "FAILED" if self.ok is False and not self.stopped else "IDLE"


# The groups of the Runs screen's cards, in the daily run's order (jobpipe.run).
WHOLE_RUN = "The whole run"
BEFORE = "1 · Before fetching"
FETCH = "2 · Fetch"
AFTER = "3 · After fetching"
DRAFTS = "4 · Drafts"
DIGEST = "5 · Digest"


def default_jobs(vault: Path) -> list[Job]:
    """The jobs the UI can run on this vault: the Runs screen's cards in the daily run's
    order (one fetch per enabled Source; the alert Sources share one), then the
    card-less ones. The alert agent has no card: it only reads what a fetch left."""
    try:
        dry = " (dry run)" if load_run_settings(vault).dry_run else ""
    except ToolError:
        dry = ""
    jobs = [
        Job("run", f"Daily run{dry}", "jobpipe-run", group=WHOLE_RUN, days=True),
        Job("approvals", "Prepare Send packs now", "jobpipe-process-approvals", group=BEFORE),
        Job("replies", "Check replies", "jobpipe-track-applications", group=BEFORE),
        Job("sweep", "Apply the Triage labels", "jobpipe-triage-sweep", group=BEFORE),
    ]
    enabled, _ = data.sources(vault)
    names = [source.name for source in enabled if source.enabled]
    if any(name.endswith("_alert") for name in names):
        jobs.append(Job("fetch-alerts", "Fetch alert emails", ALERTS_FETCH, group=FETCH,
                        days=True))
    for name in BOARD_FETCHES:  # the run's fetch order
        if name in names:
            jobs.append(Job(f"fetch-{name.replace('_', '-')}",
                            f"Fetch {data.source_label(name)}", BOARD_FETCHES[name],
                            group=FETCH, days=True))
    jobs += [
        Job("full-text", "Fetch full text", "jobpipe-fetch-full-text", group=FETCH),
        Job("merge", "Merge duplicates", "jobpipe-merge-duplicates", group=AFTER),
        Job("score", "Score Postings", "jobpipe-score-postings", group=AFTER),
        Job("drafts", "Prepare Drafts now", "jobpipe-run", ("--drafts-only",), group=DRAFTS),
        Job("digest", "Send digest", "jobpipe-send-digest", group=DIGEST),
        Job("schedule", "Reinstall the schedule", "jobpipe-schedule", ("install",),
            card=False),
    ]
    return jobs


def for_app(app: Any) -> Runner:
    """The runner of the UI's app (its vault's), made on first use. A test may set
    `app.state.runner` to one with its own jobs."""
    runner = getattr(app.state, "runner", None)
    if runner is None:
        runner = app.state.runner = Runner(app.state.vault)
    return runner


# Starts are one at a time, so two quick clicks cannot both start a job.
_STARTING = threading.Lock()
# Supervisors this server started, reaped as they end (no zombie is left behind).
_CHILDREN: list[subprocess.Popen[bytes]] = []


class Runner:
    def __init__(self, vault: Path, jobs: Sequence[Job] | None = None) -> None:
        self.vault = vault
        self._jobs = list(jobs) if jobs is not None else None

    def jobs(self) -> list[Job]:
        return list(self._jobs) if self._jobs is not None else default_jobs(self.vault)

    def cards(self) -> list[Job]:
        return [job for job in self.jobs() if job.card]

    def job(self, key: str) -> Job:
        for job in self.jobs():
            if job.key == key:
                return job
        raise JobRefused(f"There is no job called {key!r}.",
                         "Reload the page: the jobs follow the Sources switched on.")

    # ---------- What runs ----------

    def status(self, key: str) -> JobState:
        _reap()
        job = self.job(key)
        mine = self._record(key)
        if markers.is_held(self.vault, marker_name(key)):
            return self._running(job, mine or {}, outside=False)
        if key == "run":
            outside = markers.current(self.vault, RUN_MARKER)
            if outside is not None:
                return self._running(job, outside, outside=True)
        return self._ended(job, mine)

    def statuses(self) -> list[JobState]:
        return [self.status(job.key) for job in self.cards()]

    def start(self, key: str, days: int | None = None) -> JobState:
        """Start the job; `days`: its fetches look that many days back (a job that
        does not fetch refuses it)."""
        job = self.job(key)
        extra: list[str] = []
        if days is not None:
            if not job.days:
                raise JobRefused(f"{job.title} does not fetch: it takes no number of days.")
            try:
                extra = ["--days", str(days_value(str(days)))]
            except argparse.ArgumentTypeError as wrong:
                raise JobRefused(f"Cannot start {job.title}: {wrong}.",
                                 "Choose a number of days in the list.") from None
        with _STARTING:
            state = self.status(key)
            if state.running:
                where = " (started outside the UI)" if state.outside else ""
                raise JobRefused(f"{job.title} is already running{where}.",
                                 "Wait for it to end, or stop it first.")
            log = self._new_log(job)
            process = subprocess.Popen(
                [sys.executable, "-m", "jobpipe.ui.supervise", str(self.vault), key,
                 str(log), "--", *job.argv(), *extra],
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL, cwd=self.vault, env=command_env(self.vault),
                **_detached(),
            )
            _CHILDREN.append(process)
            deadline = time.monotonic() + START_WAIT_SECONDS
            while time.monotonic() < deadline and process.poll() is None:
                if markers.is_held(self.vault, marker_name(key)):
                    break
                time.sleep(_POLL)
            return self.status(key)

    def stop(self, key: str, grace: float = GRACE_SECONDS) -> JobState:
        job = self.job(key)
        state = self.status(key)
        if not state.running or state.pid is None:
            raise JobRefused(f"{job.title} is not running.")
        if state.outside:
            _signal(state.pid, hard=False, group=False)
            self._wait_ended(key, grace)
            return self.status(key)
        _signal(state.pid, hard=False, group=True)
        if not self._wait_ended(key, grace):
            _signal(state.pid, hard=True, group=True)
            self._wait_ended(key, 2.0)
            record = self._record(key) or {}
            if record.get("ended") is None:  # its supervisor was killed before writing it
                markers.write_record(self._record_path(key), {
                    **record, "ended": markers.now_iso(), "stopped": True})
        return self.status(key)

    def log_tail(self, key: str, lines: int = 200) -> list[str]:
        """The last lines of the job's latest log ([] when it has none)."""
        log = self.status(key).log
        return self._lines(log)[-lines:] if log else []

    # ---------- Inside ----------

    def _record_path(self, key: str) -> Path:
        return markers.record_path(self.vault, marker_name(key), UI_DATA)

    def _record(self, key: str) -> dict[str, Any] | None:
        return data.json_file(self.vault, f"{UI_DATA}/{marker_name(key)}.json")

    def _wait_ended(self, key: str, seconds: float) -> bool:
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            if not self.status(key).running:
                return True
            time.sleep(_POLL)
        return not self.status(key).running

    def _running(self, job: Job, record: dict[str, Any], outside: bool) -> JobState:
        started = data.parse_utc(record.get("started"))
        pid = record.get("pid")
        return JobState(
            job=job, running=True, outside=outside,
            pid=pid if isinstance(pid, int) else None, started=started, ended=None,
            seconds=_since(started), ok=None, code=None, stopped=False,
            log=None if outside else _text(record.get("log")))

    def _ended(self, job: Job, record: dict[str, Any] | None) -> JobState:
        """How the job last ended: from the UI's own record, or (when newer) from the
        run's record for the daily run, or the trace for the others."""
        found: list[JobState] = []
        if record and data.parse_utc(record.get("ended")):
            found.append(self._from_record(job, record))
        if job.key == "run":
            run = data.last_run(self.vault)
            if run is not None:
                found.append(JobState(job=job, running=False, outside=True, pid=None,
                                      started=None, ended=run.ended, seconds=run.seconds,
                                      ok=run.ok, code=run.code, stopped=run.stopped,
                                      log=None))
        elif job.key != "drafts":  # its trace lines are the daily run's
            line = _last_trace_line(self.vault, job.tool)
            if line is not None:
                duration = line.get("duration_ms")
                found.append(JobState(
                    job=job, running=False, outside=True, pid=None, started=None,
                    ended=data.parse_utc(line.get("ts")),
                    seconds=duration / 1000 if isinstance(duration, (int, float)) else None,
                    ok=line.get("exit") == 0, code=_text(line.get("code")), stopped=False,
                    log=None))
        if not found:
            return JobState(job=job, running=False, outside=False, pid=None, started=None,
                            ended=None, seconds=None, ok=None, code=None, stopped=False,
                            log=_text(record.get("log")) if record else None)
        latest = max(found, key=lambda state: state.ended or _EPOCH)
        mine_log = _text(record.get("log")) if record else None
        # The UI's log stays the one shown, even when a later run came from elsewhere.
        return latest if latest.log or mine_log is None else replace(latest, log=mine_log)

    def _from_record(self, job: Job, record: dict[str, Any]) -> JobState:
        started = data.parse_utc(record.get("started"))
        ended = data.parse_utc(record.get("ended"))
        exit_code = record.get("exit_code")
        stopped = record.get("stopped") is True
        log = _text(record.get("log"))
        ok = exit_code == 0 and not stopped
        return JobState(
            job=job, running=False, outside=False,
            pid=record.get("pid") if isinstance(record.get("pid"), int) else None,
            started=started, ended=ended,
            seconds=(ended - started).total_seconds() if started and ended else None,
            ok=ok, code=None if ok or stopped else self._error_code(log),
            stopped=stopped, log=log)

    def _error_code(self, log: str | None) -> str | None:
        """The code of the command's JSON body: the last JSON object in its log."""
        for line in reversed(self._lines(log) if log else []):
            if line.startswith("{"):
                try:
                    body = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if isinstance(body, dict):
                    return _text(body.get("code"))
        return None

    def _lines(self, log: str) -> list[str]:
        """The lines of the end of a log (its last TAIL_BYTES)."""
        try:
            path = data.vault_file(self.vault, log)
            with path.open("rb") as handle:
                size = handle.seek(0, os.SEEK_END)
                handle.seek(max(0, size - TAIL_BYTES))
                lines = handle.read().decode("utf-8", errors="replace").splitlines()
        except (OSError, data.PrivatePath):
            return []
        return lines[1:] if size > TAIL_BYTES else lines  # the first one was cut

    def _new_log(self, job: Job) -> Path:
        folder = self.vault / LOGS_DIR
        folder.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H-%M-%S")
        path = folder / f"{job.command}-{stamp}.log"
        number = 2
        while path.exists():
            path = folder / f"{job.command}-{stamp}-{number}.log"
            number += 1
        path.touch()
        return path


_EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)
_LOG_TIME = re.compile(r"^\[[^\]]*?(\d\d:\d\d:\d\d)\]\s*")


def _text(value: Any) -> str | None:
    return value if isinstance(value, str) and value else None


def _since(started: datetime | None) -> float | None:
    if started is None:
        return None
    return max(0.0, (datetime.now(timezone.utc) - started).total_seconds())


def _last_trace_line(vault: Path, tool: str) -> dict[str, Any] | None:
    last = None
    for line in data.trace_lines(vault):
        if line.get("tool") == tool and data.parse_utc(line.get("ts")):
            if last is None or str(line["ts"]) >= str(last["ts"]):
                last = line
    return last


def _reap() -> None:
    for process in list(_CHILDREN):
        if process.poll() is not None:
            _CHILDREN.remove(process)


def _detached() -> dict[str, Any]:
    # Its own session (Linux, macOS) or process group (Windows): it outlives the
    # server, and Stop reaches the command and its children through the group.
    if sys.platform == "win32":
        return {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP}
    return {"start_new_session": True}


def _signal(pid: int, *, hard: bool, group: bool) -> None:
    """Ask a job to end (hard: kill it); `group`: the whole process group it leads."""
    try:
        if sys.platform == "win32":
            if hard:
                subprocess.run(["taskkill", "/F", "/T", "/PID", str(pid)],
                               capture_output=True, check=False)
            elif group:
                os.kill(pid, signal.CTRL_BREAK_EVENT)
            else:
                os.kill(pid, signal.SIGTERM)
        else:
            sig = signal.SIGKILL if hard else signal.SIGTERM
            if group:
                os.killpg(pid, sig)
            else:
                os.kill(pid, sig)
    except (ProcessLookupError, PermissionError, OSError):
        pass  # it ended meanwhile


def log_line(line: str) -> tuple[str, str, str]:
    """A log line as (time, level, text) for the live log: the time of a
    `[jobpipe-run 08:00:01]` prefix, WARN for a line that names an error."""
    found = _LOG_TIME.match(line)
    moment, text = (found.group(1), line[found.end():]) if found else ("", line)
    return moment, "WARN" if _WARN.search(text) else "INFO", text


_WARN = re.compile(r"\bE\d{3}\b|Traceback|\berror\b|\bfailed\b|\bstopped\b|\"ok\": false",
                   re.IGNORECASE)
