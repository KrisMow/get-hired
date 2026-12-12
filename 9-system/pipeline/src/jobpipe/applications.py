"""The Application creator: 6-job-applications/<posting-id>.md, one per shortlisted Posting.

Per ADR 0001 the Application links to its Posting (a wikilink for people,
posting_id for code) and the Posting never lists it: the Posting note shows
it through the embedded Base view instead. The local database remembers every
Posting that has had an Application, so a second one is never created, even
after the Candidate deletes the note.

ADR 0004: the Application is made under the Posting's `profile` (the one the
Candidate labelled it under, or its best-scoring Profile when shortlisted by score)
and keeps it: its Drafts cite that Profile's CV facts and its Send pack links that
Profile's CV. One Application per Posting, whatever the Profile. A shortlisted
Posting with no `profile` gets none until it has one (E406).
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from jobpipe import layout
from jobpipe.errors import ToolError
from jobpipe.identity import IdentityRedactor
from jobpipe.locks import applications_lock
from jobpipe.notes import check_note, event, write_note
from jobpipe.postings import POSTINGS_DIR
from jobpipe.state import State

APPLICATIONS_DIR = layout.APPLICATIONS

APPLICATION_FIELDS = (
    "posting", "posting_id", "profile", "channel", "contact", "status", "outcome",
    "current_draft", "drafts", "rejections", "send_pack", "events",
)


CONTACT_PURGED = "[contact]"
_CONTACT_KEYS = ("name", "email")
_MIN_PURGE_LENGTH = 3


def posting_link(pid: str) -> str:
    return f"[[{POSTINGS_DIR}/{pid}]]"


def profile_of(vault: Path, application: dict[str, Any], pid: str) -> str:
    """The Profile an Application is under: its CV facts and CV are the ones used.
    E406 when the Application names no Profile folder of the vault."""
    profile = application.get("profile")
    if layout.is_profile(vault, profile):
        return str(profile)
    raise ToolError(
        "E406", f"Application {pid} has no valid profile ({profile!r}).", param="profile",
        posting_id=pid,
        hint="Ask the Candidate to set the Application's `profile` to the Profile it is made "
             f"under (a folder of {layout.PROFILES}/); do not set it yourself.")


def purge_contact(front: dict[str, Any], body: str) -> tuple[dict[str, Any], str]:
    """The Application without its recruiter contact data (GDPR, on close): the
    contact is removed, and its name and address are replaced by [contact]
    wherever they appear (a Draft's greeting, its subject)."""
    contact = front.get("contact")
    values: list[str] = []
    if isinstance(contact, dict):
        for key in _CONTACT_KEYS:
            value = str(contact.get(key) or "").strip()
            values += [value, *value.split()] if key == "name" else [value]
    forms = sorted({v for v in values if len(v) >= _MIN_PURGE_LENGTH}, key=len, reverse=True)
    pattern = (re.compile("|".join(rf"(?<!\w){re.escape(v)}(?!\w)" for v in forms),
                          re.IGNORECASE) if forms else None)

    def scrub(value: Any) -> Any:
        if isinstance(value, str):
            return pattern.sub(CONTACT_PURGED, value) if pattern else value
        if isinstance(value, list):
            return [scrub(item) for item in value]
        if isinstance(value, dict):
            return {key: scrub(item) for key, item in value.items()}
        return value

    purged = {key: None if key == "contact" else scrub(value) for key, value in front.items()}
    return purged, scrub(body)


class ApplicationStore:
    def __init__(self, vault: Path, state: State, now: str, redact: IdentityRedactor) -> None:
        self._vault = vault
        self._dir = vault / APPLICATIONS_DIR
        self._state = state
        self._now = now
        self._redact = redact
        self.created: list[str] = []
        self.without_profile: list[str] = []

    def problems(self) -> list[dict[str, Any]]:
        """E406 for each shortlisted Posting left without an Application for want of a
        Profile."""
        return [{
            "code": "E406", "posting_id": pid, "next_step": "escalate",
            "detail": f"Posting {pid} is shortlisted but has no profile, so it has no "
                      "Application yet: the Candidate sets `profile` to the one to apply "
                      "under.",
        } for pid in self.without_profile]

    def path(self, pid: str) -> Path:
        return self._dir / f"{pid}.md"

    def ensure_for(self, posting: dict[str, Any], via: str) -> bool:
        """Create the Posting's Application, under the Posting's `profile`, unless it
        has (or had) one, whatever its Profile; True if created. A Posting with no
        `profile` gets none yet (listed in `without_profile`, E406)."""
        pid = str(posting["id"])
        with applications_lock(self._vault):  # checked and created as one step
            if self.path(pid).is_file() or self._state.has_application(pid):
                return False
            if not posting.get("profile"):
                self.without_profile.append(pid)
                return False
            title = str(posting.get("title") or pid)
            front = self._front(pid, via, posting.get("profile"))
            write_note(self.path(pid), front, self._body(pid, title))
        self._state.remember_application(pid, self._now)
        self.created.append(pid)
        return True

    def check(self) -> None:
        """Output check: every Application written this call follows the schema,
        links back to its Posting and holds no personal detail."""
        for pid in self.created:
            path = self.path(pid)
            front = check_note(path, APPLICATION_FIELDS, "Application", self._redact.found_in)
            if front["posting_id"] != pid or front["posting"] != posting_link(pid):
                raise RuntimeError(f"{path.name} does not link back to Posting {pid}")

    def _front(self, pid: str, via: str, profile: Any) -> dict[str, Any]:
        return {
            "posting": posting_link(pid),
            "posting_id": pid,
            # The Profile it is made under (ADR 0004): its CV facts and CV are used.
            "profile": profile,
            "channel": None,
            "contact": None,
            "status": "drafting",
            "outcome": None,
            "current_draft": "initial",
            "drafts": [],
            "rejections": [],
            "rejection_reason": None,  # the Candidate sets bad_draft or bad_fit
            "warning": None,  # the same-Employer warning, set at Approval
            "send_pack": None,
            # The CV version the Send pack links. Not in APPLICATION_FIELDS:
            # Applications from before CV versions don't have it.
            "cv_file": None,
            # Set when the Posting's language has no CV or CV facts in the Profile
            # and the other language's are used (jobpipe.cv_files).
            "cv_fallback": None,
            "events": [event(self._now, "created", via)],
        }

    @staticmethod
    def _body(pid: str, title: str) -> str:
        return f"# Application: {title}\n\nPosting: {posting_link(pid)}\n"
