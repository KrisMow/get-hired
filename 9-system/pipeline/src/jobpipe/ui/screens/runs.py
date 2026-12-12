"""The Runs screen (`/runs`, spec §2).

- Runnable jobs: a card per job of the runner: the Daily run, then each of its steps
  in the order it runs them, under its group (before fetching, one Fetch per enabled
  Source and full text, after fetching, Drafts, digest), with Start / Stop, its
  state (RUNNING / IDLE / FAILED) and its last runtime. Polled while one runs. The
  Daily run and each Fetch have a Days list: blank (Auto) is each fetch's own
  window, a number starts it with `--days N` (jobpipe.fetch_window).
- Live log: the selected job's log (`?job=<key>`, the running one by default),
  tailed and polled, INFO / WARN coloured.
- Caps: the limits of the running or last run and what it spent, from the run
  marker's record (the defaults of run_limits before any run). Read-only.
- Kill switch and its release (`jobpipe-run --kill` / `--release`).
- Source health: each Source's last fetch from the trace, and the Postings first
  seen from it that day. Reloaded when a job the cards saw running ends.
- Run history: the last 7 runs (data.runs), each opening its summary.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse

from jobpipe.fetch_window import DAY_CHOICES
from jobpipe.run_limits import Limits
from jobpipe.settings import RUN_NOTE
from jobpipe.ui import data
from jobpipe.ui.commands import run_command
from jobpipe.ui.runner import ALERTS_FETCH, BOARD_FETCHES, JobRefused, Runner, for_app, log_line
from jobpipe.ui.shell import TEMPLATES, Page, page, render

router = APIRouter()

HISTORY = 7
FAST_POLL = "every 2s"  # while something runs
SLOW_POLL = "every 15s"  # to notice a run the schedule or a terminal started
RUN_ENDED = "run-ended"  # the event that reloads Source health once a job has ended


@dataclass(frozen=True)
class Cap:
    name: str
    spent: str | None  # None: nothing recorded yet
    limit: str
    scope: str  # what the limit applies to
    share: float | None = None  # spent / limit, for the gauge


@dataclass(frozen=True)
class SourceHealth:
    label: str
    enabled: bool
    fetched: datetime | None
    ok: bool | None
    code: str | None
    new: int  # Postings first seen from this Source on the day of its last fetch


# ---------- Pages and fragments ----------

@router.get("/runs", response_class=HTMLResponse)
def runs(request: Request, job: str | None = None) -> HTMLResponse:
    shell = page(request, "runs")
    return render(request, "runs.html", shell, **_jobs_context(for_app(request.app), job),
                  caps=caps(shell.vault), health=source_health(shell.vault),
                  history=list(reversed(data.runs(shell.vault)[:HISTORY])))


@router.get("/runs/jobs", response_class=HTMLResponse)
def jobs_fragment(request: Request, job: str | None = None,
                  was_running: str | None = None) -> HTMLResponse:
    """The job cards. `was_running`: the cards polling showed a job running; when none
    runs now, the response fires `run-ended` so Source health reloads."""
    context = _jobs_context(for_app(request.app), job)
    response = render(request, "runs_jobs.html", page(request, "runs"), **context)
    if was_running and not context["running"]:
        response.headers["HX-Trigger"] = RUN_ENDED
    return response


@router.get("/runs/health", response_class=HTMLResponse)
def health_fragment(request: Request) -> HTMLResponse:
    shell = page(request, "runs")
    return render(request, "runs_health.html", shell, health=source_health(shell.vault))


@router.get("/runs/log", response_class=HTMLResponse)
def log_fragment(request: Request, job: str | None = None) -> HTMLResponse:
    return render(request, "runs_log.html", page(request, "runs"),
                  **_jobs_context(for_app(request.app), job))


@router.get("/runs/caps", response_class=HTMLResponse)
def caps_fragment(request: Request) -> HTMLResponse:
    shell = page(request, "runs")
    running = any(state.running for state in for_app(request.app).statuses())
    return render(request, "runs_caps.html", shell, caps=caps(shell.vault), running=running,
                  poll=FAST_POLL if running else SLOW_POLL)


@router.get("/runs/summary", response_class=HTMLResponse)
def summary_fragment(request: Request, run: str) -> HTMLResponse:
    shell = page(request, "runs")
    found = next((item for item in data.runs(shell.vault) if item.run_id == run), None)
    return render(request, "runs_summary.html", shell, run=found)


@router.post("/runs/start/{key}", response_class=HTMLResponse)
def start(request: Request, key: str, days: Annotated[str, Form()] = "") -> HTMLResponse:
    return _act(request, key, "start", days.strip())


@router.post("/runs/stop/{key}", response_class=HTMLResponse)
def stop(request: Request, key: str) -> HTMLResponse:
    return _act(request, key, "stop")


@router.post("/runs/kill", response_class=HTMLResponse)
def kill(request: Request) -> HTMLResponse:
    return _switch(request, "--kill")


@router.post("/runs/release", response_class=HTMLResponse)
def release(request: Request) -> HTMLResponse:
    return _switch(request, "--release")


@router.post("/runs/dry-run", response_class=HTMLResponse)
def dry_run(request: Request, value: Annotated[str, Form()] = "") -> HTMLResponse:
    """The header's Dry run switch: `dry_run` of the run note, through jobpipe-settings."""
    shell = page(request, "runs")
    result = run_command(shell.vault, "jobpipe-settings", "set", RUN_NOTE, "dry_run", value)
    if not result.ok:
        return render(request, "runs_notice.html", shell, notice=result.detail,
                      hint=result.hint)
    return _reload(shell, None)


