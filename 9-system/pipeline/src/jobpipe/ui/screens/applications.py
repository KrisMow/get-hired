"""The Applications screen (`/applications`, spec §5): tracking after Approval.

- Tiles, as the Applications Base's views count them:
  Sent: a Draft of it went out (`data.is_sent`, the Dashboard's figure);
  Awaiting reply: the Sent and Followed up views (status `sent` or `followed_up`);
  Follow-ups due: a `sent` Application 5 working days after its initial Draft went
  out with no Follow-up yet (the next run writes it, as jobpipe-track-applications
  does), or whose Follow-up is written but not sent yet;
  Closed: the Closed view (status `closed`).
- Table: job, company, Profile, status, CV version, days since sent (from the last
  Draft sent, as the Base's formula), follow-up, outcome; the last active first.
- Side panel: the timeline from the Application's `events` (stages not reached
  greyed) and every event in order; the steps the status allows (Mark sent, In
  discussion, Close with an outcome), each a `jobpipe-decide application` run; the
  Send pack's message and the CV named and linked for Obsidian (private: never read).

Under a Profile filter, only the Applications under that Profile show.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse

from jobpipe import clock, layout, send_pack
from jobpipe.tools.decide import STEPS
from jobpipe.tools.track_applications import FOLLOW_UP_AFTER_WORKING_DAYS, OUTCOMES
from jobpipe.ui import data
from jobpipe.ui.commands import run_command
from jobpipe.ui.shell import Page, page, render

router = APIRouter()

_POSTING_ID = re.compile(r"p-[0-9a-f]{12}")
_CV_NAME = re.compile(r"^cv--([a-z]{2})--v(\d+)--")

# The steps after Approval this screen offers (jobpipe-decide application actions).
ACTIONS = {"sent": "Mark sent", "in-discussion": "In discussion", "close": "Close"}
AWAITING_REPLY = frozenset({"sent", "followed_up"})
FOLLOW_UP_WAITING = {"drafting": "being written", "to_approve": "waiting approval",
                     "approved": "approved, to send"}

# status -> (badge text, badge colour)
STATUS_BADGES = {
    "drafting": ("drafting", "orange"), "to_approve": ("waiting approval", "amber"),
    "approved": ("approved", "green"), "sent": ("sent", "cyan"),
    "followed_up": ("followed up", "cyan"), "replied": ("replied", "violet"),
    "in_discussion": ("in discussion", "violet"), "closed": ("closed", "grey"),
}
OUTCOME_BADGES = {"offer": "green", "rejected": "red", "no_reply": "grey",
                  "withdrawn": "grey"}


@dataclass(frozen=True)
class Row:
    pid: str
    note: str  # vault-relative path of the Application note
    job: str
    company: str
    profile: str
    status: str
    cv_version: str | None
    days_since_sent: int | None
    follow_up: str | None
    follow_up_due: bool
    outcome: str | None
    last_activity: str  # the last event's timestamp, for the order

    @property
    def badge(self) -> tuple[str, str]:
        return STATUS_BADGES.get(self.status, (self.status or "unknown", "grey"))

    @property
    def outcome_badge(self) -> str:
        return OUTCOME_BADGES.get(self.outcome or "", "grey")


@dataclass(frozen=True)
class Stage:
    name: str
    done: bool
    at: datetime | None
    note: str


@dataclass(frozen=True)
class Event:
    at: datetime | None
    raw_ts: str
    kind: str
    detail: str


@dataclass(frozen=True)
class Panel:
    row: Row
    stages: list[Stage]
    events: list[Event]
    actions: list[tuple[str, str]]  # (jobpipe-decide action, button text)
    message: str | None  # the Send pack's message, vault-relative (never read)
    cv_file: str | None  # the CV the Send pack links, vault-relative (never read)
    cv_fallback: str | None
    warning: str | None
    rejection_reason: str | None


@dataclass(frozen=True)
class Tiles:
    sent: int
    awaiting: int
    follow_ups: int
    closed: int


@dataclass(frozen=True)
class Screen:
    tiles: Tiles
    rows: list[Row]
    fronts: dict[str, dict[str, Any]]


# ---------- Reading ----------

def screen(vault: Path, profile: str | None, today: date) -> Screen:
    fronts = {pid: front for pid, front in data.applications(vault).items()
              if data.under_profile(front, profile)}
    rows = sorted((_row(vault, pid, front, today) for pid, front in fronts.items()),
                  key=lambda row: row.pid)
    rows.sort(key=lambda row: row.last_activity, reverse=True)
    tiles = Tiles(
        sent=sum(data.is_sent(front) for front in fronts.values()),
        awaiting=sum(row.status in AWAITING_REPLY for row in rows),
        follow_ups=sum(row.follow_up_due for row in rows),
        closed=sum(row.status == "closed" for row in rows),
    )
    return Screen(tiles, rows, fronts)


def _row(vault: Path, pid: str, front: dict[str, Any], today: date) -> Row:
    posting = data.front(vault, f"{layout.POSTINGS}/{pid}.md") or {}
    status = str(front.get("status") or "")
    last_sent = _day(_last_sent_at(front))
    follow_up, due = _follow_up(front, status, today)
    events = _events(front)
    return Row(
        pid=pid, note=f"{layout.APPLICATIONS}/{pid}.md",
        job=str(posting.get("title") or pid), company=str(posting.get("company_raw") or ""),
        profile=str(front.get("profile") or ""), status=status,
        cv_version=_cv_version(front.get("cv_file")),
        days_since_sent=(today - last_sent).days if last_sent else None,
        follow_up=follow_up, follow_up_due=due,
        outcome=str(front["outcome"]) if front.get("outcome") else None,
        last_activity=max((event.raw_ts for event in events), default=""),
    )


def _drafts(front: dict[str, Any]) -> list[dict[str, Any]]:
    return [entry for entry in front.get("drafts") or [] if isinstance(entry, dict)]


def _draft(front: dict[str, Any], kind: str) -> dict[str, Any] | None:
    return next((entry for entry in _drafts(front) if entry.get("kind") == kind), None)


def _last_sent_at(front: dict[str, Any]) -> str:
    """The last Draft sent's `sent_at`, as the Base's sent_at formula reads it."""
    found = ""
    for entry in _drafts(front):
        if entry.get("sent_at"):
            found = str(entry["sent_at"])
    return found


def _day(stamp: Any) -> date | None:
    try:
        return date.fromisoformat(str(stamp)[:10])
    except ValueError:
        return None


def _moment(stamp: Any) -> datetime | None:
    try:
        moment = datetime.fromisoformat(str(stamp).replace("Z", "+00:00"))
    except ValueError:
        return None
    return moment if moment.tzinfo else None


def _short(day: date) -> str:
    return f"{day:%a %d %b}"


def follow_up_due_on(sent: date) -> date:
    """The day the Follow-up falls due: 5 working days after the initial Draft went out
    (jobpipe-track-applications' rule)."""
    day, left = sent, FOLLOW_UP_AFTER_WORKING_DAYS
    while left:
        day += timedelta(days=1)
        if day.weekday() < 5:
            left -= 1
    return day


def _follow_up(front: dict[str, Any], status: str, today: date) -> tuple[str | None, bool]:
    """The Follow-up column, and whether the Follow-up is due (to write or to send)."""
    follow_up = _draft(front, "follow_up")
    if follow_up is not None and follow_up.get("sent_at"):
        sent = _day(follow_up["sent_at"])
        return (f"sent {_short(sent)}" if sent else "sent"), False
    if front.get("current_draft") == "follow_up" and status in FOLLOW_UP_WAITING:
        return FOLLOW_UP_WAITING[status], True
    initial = _day((_draft(front, "initial") or {}).get("sent_at"))
    if status == "sent" and follow_up is None and initial is not None:
        due = follow_up_due_on(initial)
        return ("due now", True) if due <= today else (f"due {_short(due)}", False)
    return None, False


def _cv_version(cv_file: Any) -> str | None:
    if not cv_file:
        return None
    name = str(cv_file).rsplit("/", 1)[-1]
    match = _CV_NAME.match(name)
    return f"{match[1]} v{match[2]}" if match else name


def _events(front: dict[str, Any]) -> list[Event]:
    found = []
    for entry in front.get("events") or []:
        if isinstance(entry, dict):
            found.append(Event(_moment(entry.get("ts")), str(entry.get("ts") or ""),
                               str(entry.get("type") or ""), str(entry.get("detail") or "")))
    return found


def panel(vault: Path, row: Row, front: dict[str, Any]) -> Panel:
    send_pack_folder = front.get("send_pack")
    return Panel(
        row=row, stages=_stages(vault, row, front), events=_events(front),
        actions=[(action, text) for action, text in ACTIONS.items()
                 if row.status in STEPS[action].allowed_from],
        message=f"{send_pack_folder}/{send_pack.MESSAGE}" if send_pack_folder else None,
        cv_file=str(front["cv_file"]) if front.get("cv_file") else None,
        cv_fallback=_text(front.get("cv_fallback")), warning=_text(front.get("warning")),
        rejection_reason=_text(front.get("rejection_reason")),
    )


def _text(value: Any) -> str | None:
    return str(value) if value not in (None, "") else None


def _decided(event: Event, status: str) -> bool:
    """A `decided` event of jobpipe-decide that set the status to `status`."""
    return event.kind == "decided" and re.search(
        rf"(?:^|, )status: \S+ -> {status}(?:,|$)", event.detail) is not None


def _stages(vault: Path, row: Row, front: dict[str, Any]) -> list[Stage]:
    """The Application's way from the Posting found to closed, each stage with when
    its event happened; the stage of the current status counts as reached."""
    events = _events(front)

    def first(test: Any) -> Event | None:
        return next((event for event in events if test(event)), None)

    posting = data.front(vault, f"{layout.POSTINGS}/{row.pid}.md") or {}
    created = first(lambda e: e.kind == "created")
    found_at = _moment(posting.get("first_seen")) or (created.at if created else None)
    drafted = first(lambda e: e.kind in ("qa_passed", "qa_failed", "qa_flagged"))
    checked = first(lambda e: e.kind in ("qa_passed", "qa_flagged"))
    approved = first(lambda e: _decided(e, "approved"))
    approved_at = approved.at if approved else _moment(
        (_draft(front, "initial") or {}).get("approved_at"))
    packed = first(lambda e: e.kind == "send_pack_built")
    sent = first(lambda e: e.kind == "sent") or first(lambda e: _decided(e, "sent"))
    follow_up = first(lambda e: e.kind == "follow_up_due")
    replied = first(lambda e: e.kind == "replied")
    discussing = first(lambda e: _decided(e, "in_discussion"))
    closed = (first(lambda e: _decided(e, "closed"))
              or first(lambda e: e.kind == "rejected" and "bad_fit" in e.detail)
              or first(lambda e: e.kind == "contact_purged"))

    sent_note = ""
    if sent is not None and sent.kind == "decided":
        sent_note = "marked sent, recorded at the next run"
    follow_up_note = row.follow_up or ""
    closed_note = f"outcome: {row.outcome.replace('_', ' ')}" if row.outcome else ""
    qa_name = "QA flagged" if checked and checked.kind == "qa_flagged" else (
        "QA passed" if checked else "QA")
    plan: list[tuple[str, datetime | None, bool, str, set[str]]] = [
        ("Posting found", found_at, created is not None or found_at is not None, "",
         set()),
        ("Draft", drafted.at if drafted else None, drafted is not None, "", {"drafting"}),
        (qa_name, checked.at if checked else None, checked is not None, "",
         {"to_approve"}),
        ("Approved", approved_at, approved_at is not None, "", {"approved"}),
        ("Send pack built", packed.at if packed else None, packed is not None, "", set()),
        ("Sent", sent.at if sent else None, sent is not None or bool(_last_sent_at(front)),
         sent_note, {"sent"}),
        ("Follow-up", follow_up.at if follow_up else None, follow_up is not None,
         follow_up_note, {"followed_up"}),
        ("Replied", replied.at if replied else None, replied is not None, "", {"replied"}),
        ("In discussion", discussing.at if discussing else None, discussing is not None, "",
         {"in_discussion"}),
        ("Closed", closed.at if closed else None, closed is not None, closed_note,
         {"closed"}),
    ]
    return [Stage(name, done or row.status in statuses, at, note)
            for name, at, done, note, statuses in plan]


# ---------- Routes ----------

def _today() -> date:
    return clock.now().date()


def _selected(shown: Screen, wanted: str | None) -> Row | None:
    rows = {row.pid: row for row in shown.rows}
    if wanted in rows:
        return rows[wanted]
    return shown.rows[0] if shown.rows else None


@router.get("/applications", response_class=HTMLResponse)
def view(request: Request) -> HTMLResponse:
    shell = page(request, "applications")
    shown = screen(shell.vault, shell.profile, _today())
    selected = _selected(shown, request.query_params.get("row"))
    return render(request, "applications.html", shell, screen=shown, outcomes=OUTCOMES,
                  panel=panel(shell.vault, selected, shown.fronts[selected.pid])
                  if selected else None, result=None)


@router.get("/applications/{pid}/panel", response_class=HTMLResponse)
def panel_view(request: Request, pid: str) -> HTMLResponse:
    shell = page(request, "applications")
    shown, row = _shown_row(shell, pid)
    return render(request, "applications_panel.html", shell, outcomes=OUTCOMES,
                  panel=panel(shell.vault, row, shown.fronts[pid]), result=None)


@dataclass(frozen=True)
class Result:
    ok: bool
    text: str
    hint: str = ""


@router.post("/applications/{pid}/decide", response_class=HTMLResponse)
async def decide(request: Request, pid: str) -> HTMLResponse:
    """Run `jobpipe-decide application <action> --posting-id <pid> [--outcome …]`,
    then answer the panel with its result, and the row and tiles swapped in."""
    shell = page(request, "applications")
    _shown_row(shell, pid)
    form = await request.form()
    action, outcome = str(form.get("action") or ""), str(form.get("outcome") or "")
    if action not in ACTIONS:
        raise HTTPException(400, f"Unknown step: {action!r}")
    args = ["application", action, "--posting-id", pid]
    if outcome:
        args += ["--outcome", outcome]
    answer = run_command(shell.vault, "jobpipe-decide", *args)
    if answer.ok:
        result = Result(True, _done_text(action, outcome, bool((answer.data or {})
                                                                .get("changed"))))
    else:
        result = Result(False, answer.detail, answer.hint)
    shown, row = _shown_row(shell, pid)
    return render(request, "applications_decided.html", shell, screen=shown,
                  outcomes=OUTCOMES, panel=panel(shell.vault, row, shown.fronts[pid]),
                  result=result)


def _done_text(action: str, outcome: str, changed: bool) -> str:
    if not changed:
        return "Nothing to change: the Application already says so."
    if action == "sent":
        return "Marked sent. The next run records when it went out."
    if action == "in-discussion":
        return "Moved to In discussion."
    return (f"Closed with the outcome {outcome.replace('_', ' ')}. The next run wipes the "
            "recruiter's contact details.")


def _shown_row(shell: Page, pid: str) -> tuple[Screen, Row]:
    """The screen and the Application's row; 404 when it is not one shown."""
    if not _POSTING_ID.fullmatch(pid):
        raise HTTPException(404, "No such Application.")
    shown = screen(shell.vault, shell.profile, _today())
    row = next((row for row in shown.rows if row.pid == pid), None)
    if row is None:
        raise HTTPException(404, "No such Application.")
    return shown, row
