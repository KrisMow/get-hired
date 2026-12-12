"""Read-only readers of the vault for the UI.

They never write and never take a lock. A note that cannot be read right now (mid-write,
broken YAML) is skipped: the next refresh reads it again. A settings note the pipeline
would refuse does not break a page: the reader falls back and names the problem, which
the status line shows.

Every read goes through `vault_file`, which refuses a private path (`layout.is_private`):
the UI names and links those files for Obsidian but never reads them.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterator

from jobpipe import layout, markers, runmode
from jobpipe.errors import ToolError
from jobpipe.notes import NoteFormatError, read_note
from jobpipe.profiles import load_profiles
from jobpipe.run import RUN_MARKER, RUNS_DIR
from jobpipe.settings import GOAL_SENT, UI_NOTE, load_run_settings, load_sources

# Statuses an Application only reaches once a Draft of it went out.
SENT_STATUSES = frozenset({"sent", "followed_up", "replied", "in_discussion"})

_SOURCE_NAMES = {
    "france_travail": "France Travail", "hellowork": "HelloWork", "meteojob": "Meteojob",
    "free_work": "Free-Work", "wttj": "Welcome to the Jungle", "apec": "APEC",
    "apec_alert": "APEC alerts", "indeed_alert": "Indeed alerts",
    "linkedin_alert": "LinkedIn alerts", "wttj_alert": "WTTJ alerts",
    "hellowork_alert": "HelloWork alerts",
}


class PrivatePath(Exception):
    """A path the UI must never read (layout.PRIVATE)."""


def vault_file(vault: Path, relative: str) -> Path:
    """The file at a vault-relative path, refused when private or outside the vault."""
    root = vault.resolve()
    path = (vault / relative).resolve()
    if not path.is_relative_to(root):
        raise PrivatePath(f"{relative} is outside the vault")
    for name in (relative.replace("\\", "/"), path.relative_to(root).as_posix()):
        if layout.is_private(name):
            raise PrivatePath(f"{relative} is private: the UI never reads it")
    return path


# Parsed frontmatter by path, valid while the file's mtime and size are unchanged, so a page
# re-parses only the notes that changed since the last request. The dicts are shared between
# callers: treat them as read-only (these readers never write).
_FRONT_CACHE: dict[Path, tuple[int, int, dict[str, Any]]] = {}


def front(vault: Path, relative: str) -> dict[str, Any] | None:
    """A note's frontmatter, or None when it is missing or cannot be read right now."""
    try:
        path = vault_file(vault, relative)
        stat = path.stat()
        cached = _FRONT_CACHE.get(path)
        if cached and cached[:2] == (stat.st_mtime_ns, stat.st_size):
            return cached[2]
        found, _ = read_note(path)
    except (OSError, UnicodeDecodeError, NoteFormatError):
        return None
    _FRONT_CACHE[path] = (stat.st_mtime_ns, stat.st_size, found)
    return found


def note(vault: Path, relative: str) -> tuple[dict[str, Any], str] | None:
    """A note's frontmatter and body, or None when it is missing or cannot be read now."""
    try:
        return read_note(vault_file(vault, relative))
    except (OSError, UnicodeDecodeError, NoteFormatError):
        return None


def fronts(vault: Path, folder: str) -> dict[str, dict[str, Any]]:
    """Every readable note's frontmatter in a vault folder, by file name without .md."""
    found = {}
    directory = vault_file(vault, folder)
    for path in sorted(directory.glob("*.md")) if directory.is_dir() else []:
        note = front(vault, f"{folder}/{path.name}")
        if note is not None:
            found[path.stem] = note
    return found


def postings(vault: Path) -> dict[str, dict[str, Any]]:
    return fronts(vault, layout.POSTINGS)


def applications(vault: Path) -> dict[str, dict[str, Any]]:
    return fronts(vault, layout.APPLICATIONS)


def under_profile(note: dict[str, Any], profile: str | None) -> bool:
    """Whether a Posting or Application shows under the Profile filter (None: All)."""
    return profile is None or note.get("profile") == profile


def is_sent(application: dict[str, Any]) -> bool:
    """Whether a Draft of the Application went out: a Draft records `sent_at`, or the
    Candidate set a status only a sent Application has (recorded at the next run)."""
    drafts = application.get("drafts") or []
    return (any(isinstance(draft, dict) and draft.get("sent_at") for draft in drafts)
            or application.get("status") in SENT_STATUSES)


