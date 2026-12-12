"""The Triage screen (`/triage`, spec §3).

- Tiles: Postings to label (in Triage, no Label yet), `maybe` Postings the sweep
  archives as stale within 2 days (7 days after it first saw the Label) and Postings
  labelled in the last 7 days (by the sweep's `labelled` event, or a Label set with
  jobpipe-decide and not swept yet).
- The table: the Postings in Triage under the Profile filter, as the Base's Triage
  and Profile triage views show them: each once, under its `profile` (an unscored
  Posting with no `profile` also under each Profile that found it), best priority
  first, then the newest. The score shown is the one of the Posting's `profile`, read
  from its `profiles` entry, so a Profile switched here shows its score at once
  (the sweep copies it flat at the next run).
- The Label buttons and the Profile select run jobpipe-decide; the row comes back
  with the result, or with the refusal's hint, and the tiles out of band.
- The side panel of the selected row: the ad, the Gates and Jev's answers, the
  must-haves met and missed, the Profile's flags, the original ad and Obsidian.
"""

from __future__ import annotations

import re
from html import escape
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import HTMLResponse

from jobpipe import clock, layout
from jobpipe.scoring import HARD_MISS_CAP
from jobpipe.triage import LABELS, STALE_AFTER
from jobpipe.ui import data
from jobpipe.ui.commands import run_command
from jobpipe.ui.runner import JobRefused, for_app
from jobpipe.ui.shell import Page, page, render

router = APIRouter()

IN_TRIAGE = "to_triage"
EXPIRING_WITHIN = timedelta(days=2)
WEEK = timedelta(days=7)
CLEAR = "clear"
_POSTING_ID = re.compile(r"p-[0-9a-f]{12}")
_DEPARTMENT = re.compile(r"^\s*\d[\dAB]?\s*-\s*")  # "31 - Toulouse" -> "Toulouse"

# The Gates and flags in the Candidate's words; any other is its id made readable.
GATE_NAMES = {
    "training_funnel": "Training course", "vivier": "CV collection",
    "too_senior": "Too senior", "lead_role": "Lead role", "location": "Location",
}
POSTER_COLOURS = {"direct": "cyan", "interim": "violet", "agency": "amber",
                  "esn": "cyan", "unknown": "grey"}


def readable(name: str) -> str:
    return GATE_NAMES.get(name) or name.replace("_", " ").capitalize()


# ---------- Reading the Postings ----------

def shows_under(front: dict[str, Any], profile: str | None) -> bool:
    """Whether a Posting shows under the Profile filter, as the Profile triage view
    has it: its `profile`, or no `profile` and found by that Profile."""
    if profile is None:
        return True
    shown = front.get("profile")
    return shown == profile or (not shown and profile in (front.get("found_by") or []))


def _entry(front: dict[str, Any]) -> dict[str, Any] | None:
    """The `profiles` entry of the Posting's `profile`, or None when that Profile did
    not judge it."""
    judged = front.get("profiles")
    entry = judged.get(front.get("profile")) if isinstance(judged, dict) else None
    return entry if isinstance(entry, dict) else None


def _number(value: Any) -> float | None:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) \
        else None


