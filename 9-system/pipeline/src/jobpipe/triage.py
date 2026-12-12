"""The Triage sweep: act on the Label the Candidate set on each Posting in Triage.

- `apply`: the Posting is shortlisted (and the Application creator makes its Application).
- `no`: the Posting is archived with reason `bad_fit`.
- `maybe`: the Posting stays in Triage; 7 days after the sweep first saw the
  Label it is archived as `stale`.

Each Posting is read and written under the `postings` lock (jobpipe.locks), so a
Label set from the UI while the sweep runs is never written over.

Every Label the sweep applies is recorded with label_source `triage` and a
`labelled` event, whose date is what the 7 days count from.

Profiles (ADR 0004): a Posting is triaged once, under its `profile`. The Label
counts for that Profile and is recorded as `label_profile` (null for a Posting no
Profile has scored, unless the Candidate gave it a `profile`). The Candidate can
switch `profile` in the Base: the sweep then shows that Profile's score in the flat
score fields and its own questions' answers in `flags` (empty when it did not judge
the Posting) and the others' in
`other_profiles`, with a `profile_switched` event. A `profile` that names no Profile
folder leaves the Posting untouched, listed under `invalid_profiles`. Each Profile
gets a triage note embedding the Base's `Profile triage` view (written once, never
rewritten).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from jobpipe import clock, layout
from jobpipe.locks import postings_lock
from jobpipe.notes import NoteFormatError, append_event, event, read_note, write_note
from jobpipe.postings import APPLICATION_EMBED, POSTINGS_DIR
from jobpipe.profile_questions import flag_text
from jobpipe.scoring import other_scores

LABELS = ("apply", "maybe", "no")
# The score fields shown flat on a Posting: its current `profile`'s, from `profiles`,
# with the value each takes when that Profile did not judge the Posting.
FLAT_FIELDS: dict[str, Any] = {
    "score": None, "priority": None, "confidence": None, "gates": {}, "score_answers": {},
    "must_cov": None, "hard_miss": None, "nice_cov": None,
}
STALE_AFTER = timedelta(days=7)


@dataclass
class SweepResult:
    labels: dict[str, list[str]] = field(default_factory=lambda: {label: [] for label in LABELS})
    shortlisted: list[str] = field(default_factory=list)
    archived: dict[str, list[str]] = field(
        default_factory=lambda: {"bad_fit": [], "stale": []}
    )
    invalid_labels: dict[str, Any] = field(default_factory=dict)
    invalid_profiles: dict[str, Any] = field(default_factory=dict)
    profiles_switched: dict[str, str] = field(default_factory=dict)
    # E405 / E406 per Posting, each with its own next_step (never a batch failure).
    problems: list[dict[str, Any]] = field(default_factory=list)
    unreadable: list[str] = field(default_factory=list)
    written: list[str] = field(default_factory=list)
    # The properties of every readable Posting as the sweep left them, so callers
    # need not read the notes again.
    postings: list[dict[str, Any]] = field(default_factory=list)

    def summary(self) -> dict[str, Any]:
        return {
            "labels": self.labels,
            "shortlisted": self.shortlisted,
            "archived": self.archived,
            "invalid_labels": self.invalid_labels,
            "invalid_profiles": self.invalid_profiles,
            "profiles_switched": self.profiles_switched,
            "problems": self.problems,
            "unreadable": self.unreadable,
        }


def posting_paths(vault: Path) -> list[Path]:
    return sorted((vault / POSTINGS_DIR).glob("*.md"))


def sweep(vault: Path, moment: datetime) -> SweepResult:
    """Act on every Posting's Label, each read and written under the `postings` lock."""
    result = SweepResult()
    for path in posting_paths(vault):
        with postings_lock(vault):
            _sweep_one(vault, path, moment, result)
    return result


def _sweep_one(vault: Path, path: Path, moment: datetime, result: SweepResult) -> None:
    try:
        front, body = read_note(path)
    except NoteFormatError:
        result.unreadable.append(path.name)
        return
    result.postings.append(front)
    pid = str(front.get("id") or path.stem)
    locked = _refuse_switch(vault, front, clock.iso(moment), result, pid)
    if front.get("status") != "to_triage":
        if locked:
            write_note(path, front, body)
            result.written.append(pid)
        return
    profile = front.get("profile")
    if profile is not None and not layout.is_profile(vault, profile):
        result.invalid_profiles[pid] = profile
        return
    changed = show_profile(front, clock.iso(moment), result, pid) or locked
    label = front.get("label")
    if label == "apply" and profile is None:
        if not _choose_only_profile(vault, front, clock.iso(moment), result, pid):
            return  # the Candidate gives it a `profile` first (E406)
        changed = True
    if label not in (None, "") and label not in LABELS:
        result.invalid_labels[pid] = label
    elif label not in (None, ""):
        changed = _apply(front, str(label), moment, result, pid) or changed
    if label == "apply" and APPLICATION_EMBED not in body:
        body = body.rstrip("\n") + f"\n\n## Application\n\n{APPLICATION_EMBED}\n"
    if changed:
        write_note(path, front, body)
        result.written.append(pid)


PROFILE_TRIAGE_VIEW = f"{layout.BASES}/job-postings.base#Profile triage"


def triage_note_text(slug: str) -> str:
    return (f"# Triage: {slug}\n\nThe Postings under the Profile {slug}, and those it found "
            f"that no Profile has scored yet.\n\n![[{PROFILE_TRIAGE_VIEW}]]\n")