# ---------- The shell: Profiles, Sources, status ----------

@dataclass(frozen=True)
class ProfileItem:
    slug: str
    town: str
    enabled: bool


@dataclass(frozen=True)
class SourceItem:
    name: str
    label: str
    enabled: bool


@dataclass(frozen=True)
class Status:
    dry_run: bool
    kill_switch: bool
    problems: tuple[str, ...]  # settings the pipeline would refuse, in its own words


def profiles(vault: Path) -> tuple[list[ProfileItem], str | None]:
    """Every Profile (slug order) and, when the pipeline would refuse one, its error.
    A refused Profile set is read leniently instead, so the pages still show."""
    try:
        return [ProfileItem(p.slug, p.search.location, p.enabled)
                for p in load_profiles(vault)], None
    except ToolError as error:
        problem = error.detail
    items = []
    for slug in layout.profile_slugs(vault):
        search = front(vault, layout.search_note(slug)) or {}
        items.append(ProfileItem(slug, str(search.get("location") or ""),
                                 search.get("enabled") is not False))
    return items, problem


def source_label(name: str) -> str:
    return _SOURCE_NAMES.get(name) or name.replace("_", " ").title()


def sources(vault: Path) -> tuple[list[SourceItem], str | None]:
    """Every Source of the sources note, the enabled ones first, and its error if any."""
    try:
        found = load_sources(vault)
    except ToolError as error:
        return [], error.detail
    items = [SourceItem(name, source_label(name), found.is_enabled(name))
             for name in found.config]
    return sorted(items, key=lambda item: not item.enabled), None


def status(vault: Path) -> Status:
    problems = []
    try:
        dry_run = load_run_settings(vault).dry_run
    except ToolError as error:
        dry_run, problems = False, [error.detail]
    return Status(dry_run=dry_run, kill_switch=runmode.kill_switch_on(vault),
                  problems=tuple(problems))


def goal_sent(vault: Path) -> int:
    """`goal_sent` of the UI settings note: how many good applications to send."""
    goal = (front(vault, UI_NOTE) or {}).get("goal_sent")
    if isinstance(goal, bool) or not isinstance(goal, int) or goal < 1:
        return GOAL_SENT
    return goal


# ---------- Runs ----------

@dataclass(frozen=True)
class LastRun:
    run_id: str
    ended: datetime  # UTC
    ok: bool
    code: str | None  # the error code when it failed
    dry_run: bool | None  # None: not recorded (a run that ended before its summary)
    seconds: float | None = None  # how long it took, when recorded
    stopped: bool = False  # stopped by a signal (the UI's Stop, Ctrl-C)
    summary: dict[str, Any] | None = None  # the agent's run summary: counts, cost_eur…
    measured: dict[str, Any] | None = None  # what the wrapper measured of that attempt


def last_run(vault: Path) -> LastRun | None:
    """The latest run of the run wrapper (see `runs`)."""
    found = runs(vault)
    return found[0] if found else None


def runs(vault: Path) -> list[LastRun]:
    """The run wrapper's runs, latest first, from the trace's `tool: run` lines and
    the run marker's record.

    The last such line of a run id is the wrapper's own (it is written as the run
    ends). A failed one is a failed run; an OK one counts only when the run saved a
    summary in logs/runs/, which leaves out `jobpipe-run --kill` and `--release`.
    The run marker's record (jobpipe.markers) is more exact for the run it names:
    whether it was a dry run even when it failed, and a run stopped by a signal,
    which writes no trace line."""
    summaries = _run_summaries(vault)
    ended: dict[str, dict[str, Any]] = {}
    for line in trace_lines(vault):
        if line.get("tool") == "run" and isinstance(line.get("run_id"), str):
            ended[line["run_id"]] = line
    found: dict[str, LastRun] = {}
    for run_id, line in ended.items():
        ok = line.get("exit") == 0
        moment = parse_utc(line.get("ts"))
        if (ok and run_id not in summaries) or moment is None:
            continue
        record = summaries.get(run_id) or {}
        duration = line.get("duration_ms")
        found[run_id] = LastRun(
            run_id=run_id, ended=moment, ok=ok, code=None if ok else line.get("code"),
            dry_run=_bool(record.get("dry_run")),
            seconds=duration / 1000 if isinstance(duration, (int, float)) else None,
            summary=_dict(record.get("summary")), measured=_dict(record.get("measured")))
    marker = run_marker_record(vault)
    if marker and isinstance(marker.get("run_id"), str) and parse_utc(marker.get("ended")):
        found[marker["run_id"]] = _with_marker(found.get(marker["run_id"]), marker)
    return sorted(found.values(), key=lambda run: run.ended, reverse=True)


