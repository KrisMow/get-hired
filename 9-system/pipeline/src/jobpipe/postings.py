"""The note writer for Postings: 5-job-postings/<posting-id>.md, one per normalised URL.

A new Posting is written in the Jev-unavailable mode (route `triage`, status
`to_triage`), so every Posting that passes the code checks waits in Triage.
A later Sighting of the same URL adds its source to the existing note and
never creates a second one, even from another fetch running at the same time:
every read-and-write of a Posting holds the vault's `postings` lock (locks.py).

Every Posting carries its pay in the same shape, whatever the source wrote
(salary.py): `salary` (the line the Candidate reads, e.g. "≈ 1 760–1 910 € net/mois
(IFM+ICCP inclus)"), `salary_net_min` / `salary_net_max` (estimated euros net per
month, for sorting), `salary_stated` (as the ad words it) and `salary_basis` (how
the estimate was reached). They stay empty while the ad states no pay; a later
Sighting or the full text fills them when it states one.

Scoring (score_postings) fills `profiles` (each judging Profile's result: score,
route, Gate answers, `must_cov`/`hard_miss`, flags, archive reason), `profile` (the
best-scoring Profile, whose values the flat score fields copy) and `other_profiles`
(the other Profiles' scores in a short text). They stay empty until then.
"""

from __future__ import annotations

import re
from contextlib import AbstractContextManager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterable, Literal

from jobpipe import layout
from jobpipe.identity import IdentityRedactor
from jobpipe.locks import postings_lock
from jobpipe.notes import append_event, check_note, event, read_note, write_note
from jobpipe.salary import NO_SALARY, SALARY_FIELDS, find_salary, salary_fields
from jobpipe.sightings import FULL_TEXT_SOURCES, Sighting, posting_id
from jobpipe.state import State

POSTINGS_DIR = layout.POSTINGS
FULL_TEXT_HEADING = "## Full text"

# The Posting shows its Application through this embedded Base view (ADR 0001);
# it never lists the Application in its own properties.
APPLICATION_EMBED = f"![[{layout.BASES}/job-applications.base#Posting]]"

Outcome = Literal["created", "updated", "unchanged"]


@dataclass(frozen=True)
class Recorded:
    posting_id: str
    outcome: Outcome