def _act(request: Request, key: str, action: str, days: str = "") -> HTMLResponse:
    shell = page(request, "runs")
    runner = for_app(request.app)
    try:
        if action == "start":
            if days and not days.isdigit():
                raise JobRefused(f"{days!r} is not a number of days.",
                                 "Choose a number of days in the list.")
            runner.start(key, int(days) if days else None)
        else:
            runner.stop(key)
    except JobRefused as refused:
        return render(request, "runs_jobs.html", shell,
                      **_jobs_context(runner, key),
                      notice=refused.detail, hint=refused.hint)
    return _reload(shell, key)


def _switch(request: Request, flag: str) -> HTMLResponse:
    shell = page(request, "runs")
    result = run_command(shell.vault, "jobpipe-run", flag)
    if not result.ok:
        return render(request, "runs_notice.html", shell, notice=result.detail,
                      hint=result.hint)
    return _reload(shell, None)


def _reload(shell: Page, job: str | None) -> HTMLResponse:
    """Load the Runs page again (its header too: the kill switch shows there)."""
    return HTMLResponse("", headers={"HX-Redirect": shell.href("/runs", job=job)})


def _jobs_context(runner: Runner, job: str | None) -> dict[str, Any]:
    """The job cards, the selected job (`job`, else the running one, else the first)
    and its log, and how often to poll them."""
    states = runner.statuses()
    by_key = {state.job.key: state for state in states}
    selected = by_key.get(job or "") or next(
        (state for state in states if state.running), None) or (states[0] if states else None)
    running = any(state.running for state in states)
    return {
        "states": states, "selected": selected, "running": running,
        "day_choices": DAY_CHOICES,
        "poll": FAST_POLL if running else SLOW_POLL,
        "log_poll": FAST_POLL if selected and selected.running else SLOW_POLL,
        "lines": [log_line(line) for line in runner.log_tail(selected.job.key)]
        if selected else [],
    }


# ---------- Readers ----------

def caps(vault: Path) -> list[Cap]:
    """The run limits of the running or last run, with what it spent."""
    record = data.run_marker_record(vault) or {}
    limits = _limits(record.get("limits"))
    started = data.parse_utc(record.get("started"))
    ended = data.parse_utc(record.get("ended")) or datetime.now(timezone.utc)
    cost = float(record["cost_eur"]) if _number(record.get("cost_eur")) else None
    calls = record.get("tool_calls")
    tokens = record.get("tokens")
    elapsed = (ended - started).total_seconds() if started else None
    return [
        Cap("Cost", f"€{cost:.2f}" if cost is not None else None,
            f"€{limits.max_cost_eur:.2f}", "a try, paid tools",
            min(cost / limits.max_cost_eur, 1.0) if cost is not None and limits.max_cost_eur
            else None),
        Cap("Calls", str(calls) if isinstance(calls, int) else None,
            str(limits.max_calls), "a Posting"),
        Cap("Tokens", f"{tokens:,}" if isinstance(tokens, int) else None,
            f"{limits.max_tokens:,}", "a Posting"),
        Cap("Time", _duration(elapsed) if elapsed is not None else None,
            _duration(limits.posting_seconds), "a Posting"),
    ]


def source_health(vault: Path) -> list[SourceHealth]:
    """Each Source's last fetch from the trace (the alert Sources share theirs)."""
    sources, _ = data.sources(vault)
    tools = {_tool(command): command for command in (ALERTS_FETCH, *BOARD_FETCHES.values())}
    last: dict[str, dict[str, Any]] = {}
    for line in data.trace_lines(vault):
        tool = line.get("tool")
        if tool in tools and data.parse_utc(line.get("ts")):
            if tool not in last or str(line["ts"]) >= str(last[tool]["ts"]):
                last[tool] = line
    new = _first_seen(vault)
    found = []
    for source in sources:
        command = BOARD_FETCHES.get(source.name) or (
            ALERTS_FETCH if source.name.endswith("_alert") else None)
        fetch = last.get(_tool(command)) if command else None
        fetched = data.parse_utc(fetch.get("ts")) if fetch else None
        code = fetch.get("code") if fetch else None
        found.append(SourceHealth(
            label=source.label, enabled=source.enabled, fetched=fetched,
            ok=fetch.get("exit") == 0 if fetch else None,
            code=code if isinstance(code, str) else None,
            new=new.get((source.name, fetched.date()), 0) if fetched else 0))
    return found


def _first_seen(vault: Path) -> dict[tuple[str, date], int]:
    """How many Postings each Source brought in first, by day (UTC)."""
    counts: dict[tuple[str, date], int] = {}
    for posting in data.postings(vault).values():
        day = _day(posting.get("first_seen"))
        sources = posting.get("sources") or []
        if day is None or not isinstance(sources, list) or not sources:
            continue
        key = (str(sources[0]), day)
        counts[key] = counts.get(key, 0) + 1
    return counts


def _day(value: Any) -> date | None:
    if isinstance(value, datetime):
        return value.astimezone(timezone.utc).date() if value.tzinfo else value.date()
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def _tool(command: str | None) -> str:
    return (command or "").removeprefix("jobpipe-").replace("-", "_")


def _limits(value: Any) -> Limits:
    defaults = Limits()
    if not isinstance(value, dict):
        return defaults
    known = {key: value[key] for key in ("max_calls", "max_tokens", "posting_seconds",
                                         "repeats", "max_cost_eur") if _number(value.get(key))}
    return Limits(**known)


def _number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _duration(seconds: float | None) -> str:
    """"42s", "2m 14s", "1h 05m"."""
    if seconds is None:
        return "–"
    minutes, rest = divmod(int(seconds), 60)
    hours, minutes = divmod(minutes, 60)
    if hours:
        return f"{hours}h {minutes:02d}m"
    return f"{minutes}m {rest:02d}s" if minutes else f"{rest}s"


TEMPLATES.env.filters["runs_duration"] = _duration
