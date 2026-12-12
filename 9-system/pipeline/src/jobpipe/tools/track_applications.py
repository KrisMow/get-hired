"""Track sent Applications: replies, closes and the one Follow-up.

Replies. While an Application waits for an answer (a Draft of it was sent and
no reply came yet), the inbox under `replies.inbox_label` of
3-settings/sources.md is read. An email is its reply when it comes from the
Application's contact address, or when its subject is a sent Draft's
subject behind a reply prefix (Re:, RE:, Réf :…). The Application moves to
`replied`. Each email is looked at once (the local database remembers it).
A reply-looking email that matches no Application, or more than one, is
listed under replies.unmatched and reported as E702 after all the work is
done, for the Candidate to set the status by hand.

Closes. The Candidate moves an Application to `in_discussion`, then to
`closed` with an `outcome` (offer, rejected, no_reply, withdrawn). Every
closed Application has its recruiter contact data purged (GDPR). A close
without a valid outcome is listed under needs_candidate.

Follow-ups. A `sent` Application whose initial Draft went out 5 working days
ago (weekends do not count) without a reply gets its Follow-up: current_draft
becomes `follow_up` and the status `drafting`, so the Follow-up is written
like any Draft (draft_brief, write_draft and its QA loop) and returns to
`to_approve`. The local database remembers it, so an Application never gets
a second Follow-up. No Follow-up is scheduled when the inbox could not be
read: a reply may be waiting there.

Each change is written under the `applications` lock onto the note as it is then,
so a decision made from the UI while the inbox is read is kept.

Gmail errors: E102 (login refused), E003 (label missing), E701 (unreachable),
after the closes are handled.
"""

from __future__ import annotations

import argparse
import copy
import re
import sys
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from email.utils import parseaddr
from pathlib import Path
from typing import Any

from jobpipe import clock, send_pack
from jobpipe.adapters.gmail import Gmail
from jobpipe.alerts import Email
from jobpipe.applications import APPLICATION_FIELDS, APPLICATIONS_DIR, purge_contact
from jobpipe.drafting import current_kind, draft_entry
from jobpipe.errors import ToolError
from jobpipe.identity import IdentityRedactor
from jobpipe.locks import applications_lock
from jobpipe.notes import (
    NoteFormatError, append_event, check_note, read_note, rebase, write_note,
)
from jobpipe.secrets import get_secret
from jobpipe.send_pack import PackError
from jobpipe.settings import load_replies
from jobpipe.state import State
from jobpipe.tool import Success, Tool, argument_parser
from jobpipe.vault import vault_root

FOLLOW_UP_AFTER_WORKING_DAYS = 5
OUTCOMES = ("offer", "rejected", "no_reply", "withdrawn")
# Statuses in which the Candidate (or an earlier step) has taken the Application
# out of waiting: a reply no longer changes them.
SETTLED = ("replied", "in_discussion", "closed")
_REPLY_PREFIX = re.compile(r"^\s*(?:re|ré|réf|ref|aw|sv)\s*(?:\[\d+\])?\s*:\s*", re.IGNORECASE)


@dataclass
class Tracked:
    matched: dict[str, str] = field(default_factory=dict)
    unmatched: list[dict[str, str]] = field(default_factory=list)
    purged: list[str] = field(default_factory=list)
    follow_ups: list[str] = field(default_factory=list)
    needs_candidate: dict[str, str] = field(default_factory=dict)
    unreadable: list[str] = field(default_factory=list)
    inbox_read: bool = False
    notes: list[Path] = field(default_factory=list)

    def summary(self) -> dict[str, Any]:
        return {
            "inbox_read": self.inbox_read,
            "replies": {"matched": self.matched, "unmatched": self.unmatched},
            "closed": {"contact_purged": self.purged},
            "follow_ups": {"due": self.follow_ups},
            "needs_candidate": self.needs_candidate,
            "unreadable": self.unreadable,
        }


@dataclass
class _Application:
    vault: Path
    path: Path
    front: dict[str, Any]
    body: str
    read: tuple[dict[str, Any], str] = field(init=False)

    def __post_init__(self) -> None:
        self.read = (copy.deepcopy(self.front), self.body)

    @property
    def pid(self) -> str:
        return self.path.stem

    def save(self, tracked: Tracked) -> None:
        """Write the changes made since it was read onto the note as it is now (the
        inbox was read in between), under the `applications` lock."""
        with applications_lock(self.vault):
            self.front, self.body = rebase(self.path, self.read, (self.front, self.body))
            write_note(self.path, self.front, self.body)
        self.read = (copy.deepcopy(self.front), self.body)
        if self.path not in tracked.notes:
            tracked.notes.append(self.path)


