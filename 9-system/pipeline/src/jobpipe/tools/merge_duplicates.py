"""Merge reposts of one job by different Posters (agency reposts) into one Posting.

The URL-hash merge only joins Sightings of the same link. This tool compares each
Posting not yet checked with every other Posting (archived ones included) by text
similarity (see jobpipe.duplicates): a clear match is merged, a clearly different
pair is left alone, and a grey-zone pair is decided by one Jev "same job?" question
(merged when Jev's P(same job) reaches `same_job_min_probability` from
3-settings/jev.md, kept apart when P(different) does; this is not a Gate).

A merge keeps one Posting: the one with an Application, else the one first seen.
The kept Posting gets every source and every Profile in `found_by` of both, and the
earliest first_seen. The other one is archived with archive_reason `duplicate` and
`duplicate_of` linking to the kept one; its note, id and links stay, and a later
Sighting of its URL adds its source and Profiles to the kept Posting. Two Postings that both have an Application are never
merged: they are listed under `problems` as E203 (escalate), as is a pair Jev is
unsure about. The two notes are read again and written under the `postings` lock
when they are merged, so a change made since the run read them is kept.

Postings with only a short summary are compared once their full text arrives
(`not_checked`). Without Jev (`jev.enabled: false` in 3-settings/jev.md, or no
JEV_API_KEY) grey-zone
pairs stay apart and are listed under `undecided`, to be asked on a later run.
Run it after fetch_full_text and before score_postings.

E401 (wait) when Jev errs: what was merged before is kept and listed in `data`.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

from jobpipe import clock
from jobpipe import questions as ask
from jobpipe.adapters.jev import Jev, JevFailed, NoulAnswer
from jobpipe.applications import APPLICATIONS_DIR, posting_link
from jobpipe.duplicates import (
    GREY_FROM, MERGE_AT, comparable, is_duplicate, merge_fronts, shingles, similarity,
)
from jobpipe.errors import ToolError
from jobpipe.identity import IdentityRedactor
from jobpipe import jev_ask
from jobpipe.jev_ask import JEV_RETRY_AFTER, posting_state
from jobpipe.locks import postings_lock
from jobpipe.notes import NoteFormatError, append_event, read_note, write_note
from jobpipe.postings import POSTINGS_DIR
from jobpipe.secrets import get_secret
from jobpipe.settings import JevSettings, load_jev_settings
from jobpipe.state import State
from jobpipe.tool import Success, Tool, argument_parser
from jobpipe.vault import vault_root

SAME_JOB = ask.noul(
    "same_job", "Do `posting_a` and `posting_b` advertise the same job opening?",
    ask.INTERNAL,
    true="Both ads describe one opening: the same role, duties and workplace, even when "
         "one is a repost by another publisher, such as a recruitment firm or a job board, "
         "that hides or renames the employer and rewords the text.",
    false="The ads describe different openings: a different role, different duties or a "
          "different workplace, even when they share skills or wording.")


class _Posting:
    def __init__(self, path: Path, front: dict[str, Any], body: str) -> None:
        self.path, self.front, self.body = path, front, body
        self.id = str(front["id"])
        self.shingles = shingles(front)

    def reread(self) -> None:
        """The note as it is now: another process may have changed it since."""
        self.front, self.body = read_note(self.path)

    def save(self) -> None:
        write_note(self.path, self.front, self.body)


def merge(args: argparse.Namespace) -> Success:
    vault = vault_root()
    moment = clock.now()
    now = clock.iso(moment)
    settings = load_jev_settings(vault)
    redact = IdentityRedactor.for_vault(vault)
    key = get_secret("JEV_API_KEY")
    jev = Jev(key, get_secret("JEV_API_URL")) if settings.enabled and key else None
    result: dict[str, Any] = {"mode": "jev" if jev else "jev_unavailable", "merged": {},
                              "undecided": [], "not_checked": [], "problems": []}
    postings = _postings(vault)
    compared: set[tuple[str, str]] = set()
    stopped: ToolError | None = None
    with State(vault) as state:
        for posting in sorted(postings.values(), key=_age):
            if state.is_duplicate_checked(posting.id) or is_duplicate(posting.front):
                continue
            if not comparable(posting.shingles):
                result["not_checked"].append(posting.id)
                continue
            try:
                settled = _check(vault, moment.date(), now, state, jev, settings, redact,
                                 posting, postings, compared, result)
            except ToolError as error:
                stopped = error
                break
            if settled:
                state.remember_duplicate_check(posting.id, now)
    _check_links(vault, postings)
    if stopped is not None:
        stopped.data = result
        stopped.cost_eur = jev.spent_eur if jev else 0.0
        raise stopped
    return Success(data=result, cost_eur=jev.spent_eur if jev else 0.0,
                   checks=["merged_notes_kept", "links_resolve",
                                        "one_posting_per_application"])


def _postings(vault: Path) -> dict[str, _Posting]:
    found = {}
    for path in sorted((vault / POSTINGS_DIR).glob("*.md")):
        try:
            front, body = read_note(path)
        except NoteFormatError:
            continue
        if front.get("id"):
            found[str(front["id"])] = _Posting(path, front, body)
    return found


def _age(posting: _Posting) -> tuple[str, str]:
    return str(posting.front.get("first_seen") or ""), posting.id


def _check(
    vault: Path, day: Any, now: str, state: State, jev: Jev | None, settings: JevSettings,
    redact: IdentityRedactor, posting: _Posting, postings: dict[str, _Posting],
    compared: set[tuple[str, str]], result: dict[str, Any],
) -> bool:
    """Compare one Posting with every other; False when a grey-zone pair is left
    undecided (no Jev), so the Posting is compared again on a later run."""
    settled = True
    for other in sorted(postings.values(), key=_age):
        pair = (min(posting.id, other.id), max(posting.id, other.id))
        if (other.id == posting.id or pair in compared or is_duplicate(other.front)
                or not comparable(other.shingles)):
            continue
        compared.add(pair)
        alike = similarity(posting.shingles, other.shingles)
        if alike < GREY_FROM:
            continue
        if alike < MERGE_AT:
            same = state.same_job(posting.id, other.id)
            if same is None:
                if jev is None:
                    result["undecided"].append(list(pair))
                    settled = False
                    continue
                same = _ask(vault, day, now, state, jev, settings, redact, posting, other,
                            result)
            if not same:
                continue
        _merge_pair(vault, state, now, posting, other, result)
        if is_duplicate(posting.front):
            break
    return settled


def _ask(
    vault: Path, day: Any, now: str, state: State, jev: Jev, settings: JevSettings,
    redact: IdentityRedactor, one: _Posting, other: _Posting, result: dict[str, Any],
) -> bool:
    first, second = sorted((one, other), key=lambda posting: posting.id)
    reply = jev_ask.ask(vault, day, jev, redact, settings.model,
                        f"same-job-{first.id}-{second.id}",
                        {"posting_a": posting_state(first.front),
                         "posting_b": posting_state(second.front)}, [SAME_JOB])
    try:
        answer = reply.answers()[SAME_JOB.id]
        if not isinstance(answer, NoulAnswer):
            raise JevFailed(f"the same-job answer is not a yes/no answer: {answer!r}")
    except JevFailed as failed:
        raise ToolError("E401", f"Jev's same-job answer for {first.id} and {second.id} could "
                        f"not be used: {failed}.", cost_eur=jev.spent_eur,
                        posting_id=first.id, retry_after=JEV_RETRY_AFTER,
                        hint="Wait and run merge_duplicates again; nothing is merged "
                             "another way.") from None
    p = answer.p_yes
    if p >= settings.same_job_min_probability:
        same = True
    elif 1 - p >= settings.same_job_min_probability:
        same = False
    else:
        same = False
        result["problems"].append(_unclear(first.id, second.id,
                                           f"Jev is unsure ({p:.2f}) whether they are "
                                           "the same job; they stay apart."))
    state.remember_same_job(first.id, second.id, same, now)
    return same


def _merge_pair(
    vault: Path, state: State, now: str, one: _Posting, other: _Posting,
    result: dict[str, Any],
) -> None:
    applied = [posting for posting in (one, other) if _has_application(vault, state, posting.id)]
    if len(applied) == 2:
        result["problems"].append(_unclear(one.id, other.id,
                                           "Both Postings have an Application, so they are "
                                           "not merged; the Candidate decides."))
        return
    kept = applied[0] if applied else min((one, other), key=_age)
    absorbed = other if kept is one else one
    with postings_lock(vault):  # both merged as they are now, not as first read
        kept.reread()
        absorbed.reread()
        kept.front, absorbed.front = merge_fronts(kept.front, absorbed.front,
                                                  posting_link(kept.id))
        append_event(kept.front, now, "merged", absorbed.id)
        append_event(absorbed.front, now, "merged_into", kept.id)
        absorbed.body = (f"> Same job as {posting_link(kept.id)}: merged there.\n\n"
                         + absorbed.body)
        kept.save()
        absorbed.save()
    state.merge_postings(absorbed.id, kept.id)
    result["merged"] = {**{gone: (kept.id if into == absorbed.id else into)
                           for gone, into in result["merged"].items()},
                        absorbed.id: kept.id}


def _has_application(vault: Path, state: State, pid: str) -> bool:
    return state.has_application(pid) or (vault / APPLICATIONS_DIR / f"{pid}.md").is_file()


def _unclear(one: str, other: str, detail: str) -> dict[str, Any]:
    return {"code": "E203", "posting_id": one, "other_posting_id": other,
            "next_step": "escalate", "detail": detail}


def _check_links(vault: Path, postings: dict[str, _Posting]) -> None:
    """Output check: every duplicate links to a Posting note that exists, and every
    Application's Posting is one that was kept."""
    for posting in postings.values():
        if is_duplicate(posting.front):
            target = str(posting.front.get("duplicate_of") or "").strip("[]")
            if not (vault / f"{target}.md").is_file():
                raise RuntimeError(f"{posting.id} links to a missing Posting: {target}")
    for path in (vault / APPLICATIONS_DIR).glob("*.md"):
        applied = postings.get(path.stem)
        if applied is not None and is_duplicate(applied.front):
            raise RuntimeError(f"The Application {path.stem} lost its Posting to a merge")


def _parser() -> argparse.ArgumentParser:
    return argument_parser("merge_duplicates", __doc__)


TOOL = Tool(name="merge_duplicates", stage="dedup", parser=_parser(), handler=merge)


def main() -> None:
    sys.exit(TOOL.main())


if __name__ == "__main__":
    main()
