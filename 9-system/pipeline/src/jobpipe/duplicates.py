"""Near-duplicate Postings: the same job posted by several Posters under different URLs.

Two Postings are compared on their title and text as sets of three-word shingles
(lower case, accents and punctuation dropped). Their similarity is the share of
the smaller set found in the larger one, so an agency repost that adds its own
intro or footer to the Employer's text still scores near 1.

- similarity at or over MERGE_AT: clearly the same job, merged in code;
- under GREY_FROM: clearly different, never merged;
- in between (the grey zone): Jev is asked "same job?" and decides.

A Posting with fewer than MIN_SHINGLES shingles (an alert's one-line summary) is
not compared until its full text arrives.

A merge keeps one Posting and archives the other as `duplicate` (see merge()):
both notes stay, so no note id or link breaks.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Any

from jobpipe.salary import SALARY_FIELDS

MERGE_AT = 0.85
GREY_FROM = 0.5
MIN_SHINGLES = 30
SHINGLE_WORDS = 3
DUPLICATE = "duplicate"


def shingles(front: dict[str, Any]) -> frozenset[tuple[str, ...]]:
    text = f"{front.get('title') or ''} {front.get('text') or ''}"
    plain = unicodedata.normalize("NFKD", text.lower())
    plain = "".join(char for char in plain if not unicodedata.combining(char))
    words = re.findall(r"[a-z0-9]+", plain)
    return frozenset(tuple(words[at:at + SHINGLE_WORDS])
                     for at in range(len(words) - SHINGLE_WORDS + 1))


def comparable(found: frozenset[tuple[str, ...]]) -> bool:
    return len(found) >= MIN_SHINGLES


def similarity(one: frozenset[tuple[str, ...]], other: frozenset[tuple[str, ...]]) -> float:
    smaller = min(len(one), len(other))
    return len(one & other) / smaller if smaller else 0.0


def is_duplicate(front: dict[str, Any]) -> bool:
    return front.get("archive_reason") == DUPLICATE


def merge_fronts(
    kept: dict[str, Any], absorbed: dict[str, Any], link: str,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """The kept Posting with every source and every finding Profile (`found_by`) of
    both and the earliest first_seen (and the other's pay when it states none), and
    the absorbed one archived as a duplicate of `link`. Events are left to the caller."""
    sources = list(kept.get("sources") or [])
    sources += [source for source in absorbed.get("sources") or [] if source not in sources]
    found_by = sorted({*(kept.get("found_by") or []), *(absorbed.get("found_by") or [])})
    seen = [str(front["first_seen"]) for front in (kept, absorbed) if front.get("first_seen")]
    merged = {**kept, "sources": sources, "found_by": found_by,
              "first_seen": min(seen) if seen else None}
    if not _has_salary(kept) and _has_salary(absorbed):
        merged.update({key: absorbed.get(key) for key in SALARY_FIELDS})
    archived = {**absorbed, "route": "archive", "status": "archived",
                "archive_reason": DUPLICATE, "duplicate_of": link}
    return merged, archived


def _has_salary(front: dict[str, Any]) -> bool:
    return front.get("salary_net_min") is not None or front.get("salary_net_max") is not None