def track(args: argparse.Namespace) -> Success:
    vault = vault_root()
    moment = clock.now()
    now = clock.iso(moment)
    redact = IdentityRedactor.for_vault(vault)
    tracked = Tracked()
    applications = _applications(vault, tracked)
    for app in applications:
        if app.front.get("status") == "closed":
            _close(app, now, tracked)
    waiting = [app for app in applications if _awaits_reply(app.front)]
    problem: ToolError | None = None
    with State(vault) as state:
        if waiting:
            try:
                emails = _inbox(vault, moment.date(), redact)
            except ToolError as error:
                problem = error
            else:
                tracked.inbox_read = True
                _match_replies(emails, waiting, vault, redact, state, now, tracked)
                for app in waiting:
                    _schedule_follow_up(app, moment.date(), state, now, tracked)
    _check(tracked, redact)
    data = tracked.summary()
    if problem is not None:
        problem.data = data
        raise problem
    if tracked.unmatched:
        raise ToolError(
            "E702", f"{len(tracked.unmatched)} reply email(s) match no Application, or more "
            "than one.", data=data,
            hint="Do not retry. Tell the Candidate: they set the Application's status "
                 "to replied by hand.")
    return Success(data=data, checks=["application_follows_schema",
                                      "notes_hold_no_personal_details"])


def _applications(vault: Path, tracked: Tracked) -> list[_Application]:
    found = []
    for path in sorted((vault / APPLICATIONS_DIR).glob("*.md")):
        try:
            front, body = read_note(path)
        except NoteFormatError:
            tracked.unreadable.append(path.name)
            continue
        found.append(_Application(vault, path, front, body))
    return found


def _sent_drafts(front: dict[str, Any]) -> list[dict[str, Any]]:
    return [entry for entry in front.get("drafts") or []
            if isinstance(entry, dict) and entry.get("sent_at")]


def _awaits_reply(front: dict[str, Any]) -> bool:
    return bool(_sent_drafts(front)) and front.get("status") not in SETTLED


# Closes

def _close(app: _Application, now: str, tracked: Tracked) -> None:
    rejected_as_bad_fit = any(isinstance(r, dict) and r.get("reason") == "bad_fit"
                              for r in app.front.get("rejections") or [])
    if app.front.get("outcome") not in OUTCOMES and not rejected_as_bad_fit:
        tracked.needs_candidate[app.pid] = ("closed without an outcome: set outcome to "
                                            + ", ".join(OUTCOMES))
    if app.front.get("contact") is None:
        return
    app.front, app.body = purge_contact(app.front, app.body)
    append_event(app.front, now, "contact_purged", "Application closed")
    app.save(tracked)
    tracked.purged.append(app.pid)


# Replies

def _inbox(vault: Path, today: date, redact: IdentityRedactor) -> list[Email]:
    replies = load_replies(vault)
    gmail = Gmail(get_secret("GMAIL_ADDRESS"), get_secret("GMAIL_APP_PASSWORD"))
    response = gmail.inbox(replies.inbox_label, replies.inbox_since(today))
    if response.status == 200:
        return [Email.from_recording(redact.scrub(raw)) for raw in response.body or []]
    body = response.body
    message = body.get("error", f"HTTP {response.status}") if isinstance(body, dict) else ""
    if response.status == 404:
        raise ToolError("E003", f"Gmail has no label '{replies.inbox_label}' "
                        "(replies.inbox_label in 3-settings/sources.md).",
                        param="replies.inbox_label",
                        hint="Do not retry. The Candidate must create the label in Gmail "
                             "or fix replies.inbox_label in 3-settings/sources.md.")
    if response.status in (401, 403):
        raise ToolError("E102", f"Gmail refused access: {message}",
                        hint="Do not retry. The Candidate must renew the Gmail app password "
                             "in .env.")
    raise ToolError("E701", f"The inbox could not be read: {message}",
                    hint="Do not retry; the next run reads it. No Follow-up was scheduled.")


def _subject_key(subject: str) -> str:
    return " ".join(subject.split()).casefold()


def _strip_reply(subject: str) -> tuple[str, bool]:
    """The subject without its reply prefixes, and whether it had one."""
    stripped, replied = subject, False
    while match := _REPLY_PREFIX.match(stripped):
        stripped, replied = stripped[match.end():], True
    return stripped, replied