def run_marker_record(vault: Path) -> dict[str, Any] | None:
    """The run marker's record: the run in progress, or how the last one ended."""
    return json_file(vault, markers.record_path(vault, RUN_MARKER).relative_to(vault)
                     .as_posix())


def _with_marker(run: LastRun | None, marker: dict[str, Any]) -> LastRun:
    ended = parse_utc(marker.get("ended"))
    started = parse_utc(marker.get("started"))
    assert ended is not None
    seconds = (ended - started).total_seconds() if started else None
    ok = marker.get("ok") is True
    code = marker.get("code") if isinstance(marker.get("code"), str) else None
    if run is None:
        return LastRun(run_id=str(marker["run_id"]), ended=ended, ok=ok, code=code,
                       dry_run=_bool(marker.get("dry_run")), seconds=seconds,
                       stopped=marker.get("stopped") is True)
    return replace(run, ok=ok, code=code if not ok else None,
                   dry_run=_bool(marker.get("dry_run")),
                   stopped=marker.get("stopped") is True,
                   seconds=run.seconds if run.seconds is not None else seconds)


def parse_utc(value: Any) -> datetime | None:
    """A "YYYY-MM-DDTHH:MM:SSZ" time (the trace's), or None."""
    try:
        return datetime.strptime(str(value), "%Y-%m-%dT%H:%M:%SZ").replace(
            tzinfo=timezone.utc)
    except ValueError:
        return None


def json_file(vault: Path, relative: str) -> dict[str, Any] | None:
    """A JSON object file of the vault, or None when missing or unreadable right now."""
    try:
        found = json.loads(vault_file(vault, relative).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None
    return found if isinstance(found, dict) else None


def _bool(value: Any) -> bool | None:
    return value if isinstance(value, bool) else None


def _dict(value: Any) -> dict[str, Any] | None:
    return value if isinstance(value, dict) else None


def next_run(time: str, now: datetime) -> datetime:
    """The next local moment at "HH:MM" after `now` (an aware datetime)."""
    local = now.astimezone()
    hour, minute = (int(part) for part in time.split(":"))
    moment = local.replace(hour=hour, minute=minute, second=0, microsecond=0)
    return moment if moment > local else moment + timedelta(days=1)


def _run_summaries(vault: Path) -> dict[str, dict[str, Any]]:
    """Each saved run summary by run id: the record of its last attempt."""
    found: dict[str, dict[str, Any]] = {}
    folder = vault_file(vault, RUNS_DIR)
    for path in sorted(folder.glob("*.json")) if folder.is_dir() else []:
        record = json_file(vault, f"{RUNS_DIR}/{path.name}")
        if record is None or not isinstance(record.get("run_id"), str):
            continue
        known = found.get(record["run_id"])
        if known is None or _attempt(record) >= _attempt(known):
            found[record["run_id"]] = record
    return found


def _attempt(record: dict[str, Any]) -> int:
    number = record.get("attempt")
    return number if isinstance(number, int) else 0


def trace_lines(vault: Path) -> Iterator[dict[str, Any]]:
    """Every readable line of the trace logs, oldest day first."""
    folder = vault_file(vault, layout.LOGS)
    for path in sorted(folder.glob("trace-*.jsonl")) if folder.is_dir() else []:
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        for raw in text.splitlines():
            try:
                line = json.loads(raw)
            except json.JSONDecodeError:
                continue  # a line being written
            if isinstance(line, dict):
                yield line


def run_records(vault: Path) -> list[dict[str, Any]]:
    """Every readable run summary record of logs/runs/ (one per attempt), file order."""
    found = []
    folder = vault_file(vault, RUNS_DIR)
    for path in sorted(folder.glob("*.json")) if folder.is_dir() else []:
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            continue
        if isinstance(record, dict) and isinstance(record.get("run_id"), str):
            found.append(record)
    return found
