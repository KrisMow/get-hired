"""What every sourcing tool does with its Sightings: write them as Postings, add
today's count per source and compare it with the usual count (E104)."""

from __future__ import annotations

from dataclasses import replace
from datetime import date
from typing import Any, Iterable

from jobpipe.postings import PostingStore
from jobpipe.sightings import Sighting
from jobpipe.state import State


def record_sightings(
    state: State, store: PostingStore, today: date, found: dict[str, list[Sighting]],
    found_by: Iterable[str] | None = None,
) -> dict[str, dict[str, Any]]:
    """Record each source's Sightings; returns {source: {"sightings", "usual"}}, the
    sightings being today's total for that source. `found_by`, when given, is the
    Profiles every Sighting is found by: for a Source no Profile queries (an alert
    inbox), every enabled Profile."""
    profiles = tuple(sorted(set(found_by))) if found_by is not None else None
    per_source = {}
    for source, sightings in found.items():
        for sighting in sightings:
            store.record(sighting if profiles is None else replace(sighting, profiles=profiles))
        total = state.add_sightings(today, source, len(sightings))
        per_source[source] = {"sightings": total, "usual": state.usual_count(source, today)}
    return per_source


def silent_sources(
    per_source: dict[str, dict[str, Any]], excused: Iterable[str] = (),
) -> list[dict[str, Any]]:
    """An E104 problem for each source with no Sighting today although it usually has some."""
    skip = set(excused)
    return [
        {"code": "E104", "source": source,
         "detail": f"{source} has 0 Sightings today; usually {counts['usual']:g}"}
        for source, counts in per_source.items()
        if counts["sightings"] == 0 and counts["usual"] and source not in skip
    ]