def _sent_subjects(app: _Application, values: dict[str, str],
                   redact: IdentityRedactor) -> set[str]:
    """The subjects the Application's sent Drafts went out with, as the inbox shows
    them (personal details redacted the same way)."""
    subjects = set()
    for entry in _sent_drafts(app.front):
        kind = str(entry.get("kind"))
        try:
            subject = send_pack.read_draft(app.body, kind).subject
        except PackError:
            subject = entry.get("subject")
        if not subject:
            continue
        try:
            subject = send_pack.fill(subject, values)
        except PackError:
            pass
        subjects.add(_subject_key(redact(_strip_reply(subject)[0])))
    return subjects


def _contact_address(front: dict[str, Any]) -> str | None:
    contact = front.get("contact")
    if isinstance(contact, dict) and contact.get("email"):
        return str(contact["email"]).strip().casefold()
    return None


def _first_sent_day(front: dict[str, Any]) -> date | None:
    days = [_day(str(entry["sent_at"])) for entry in _sent_drafts(front)]
    known = [day for day in days if day is not None]
    return min(known) if known else None


def _day(stamp: str) -> date | None:
    try:
        return datetime.fromisoformat(stamp.replace("Z", "+00:00")).date()
    except ValueError:
        return None


def _match_replies(
    emails: list[Email], waiting: list[_Application], vault: Path,
    redact: IdentityRedactor, state: State, now: str, tracked: Tracked,
) -> None:
    values = send_pack.identity_values(vault)
    subjects = {app.pid: _sent_subjects(app, values, redact) for app in waiting}
    sent_days = [day for day in map(_first_sent_day, (app.front for app in waiting)) if day]
    earliest = min(sent_days) if sent_days else None
    for email in emails:
        received = _day(email.date)
        if state.is_processed(email.message_id) or (received and earliest
                                                    and received < earliest):
            continue  # already looked at, or older than anything sent
        sender = parseaddr(email.sender)[1].casefold()
        subject, looks_like_reply = _strip_reply(email.subject)
        key = _subject_key(subject)
        matches = []
        for app in waiting:
            sent_day = _first_sent_day(app.front)
            if received and sent_day and received < sent_day:
                continue  # older than the Application's first send
            if (sender and sender == _contact_address(app.front)) or (
                    looks_like_reply and key in subjects[app.pid]):
                matches.append(app)
        if len(matches) == 1 and matches[0].pid not in tracked.matched:
            app = matches[0]
            app.front["status"] = "replied"
            append_event(app.front, now, "replied", f"reply received {email.date or now}")
            app.save(tracked)
            tracked.matched[app.pid] = email.message_id
            state.mark_processed(email.message_id, "reply", now)
        elif looks_like_reply and len(matches) != 1:
            tracked.unmatched.append({
                "message_id": email.message_id, "subject": email.subject, "date": email.date,
                "reason": "several Applications" if matches else "no Application"})
            state.mark_processed(email.message_id, "reply", now)


# Follow-ups

def working_days_between(start: date, end: date) -> int:
    """Working days after `start` up to and including `end` (Saturdays and Sundays
    do not count)."""
    days, day = 0, start
    while day < end:
        day += timedelta(days=1)
        if day.weekday() < 5:
            days += 1
    return days


def _schedule_follow_up(
    app: _Application, today: date, state: State, now: str, tracked: Tracked,
) -> None:
    front = app.front
    if front.get("status") != "sent" or current_kind(front) != "initial":
        return
    if draft_entry(front, "follow_up") is not None or state.has_follow_up(app.pid):
        return  # one Follow-up per Application, ever
    initial = draft_entry(front, "initial") or {}
    sent_day = _day(str(initial.get("sent_at") or ""))
    if sent_day is None:
        return
    if working_days_between(sent_day, today) < FOLLOW_UP_AFTER_WORKING_DAYS:
        return
    front["current_draft"] = "follow_up"
    front["status"] = "drafting"
    append_event(front, now, "follow_up_due",
                 f"no reply {FOLLOW_UP_AFTER_WORKING_DAYS} working days after {sent_day}")
    app.save(tracked)
    state.remember_follow_up(app.pid, now)
    tracked.follow_ups.append(app.pid)


def _check(tracked: Tracked, redact: IdentityRedactor) -> None:
    """Output check: every Application written follows the schema and holds no
    personal detail."""
    for note in tracked.notes:
        check_note(note, APPLICATION_FIELDS, "Application", redact.found_in)


def _parser() -> argparse.ArgumentParser:
    return argument_parser("track_applications", __doc__)


TOOL = Tool(name="track_applications", stage="track", parser=_parser(), handler=track)


def main() -> None:
    sys.exit(TOOL.main())


if __name__ == "__main__":
    main()