def _moment(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        moment = value
    else:
        try:
            moment = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        except ValueError:
            return None
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def _events(front: dict[str, Any]) -> list[dict[str, Any]]:
    return [event for event in front.get("events") or [] if isinstance(event, dict)]


@dataclass(frozen=True)
class Gate:
    name: str
    passes: float | None  # Jev's probability that it passes
    unsure: bool

    @property
    def answer(self) -> str:
        if self.unsure:
            return "Unsure"
        return "Yes" if self.passes is not None and self.passes >= 0.5 else "No"


@dataclass(frozen=True)
class Flag:
    name: str
    value: str


@dataclass
class Row:
    pid: str
    note: str  # vault-relative
    title: str
    company: str
    town: str
    poster_type: str
    contract: str
    url: str
    text: str
    profile: str | None
    choices: list[str]  # the Profiles it can be shown under
    label: str | None
    score: float | None
    priority: float | None
    first_seen: str
    net_min: float | None
    net_max: float | None
    why: list[str]
    others: list[tuple[str, float | None]]
    gates: list[Gate] = field(default_factory=list)
    must_cov: float | None = None
    hard_miss: int | None = None
    nice_cov: float | None = None
    flags: list[Flag] = field(default_factory=list)
    error: str | None = None  # a refused decision's hint
    error_detail: str | None = None  # and its detail, shown on hover

    @property
    def poster_colour(self) -> str:
        return POSTER_COLOURS.get(self.poster_type, "grey")

    @property
    def fit_colour(self) -> str:
        if self.score is None:
            return "grey"
        return "green" if self.score >= 0.7 else "amber" if self.score >= 0.35 else "red"

    @property
    def net(self) -> str:
        """The estimated net per month: "1 950 EUR", "1 800-2 100 EUR" or empty."""
        low, high = self.net_min, self.net_max
        if low is None and high is None:
            return ""
        shown = [f"{round(value):_}".replace("_", " ") for value in (low, high)
                 if value is not None]
        return "-".join(dict.fromkeys(shown)) + " EUR"


def why_in_triage(front: dict[str, Any], entry: dict[str, Any] | None) -> list[str]:
    """Why the Posting waits for the Candidate, in plain words."""
    profile = front.get("profile")
    if entry is None:
        if profile:
            return [f"Not scored for {profile}"]
        found = list(front.get("found_by") or [])
        return ["Not scored" + (f": found by {len(found)} Profiles" if len(found) > 1 else "")]
    reasons = []
    unsure = [readable(str(gate)).lower() for gate in entry.get("unsure_gates") or []]
    if unsure:
        reasons.append("Jev unsure: " + ", ".join(unsure))
    if _number(entry.get("score")) is None:
        reasons.append("No score: no must-haves" if entry.get("must_cov") is None
                       else "No score")
    missed = entry.get("hard_miss")
    if isinstance(missed, int) and missed >= HARD_MISS_CAP:
        reasons.append(f"{missed} must-haves missed")
    return reasons or ["Fit between the lines"]


def _gates(entry: dict[str, Any] | None) -> list[Gate]:
    if entry is None or not isinstance(entry.get("gates"), dict):
        return []
    unsure = set(entry.get("unsure_gates") or [])
    return [Gate(readable(str(name)), _number(value), name in unsure)
            for name, value in entry["gates"].items()]


def _flags(entry: dict[str, Any] | None) -> list[Flag]:
    flags = entry.get("flags") if entry else None
    if not isinstance(flags, dict):
        return []
    shown = []
    for qid, flag in flags.items():
        answer = flag.get("answer") if isinstance(flag, dict) else flag
        number = _number(answer)
        value = f"{number:.0%}" if number is not None else str(answer).replace("_", " ")
        shown.append(Flag(readable(str(qid)), value))
    return shown


def row(vault: Path, pid: str, front: dict[str, Any]) -> Row:
    entry = _entry(front)
    profile = front.get("profile")
    judged = front.get("profiles")
    judged = judged if isinstance(judged, dict) else {}
    found = [slug for slug in front.get("found_by") or [] if layout.is_profile(vault, slug)]
    choices = sorted(set(found) | ({profile} if profile else set()))
    others = sorted(((slug, _number((entry_ or {}).get("score")))
                     for slug, entry_ in judged.items() if slug != profile),
                    key=lambda item: (-(item[1] if item[1] is not None else -1), item[0]))
    source = entry if entry is not None else front
    missed = source.get("hard_miss")
    return Row(
        pid=pid, note=f"{layout.POSTINGS}/{pid}.md",
        title=str(front.get("title") or pid),
        company=str(front.get("company_raw") or ""),
        town=_DEPARTMENT.sub("", str(front.get("location_raw") or "")),
        poster_type=str(front.get("poster_type") or "unknown"),
        contract=str(front.get("contract") or ""),
        url=str(front.get("url") or ""), text=str(front.get("text") or ""),
        profile=profile, choices=choices,
        label=front.get("label") if front.get("label") in LABELS else None,
        score=_number(source.get("score")), priority=_number(source.get("priority")),
        first_seen=str(front.get("first_seen") or ""),
        net_min=_number(front.get("salary_net_min")),
        net_max=_number(front.get("salary_net_max")),
        why=why_in_triage(front, entry), others=others, gates=_gates(entry),
        must_cov=_number(source.get("must_cov")),
        hard_miss=missed if isinstance(missed, int) else None,
        nice_cov=_number(source.get("nice_cov")), flags=_flags(entry),
    )


def rows(vault: Path, postings: dict[str, dict[str, Any]], profile: str | None) -> list[Row]:
    found = [row(vault, str(front.get("id") or stem), front)
             for stem, front in postings.items()
             if front.get("status") == IN_TRIAGE and shows_under(front, profile)]
    # The Base's sort: priority, then first seen, both highest first; a Posting
    # with no priority after those with one.
    found.sort(key=lambda item: item.first_seen, reverse=True)
    found.sort(key=lambda item: (item.priority is None, -(item.priority or 0.0)))
    return found


# ---------- The tiles ----------

@dataclass(frozen=True)
class Tiles:
    to_label: int
    maybe_expiring: int
    labelled_week: int


def _labelled_at(front: dict[str, Any]) -> list[datetime]:
    """When a Label was set: the sweep's `labelled` events, and jobpipe-decide's
    `decided` events that set one."""
    found = []
    for event in _events(front):
        detail = str(event.get("detail") or "")
        if event.get("type") == "labelled" or (
                event.get("type") == "decided" and detail.startswith("label:")
                and not detail.endswith("-> none")):
            moment = _moment(event.get("ts"))
            if moment is not None:
                found.append(moment)
    return found


def _stale_at(front: dict[str, Any]) -> datetime | None:
    """When the sweep archives a `maybe` Posting as stale: 7 days after its latest
    `labelled` event, when that event is for `maybe`."""
    labelled = [event for event in _events(front) if event.get("type") == "labelled"]
    if not labelled or labelled[-1].get("detail") != "maybe":
        return None
    moment = _moment(labelled[-1].get("ts"))
    return moment + STALE_AFTER if moment else None


def tiles(postings: dict[str, dict[str, Any]], profile: str | None, now: datetime) -> Tiles:
    shown = [front for front in postings.values() if shows_under(front, profile)]
    triage = [front for front in shown if front.get("status") == IN_TRIAGE]
    expiring = 0
    for front in triage:
        stale = _stale_at(front) if front.get("label") == "maybe" else None
        expiring += stale is not None and stale - now <= EXPIRING_WITHIN
    return Tiles(
        to_label=sum(not front.get("label") for front in triage),
        maybe_expiring=expiring,
        labelled_week=sum(any(now - moment <= WEEK for moment in _labelled_at(front))
                          for front in shown),
    )


# ---------- Routes ----------

def _checked(pid: str) -> str:
    if not _POSTING_ID.fullmatch(pid):
        raise HTTPException(404, "No such Posting.")
    return pid


def _row_of(shell: Page, pid: str) -> Row | None:
    front = data.front(shell.vault, f"{layout.POSTINGS}/{pid}.md")
    return row(shell.vault, pid, front) if front is not None else None


@router.get("/triage", response_class=HTMLResponse)
def triage(request: Request) -> HTMLResponse:
    shell = page(request, "triage")
    postings = data.postings(shell.vault)
    found = rows(shell.vault, postings, shell.profile)
    wanted = request.query_params.get("row")
    selected = next((item for item in found if item.pid == wanted),
                    found[0] if found else None)
    return render(request, "triage.html", shell, rows=found, selected=selected,
                  tiles=tiles(postings, shell.profile, clock.now()))


@router.get("/triage/{pid}/panel", response_class=HTMLResponse)
def panel(request: Request, pid: str) -> HTMLResponse:
    shell = page(request, "triage")
    item = _row_of(shell, _checked(pid))
    if item is None:
        raise HTTPException(404, "No such Posting.")
    return render(request, "triage_panel.html", shell, selected=item)


def _decided(request: Request, pid: str, *args: str) -> HTMLResponse:
    """Run jobpipe-decide, then answer the Posting's row and the tiles."""
    shell = page(request, "triage")
    result = run_command(shell.vault, "jobpipe-decide", *args, "--posting-id", pid)
    item = _row_of(shell, pid)
    error = None if result.ok else result.hint or result.detail
    detail = None if result.ok else result.detail
    if item is not None:
        item.error, item.error_detail = error, detail
    return render(request, "triage_row.html", shell, item=item, pid=pid, error=error,
                  error_detail=detail,
                  tiles=tiles(data.postings(shell.vault), shell.profile, clock.now()),
                  oob=True)


@router.post("/triage/drafts", response_class=HTMLResponse)
def drafts(request: Request) -> HTMLResponse:
    """Prepare Drafts now: the Runs screen's `drafts` job, a run without its fetches."""
    shell = page(request, "triage")
    try:
        for_app(request.app).start("drafts")
    except JobRefused as refused:
        return HTMLResponse(f'<span class="row-error">{escape(refused.detail)} {escape(refused.hint)}</span>')
    return HTMLResponse(f'Started. <a href="{escape(shell.href("/runs", job="drafts"))}">Watch it on Runs</a>.')


@router.post("/triage/{pid}/label", response_class=HTMLResponse)
def label(request: Request, pid: str, value: str = Form(...)) -> HTMLResponse:
    if value not in (*LABELS, CLEAR):
        raise HTTPException(400, "Not a Label.")
    return _decided(request, _checked(pid), "label", value)


@router.post("/triage/{pid}/profile", response_class=HTMLResponse)
def profile(request: Request, pid: str, slug: str = Form(...)) -> HTMLResponse:
    if not layout.is_profile_slug(slug):
        raise HTTPException(400, "Not a Profile.")
    return _decided(request, _checked(pid), "profile", slug)
