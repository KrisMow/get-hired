"""The Sources screen (`/sources`, spec §6).

- A card per Source of 3-settings/sources.md, the busiest first (most new Postings
  over the last 30 days, then the ones switched on, then the note's order): its name
  and kind, the on/off switch (`jobpipe-settings`, `sources.<id>.enabled`), its
  limits, its last fetch from the trace with the new Postings of that day, a badge
  when that fetch failed (E101 to E106, its code) or brought nothing (E104), and a
  small Postings-per-day line (drawn with ECharts from the figures inlined as JSON).
  The alert Sources share one fetch (jobpipe-fetch-alerts): its line is theirs.
- Source health: the zero-result and blocked alerts (E1xx escalations) of the last
  run's summary, or "No alerts".
- Wanted by Profiles, no reader yet: the platforms of each Profile's
  wanted-sources.md, with how many Profiles want each; a platform one of the Sources
  now reads is left out.

A Posting counts for the Source that first sighted it (`sources[0]`), on the local
day of its `first_seen`, as on the Dashboard; under a Profile filter, only the
Postings that Profile found (`found_by`), and only the platforms it wants.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse

from jobpipe import clock, layout
from jobpipe.errors import CODES, ToolError
from jobpipe.settings import (SOURCES_NOTE, Sources, board_limits, france_travail_max_offers,
                              load_sources)
from jobpipe.ui import data
from jobpipe.ui.commands import run_command
from jobpipe.ui.runner import ALERTS_FETCH, BOARD_FETCHES
from jobpipe.ui.shell import Page, page, render

router = APIRouter()

DAYS = 30  # how far back the Postings-per-day line reaches, today included
EMPTY = "E104"


@dataclass(frozen=True)
class SourceCard:
    name: str
    label: str
    kind: str
    enabled: bool
    limits: list[str]
    fetched: datetime | None  # the last fetch, from the trace
    ok: bool | None  # None: never fetched
    code: str | None  # the error code of the last fetch
    new: int  # Postings first seen from it on the (local) day of its last fetch
    per_day: list[int] = field(default_factory=list)

    @property
    def total(self) -> int:
        return sum(self.per_day)

    @property
    def badge(self) -> tuple[str, str, str] | None:
        """(colour, words, meaning) when the last fetch failed or brought nothing."""
        if self.ok is not False:
            return None
        meaning = CODES[self.code].title if self.code in CODES else ""
        if self.code == EMPTY:
            return "amber", "Brought nothing", meaning
        return "red", "Fetch failed", meaning


@dataclass(frozen=True)
class Alert:
    code: str
    detail: str


@dataclass(frozen=True)
class Health:
    run: data.LastRun | None
    alerts: list[Alert]


@dataclass(frozen=True)
class Wanted:
    name: str
    profiles: int


# ---------- Pages ----------

@router.get("/sources", response_class=HTMLResponse)
def view(request: Request, saved: str | None = None) -> HTMLResponse:
    shell = page(request, "sources")
    now = clock.now()
    cards = source_cards(shell.vault, shell.profile, now)
    days = _days(now)
    saved_card = next((card for card in cards if card.name == saved), None)
    return render(request, "sources.html", shell, cards=cards,
                  figures={"days": [day.isoformat() for day in days],
                           "counts": {card.name: card.per_day for card in cards}},
                  health=health(shell.vault),
                  wanted=wanted(shell.vault, shell, {card.name for card in cards}),
                  saved=saved_card, sources_note=SOURCES_NOTE, notice=None)


@router.post("/sources/toggle", response_class=HTMLResponse)
def toggle(request: Request, source: Annotated[str, Form()],
           value: Annotated[str, Form()] = "") -> HTMLResponse:
    """Switch a Source on or off through jobpipe-settings; on success the page loads
    again (the sidebar's Source dots follow), saying where it was saved."""
    shell = page(request, "sources")
    result = run_command(shell.vault, "jobpipe-settings", "set", SOURCES_NOTE,
                         f"sources.{source}.enabled", value)
    if not result.ok:
        return render(request, "sources_notice.html", shell, notice=result.detail,
                      hint=result.hint)
    return HTMLResponse("", headers={"HX-Redirect": shell.href("/sources", saved=source)})


# ---------- Readers ----------

def source_cards(vault: Path, profile: str | None, now: datetime) -> list[SourceCard]:
    items, _ = data.sources(vault)  # the header names a note the pipeline refuses
    try:
        found = load_sources(vault)
    except ToolError:
        found = None
    days = _days(now)
    index = {day: at for at, day in enumerate(days)}
    per_day: dict[str, list[int]] = {}
    by_day: Counter[tuple[str, date]] = Counter()
    for posting in data.postings(vault).values():
        sources = posting.get("sources")
        day = _local_day(posting.get("first_seen"))
        if not isinstance(sources, list) or not sources or day is None:
            continue
        if not _found_by(posting, profile):
            continue
        name = str(sources[0])
        by_day[(name, day)] += 1
        if day in index:
            per_day.setdefault(name, [0] * DAYS)[index[day]] += 1
    fetches = last_fetches(vault)
    order = {name: at for at, name in enumerate(found.config if found else ())}
    cards = []
    for item in items:
        fetch = fetches.get(_fetch_tool(item.name))
        fetched = data.parse_utc(fetch.get("ts")) if fetch else None
        code = fetch.get("code") if fetch else None
        cards.append(SourceCard(
            name=item.name, label=item.label, kind=kind(item.name), enabled=item.enabled,
            limits=limits(found, item.name) if found else [],
            fetched=fetched, ok=fetch.get("exit") == 0 if fetch else None,
            code=code if isinstance(code, str) else None,
            new=by_day[(item.name, fetched.astimezone().date())] if fetched else 0,
            per_day=per_day.get(item.name, [0] * DAYS)))
    return sorted(cards, key=lambda card: (-card.total, not card.enabled,
                                           order.get(card.name, len(order))))


def last_fetches(vault: Path) -> dict[str, dict[str, Any]]:
    """The last trace line of each fetch tool, by tool name."""
    tools = {_tool(command) for command in (ALERTS_FETCH, *BOARD_FETCHES.values())}
    last: dict[str, dict[str, Any]] = {}
    for line in data.trace_lines(vault):
        tool = line.get("tool")
        if tool in tools and data.parse_utc(line.get("ts")):
            if tool not in last or str(line["ts"]) >= str(last[tool]["ts"]):
                last[str(tool)] = line
    return last


def kind(name: str) -> str:
    if name.endswith("_alert"):
        return "Alert email"
    if name == "france_travail":
        return "Public job service"
    return "Job board"


def limits(found: Sources, name: str) -> list[str]:
    """Its limits in words, from the sources note (the pipeline's defaults when unset)."""
    try:
        if name.endswith("_alert"):
            return [f"Gmail label {found.inbox_label}",
                    f"emails of the last {found.lookback_days} days"]
        if name == "france_travail":
            return [f"up to {france_travail_max_offers(found)} offers a run"]
        if name in BOARD_FETCHES:
            board = board_limits(found, name)
            return [f"up to {board.max_offers} new job pages a run",
                    f"{board.max_pages} result {'page' if board.max_pages == 1 else 'pages'}"
                    " a query"]
    except ToolError as error:
        return [error.detail]
    return []


def health(vault: Path) -> Health:
    """The last run and its Source alerts: the E1xx escalations of its summary."""
    run = data.last_run(vault)
    escalations = (run.summary or {}).get("escalations") if run else None
    alerts = [Alert(str(item["code"]), str(item.get("detail") or ""))
              for item in escalations if isinstance(item, dict)
              and str(item.get("code", "")).startswith("E1")] \
        if isinstance(escalations, list) else []
    return Health(run=run, alerts=alerts)


def wanted(vault: Path, shell: Page, read: set[str]) -> list[Wanted]:
    """The platforms the Profiles want, most wanted first; under a Profile filter only
    the ones that Profile wants. `read`: the Sources of the sources note."""
    covered = {_key(name) for name in read}
    covered |= {_key(data.source_label(name)) for name in read}
    covered |= {_key(name.removesuffix("_alert")) for name in read}
    counts: Counter[str] = Counter()
    names: dict[str, str] = {}
    mine: set[str] = set()
    for profile in shell.profiles:
        front = data.front(vault, layout.wanted_sources_note(profile.slug)) or {}
        platforms = front.get("wanted_sources")
        seen = set()
        for platform in platforms if isinstance(platforms, list) else []:
            text = str(platform).strip()
            key = _key(text)
            if not key or key in covered or key in seen:
                continue
            seen.add(key)
            names.setdefault(key, text)
            counts[key] += 1
        if profile.slug == shell.profile:
            mine = seen
    shown = [key for key in counts if shell.profile is None or key in mine]
    return [Wanted(names[key], counts[key])
            for key in sorted(shown, key=lambda key: (-counts[key], names[key].lower()))]


def _days(now: datetime) -> list[date]:
    today = now.astimezone().date()
    return [today - timedelta(days=back) for back in range(DAYS - 1, -1, -1)]


def _local_day(value: Any) -> date | None:
    if isinstance(value, datetime):
        moment = value
    elif isinstance(value, date):
        return value
    elif isinstance(value, str) and value:
        try:
            moment = datetime.fromisoformat(value)
        except ValueError:
            return None
    else:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone().date()


def _found_by(posting: dict[str, Any], profile: str | None) -> bool:
    found_by = posting.get("found_by")
    return profile is None or (isinstance(found_by, list) and profile in found_by)


def _fetch_tool(name: str) -> str:
    command = BOARD_FETCHES.get(name) or (ALERTS_FETCH if name.endswith("_alert") else None)
    return _tool(command)


def _tool(command: str | None) -> str:
    """A command's name in the trace: jobpipe-fetch-alerts -> fetch_alerts."""
    return (command or "").removeprefix("jobpipe-").replace("-", "_")


def _key(name: str) -> str:
    """A platform name to compare: "Welcome to the Jungle" ~ "welcometothejungle"."""
    return re.sub(r"[^a-z0-9]", "", name.lower())