class PostingStore:
    def __init__(self, vault: Path, state: State, now: str, redact: IdentityRedactor) -> None:
        self._vault = vault
        self._dir = vault / POSTINGS_DIR
        self._state = state
        self._now = now
        self._redact = redact
        self.touched: dict[str, Outcome] = {}

    def path(self, pid: str) -> Path:
        return self._dir / f"{pid}.md"

    def _locked(self) -> AbstractContextManager[None]:
        """The Postings lock: another fetch may be writing the same Posting."""
        return postings_lock(self._vault)

    def record(self, sighting: Sighting) -> Recorded:
        with self._locked():
            return self._record(sighting)

    def _record(self, sighting: Sighting) -> Recorded:
        pid = self._state.posting_for(sighting.url) or posting_id(sighting.url)
        path = self.path(pid)
        if path.is_file():
            outcome = self._add_source(path, sighting)
        elif self._state.posting_for(sighting.url):
            outcome = "unchanged"  # the Candidate deleted the note; keep it deleted
        else:
            write_note(path, self._new_front(pid, sighting), self._body(sighting))
            self._state.remember_url(sighting.url, pid, self._now)
            outcome = "created"
        if outcome != "unchanged":
            self.touched[pid] = "created" if self.touched.get(pid) == "created" else outcome
        return Recorded(pid, outcome)

    def found_again(self, url: str, profiles: Iterable[str]) -> None:
        """A job an earlier run already recorded was found again by `profiles`' queries:
        its Posting's `found_by` gains any of them it lacks. Nothing else changes."""
        with self._locked():
            self._found_again(url, profiles)

    def _found_again(self, url: str, profiles: Iterable[str]) -> None:
        pid = self._state.posting_for(url)
        path = self.path(pid) if pid else None
        if pid is None or path is None or not path.is_file():
            return
        front, body = read_note(path)
        if _add_found_by(front, profiles, self._now):
            write_note(path, front, body)
            self.touched[pid] = self.touched.get(pid) or "updated"

    def summary(self) -> dict[str, list[str]]:
        """Posting ids this call created or updated, for the tool's output."""
        return {
            outcome: sorted(pid for pid, done in self.touched.items() if done == outcome)
            for outcome in ("created", "updated")
        }

    def check(self) -> None:
        """Output check: every note written this call follows the schema, holds no
        personal detail, and sits in Triage unless the Candidate has moved it."""
        with self._locked():
            self._check()

    def _check(self) -> None:
        for pid, outcome in self.touched.items():
            path = self.path(pid)
            front = check_note(path, POSTING_FIELDS, "Posting", self._redact.found_in)
            if front["id"] != pid:
                raise RuntimeError(f"{path.name} breaks the Posting schema: id is not {pid}")
            if outcome == "created" and front["status"] != "to_triage":
                raise RuntimeError(f"{path.name} was created outside Triage")

    # Full text
    def awaiting_text(self) -> list[tuple[str, str]]:
        """(posting id, url) of every Posting still waiting for its full text, held-back
        ones included, so each run tries them again. Archived Postings are left alone."""
        waiting = []
        for path in sorted(self._dir.glob("*.md")):
            front, _ = read_note(path)
            if front.get("status") == "archived" or front.get("text_status") == "full":
                continue
            if front.get("id") and front.get("url"):
                waiting.append((str(front["id"]), str(front["url"])))
        return waiting

    def fill_text(self, pid: str, text: str, method: str) -> None:
        with self._locked():
            self._fill_text(pid, text, method)

    def _fill_text(self, pid: str, text: str, method: str) -> None:
        changes: dict[str, Any] = {"text": text, "text_status": "full"}
        front, _ = read_note(self.path(pid))
        if not _has_salary(front):
            changes.update(salary_fields(find_salary(text, str(front.get("contract") or ""))))
        self._update(pid, changes, "text_fetched", method,
                     lambda body: _with_full_text(body, text))

    def hold_back(self, pid: str, detail: str) -> None:
        """Keep a Posting whose text is too short out of scoring until a later fetch."""
        with self._locked():
            self._update(pid, {"text_status": "held_back"}, "held_back", detail)

    def _update(
        self, pid: str, changes: dict[str, Any], kind: str, detail: str,
        rewrite: Callable[[str], str] = lambda body: body,
    ) -> None:
        """Read the Posting, set `changes`, log one event, rewrite its body, write it."""
        path = self.path(pid)
        front, body = read_note(path)
        front.update({**NO_SALARY, **_salary_of(front), **changes})
        append_event(front, self._now, kind, detail)
        write_note(path, front, rewrite(body))
        self.touched[pid] = "updated"

    def _add_source(self, path: Path, sighting: Sighting) -> Outcome:
        front, body = read_note(path)
        sources = list(front.get("sources") or [])
        if sighting.source in sources:
            if not _add_found_by(front, sighting.profiles, self._now):
                return "unchanged"
            write_note(path, front, body)
            return "updated"
        _add_found_by(front, sighting.profiles, self._now)
        front["sources"] = [*sources, sighting.source]
        front.update({**NO_SALARY, **_salary_of(front)})
        if sighting.salary and not _has_salary(front):
            front.update(sighting.salary.fields())
        append_event(front, self._now, "sighted", sighting.source)
        write_note(path, front, body)
        return "updated"

    def _new_front(self, pid: str, sighting: Sighting) -> dict[str, Any]:
        return {
            "id": pid,
            "url": sighting.url,
            "sources": [sighting.source],
            "found_by": list(sighting.profiles),
            "first_seen": self._now,
            "title": sighting.title,
            "company_raw": sighting.company,
            "company_siren": None,
            "naf_code": None,
            "company_size": None,
            "poster_type": "unknown",
            "location_raw": sighting.location,
            "remote": sighting.remote,
            "contract": sighting.contract,
            **salary_fields(sighting.salary),
            "language": sighting.language,
            "text": sighting.text,
            "text_status": "full" if sighting.source in FULL_TEXT_SOURCES and sighting.text
                           else "summary",
            "stack": [],
            "gates": {},
            "score_answers": {},
            "score": None,
            "confidence": None,
            "priority": None,
            "route": "triage",
            "status": "to_triage",
            "profile": None,
            "other_profiles": None,
            "profiles": {},
            "archive_reason": None,
            "label": None,
            "label_source": None,
            "label_profile": None,
            "events": [event(self._now, "sighted", sighting.source)],
        }

    @staticmethod
    def _body(sighting: Sighting) -> str:
        where = " · ".join(part for part in (sighting.company, sighting.location) if part)
        summary = sighting.text or "_Only the title is known so far; the full text is fetched later._"
        return (
            f"# {sighting.title}\n\n{where}\n\n## Summary\n\n{summary}\n\n"
            f"## Application\n\n{APPLICATION_EMBED}\n"
        )


def _with_full_text(body: str, text: str) -> str:
    """The body with its full text section replaced, or added after the Summary; every
    other section (the Application embed included) is kept as it was."""
    sections = re.split(r"(?m)^(?=## )", body)
    kept = [section for section in sections
            if not section.startswith(FULL_TEXT_HEADING + "\n")]
    full_text = f"{FULL_TEXT_HEADING}\n\n{text}\n\n"
    at = next((index + 1 for index, section in enumerate(kept)
               if section.startswith("## Summary\n")), len(kept))
    kept.insert(at, full_text)
    return "".join(section if section.endswith("\n\n") else section.rstrip("\n") + "\n\n"
                   for section in kept).rstrip("\n") + "\n"


def _add_found_by(front: dict[str, Any], profiles: Iterable[str], now: str) -> bool:
    """Add the Profiles the Posting's `found_by` lacks, with a `found_by` event; False
    when it has them all already."""
    found_by = list(front.get("found_by") or [])
    new = sorted(set(profiles) - set(found_by))
    if not new:
        return False
    front["found_by"] = sorted({*found_by, *new})
    append_event(front, now, "found_by", ", ".join(new))
    return True


def _salary_of(front: dict[str, Any]) -> dict[str, Any]:
    return {key: front[key] for key in SALARY_FIELDS if key in front}


def _has_salary(front: dict[str, Any]) -> bool:
    """Whether the Posting already has a pay figure (a pay with no amount, such as
    "à négocier", gives way to one with figures)."""
    return front.get("salary_net_min") is not None or front.get("salary_net_max") is not None


POSTING_FIELDS = (
    "id", "url", "sources", "found_by", "first_seen", "title", "company_raw", "company_siren",
    "naf_code", "poster_type", "location_raw", "remote", "contract", *SALARY_FIELDS, "language",
    "text", "text_status", "stack", "gates", "score_answers", "score", "confidence", "priority",
    "route", "status", "profile", "other_profiles", "profiles",
    "archive_reason", "label", "label_source", "label_profile", "events",
)
