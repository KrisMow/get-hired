"""The same-Employer warning shown at Approval.

An Application waiting for Approval is warned when another open Application
(any status but `closed`), under any Profile, has a Posting with the same company SIREN and a
similar title: the same job may already reach that Employer through another
Poster, and going around a Cabinet that put the Candidate forward burns both.

Titles are similar when their words overlap by at least half (Jaccard), once
accents, case, punctuation, gender marks such as (H/F) and filler words are
taken out.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

from jobpipe import layout

SIMILAR_TITLES = 0.5
FILLER = {
    "h", "f", "hf", "fh", "m", "x", "de", "du", "des", "d", "la", "le", "les", "l", "en", "et",
    "a", "au", "aux", "un", "une", "pour", "sur", "the", "of", "and", "for",
}


@dataclass(frozen=True)
class Candidacy:
    """What the warning needs from one Application and its Posting."""
    posting_id: str
    status: str
    siren: str | None
    title: str
    profile: str | None = None  # the Profile the Application is under (ADR 0004)


def title_words(title: str) -> set[str]:
    plain = unicodedata.normalize("NFKD", title.casefold())
    plain = "".join(char for char in plain if not unicodedata.combining(char))
    return {word for word in re.findall(r"[a-z0-9+#]+", plain) if word not in FILLER}


def similar_titles(first: str, second: str) -> bool:
    a, b = title_words(first), title_words(second)
    if not a or not b:
        return False
    return len(a & b) / len(a | b) >= SIMILAR_TITLES


def overlapping(application: Candidacy, others: list[Candidacy]) -> list[str]:
    """The Posting ids of the other open Applications at the same Employer for a
    similar title."""
    if not application.siren:
        return []
    return [
        other.posting_id for other in others
        if other.posting_id != application.posting_id
        and other.status != "closed"
        and other.siren == application.siren
        and similar_titles(application.title, other.title)
    ]


def warning_text(siren: str, overlaps: list[Candidacy]) -> str:
    """The warning, naming each other Application with the Profile it is under."""
    links = ", ".join(f"[[{layout.APPLICATIONS}/{other.posting_id}]] ({other.profile or 'no Profile'})"
                      for other in overlaps)
    return (f"Same Employer (SIREN {siren}) and a similar title as open Application(s) "
            f"{links}: check that no Cabinet has already put you forward for this job.")