def write_triage_notes(vault: Path) -> list[str]:
    """Each Profile folder's triage note, written when it is missing; the notes written."""
    created = []
    for slug in layout.profile_slugs(vault):
        note = vault / layout.triage_note(slug)
        if not note.exists():
            note.write_text(triage_note_text(slug), encoding="utf-8", newline="\n")
            created.append(layout.triage_note(slug))
    return created


def application_profile(vault: Path, pid: str) -> tuple[bool, Any]:
    """Whether the Posting's Application note is there, and the Profile it is under."""
    path = vault / layout.APPLICATIONS / f"{pid}.md"
    if not path.is_file():
        return False, None
    try:
        front, _ = read_note(path)
    except NoteFormatError:
        return True, None
    return True, front.get("profile")


def _refuse_switch(
    vault: Path, front: dict[str, Any], now: str, result: SweepResult, pid: str
) -> bool:
    """Put back the Application's Profile on a Posting whose `profile` the Candidate
    switched after its Application was made (E405); True when the Posting changed."""
    exists, profile = application_profile(vault, pid)
    if not exists or profile is None or front.get("profile") == profile:
        return False
    wanted = front.get("profile")
    front["profile"] = profile
    append_event(front, now, "profile_switch_refused", f"{wanted} -> {profile}")
    result.problems.append({
        "code": "E405", "posting_id": pid, "next_step": "escalate",
        "detail": f"Posting {pid} has an Application under the Profile {profile}, so its "
                  f"profile cannot be switched to {wanted}; it was put back to {profile}.",
    })
    return True


def _choose_only_profile(
    vault: Path, front: dict[str, Any], now: str, result: SweepResult, pid: str
) -> bool:
    """An unscored Posting labelled `apply`: its Application needs a Profile. The only
    Profile that found it is taken; with several (or none) the Posting is left as it
    is, under E406, until the Candidate gives it a `profile`. True when one was taken."""
    found = sorted({slug for slug in front.get("found_by") or [] if layout.is_profile(vault, slug)})
    if len(found) == 1:
        front["profile"] = found[0]
        append_event(front, now, "profile_switched", f"none -> {found[0]}")
        result.profiles_switched[pid] = found[0]
        return True
    named = ", ".join(found) or "no Profile"
    result.problems.append({
        "code": "E406", "posting_id": pid, "next_step": "escalate",
        "detail": f"Posting {pid} is labelled apply but has no profile, and it was found by "
                  f"{named}: the Candidate sets `profile` to the one to apply under; the "
                  "Label waits until then.",
    })
    return False


def _flat(entry: Any) -> dict[str, Any]:
    """The flat score fields a Profile's entry in `profiles` gives the Posting (all
    empty for a Profile that did not judge it), with its `flags` as text."""
    entry = entry if isinstance(entry, dict) else {}
    return {**{key: entry.get(key, empty) for key, empty in FLAT_FIELDS.items()},
            "flags": flag_text(entry.get("flags"))}


def show_profile(front: dict[str, Any], now: str, result: SweepResult, pid: str) -> bool:
    """Make the flat score fields and `other_profiles` those of the Posting's current
    `profile`, after the Candidate switched it; True when the note changed. A scored
    Posting only: an unscored one has no score to show under any Profile."""
    judged = front.get("profiles") or {}
    profile = front.get("profile")
    if not isinstance(judged, dict) or not judged or profile is None:
        return False
    wanted = _flat(judged.get(profile))
    shown = {key: front.get(key) for key in (*FLAT_FIELDS, "flags")}
    others = other_scores({slug: (entry or {}).get("score") for slug, entry in judged.items()},
                          profile)
    if shown == wanted and front.get("other_profiles") == others:
        return False
    before = next((slug for slug, entry in sorted(judged.items()) if _flat(entry) == shown),
                  None)
    front.update(wanted, other_profiles=others)
    append_event(front, now, "profile_switched", f"{before or 'none'} -> {profile}")
    result.profiles_switched[pid] = profile
    return True


def _apply(
    front: dict[str, Any], label: str, moment: datetime, result: SweepResult, pid: str
) -> bool:
    """Apply one Label to a Posting in Triage; True when the note changed."""
    now = clock.iso(moment)
    events = list(front.get("events") or [])
    changed = False
    labelled_at = _last_labelled(events, label)
    if labelled_at is None:
        events.append(event(now, "labelled", label))
        labelled_at = moment
        changed = True
    if front.get("label_source") != "triage":
        front["label_source"] = "triage"
        changed = True
    if "label_profile" not in front or front["label_profile"] != front.get("profile"):
        front["label_profile"] = front.get("profile")
        changed = True
    result.labels[label].append(pid)

    if label == "apply":
        front["status"] = "shortlisted"
        events.append(event(now, "shortlisted", "triage"))
        result.shortlisted.append(pid)
        changed = True
    elif label == "no" or moment - labelled_at >= STALE_AFTER:
        reason = "bad_fit" if label == "no" else "stale"
        front["status"] = "archived"
        front["archive_reason"] = reason
        events.append(event(now, "archived", reason))
        result.archived[reason].append(pid)
        changed = True
    front["events"] = events
    return changed


def _last_labelled(events: list[Any], label: str) -> datetime | None:
    """When the current Label was first seen: the latest `labelled` event, if it
    names this Label (a changed Label starts its own count)."""
    labelled = [
        event for event in events
        if isinstance(event, dict) and event.get("type") == "labelled"
    ]
    if not labelled or labelled[-1].get("detail") != label:
        return None
    return _parse(labelled[-1].get("ts"))


def _parse(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        moment = value
    elif isinstance(value, str):
        try:
            moment = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
    else:
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)
