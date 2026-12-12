"""The figures of the Dashboard's charts (spec §1), ready to draw as JSON.

- Postings per day: each Posting counted once, on the local day of its `first_seen`,
  under the Source that first sighted it (`sources[0]`), over the last 30 days.
- Routing outcome: how many Postings went each route (archive, Triage, shortlist);
  with a Profile chosen, that Profile's own route (`profiles.<slug>.route`).
- Funnel: Sighted Postings, then shortlisted, drafted, approved and sent. Each step
  holds only what the step before holds, so the bars never grow.
- Agent cost per run: what each run cost in EUR, oldest first.

Under a Profile filter a Posting counts when that Profile found it (`found_by`), a
shortlisted Posting or an Application when it is under that Profile (`profile`).
The cost per run is the whole pipeline's: a run serves every Profile at once.

The colours are the dark theme's, checked for colour-blind separation on the card
surface (#10303b): a Source keeps its colour whatever the filter shows.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from jobpipe.numbers import is_number
from jobpipe.ui import data

DAYS = 30  # how far back Postings per day reaches, today included
RUNS = 30  # how many runs the cost chart shows, the latest

# Categorical, in this order: orange, cyan, amber, violet, green. A sixth Source and
# the ones after it share OTHER.
SOURCE_COLOURS = ("#f26b1d", "#2aa5b2", "#d0861a", "#8b6cf0", "#2fae5a")
OTHER = "#6b8790"
ROUTES = (  # route value, label, colour
    ("archive", "Archived", OTHER),
    ("triage", "Triage", "#f26b1d"),
    ("draft", "Shortlisted", "#2aa5b2"),
)
FUNNEL_COLOUR = "#f26b1d"
COST_COLOUR = "#5ed6e0"

# Application statuses that come after a Draft was written, and after one was approved.
_DRAFTED = frozenset({"to_approve", "approved"})
_APPROVED = frozenset({"approved"})


def dashboard(vault: Path, profile: str | None, now: datetime) -> dict[str, Any]:
    """Every chart's figures, by chart."""
    return {
        "per_day": postings_per_day(vault, profile, now),
        "routing": routing(vault, profile),
        "funnel": funnel(vault, profile),
        "cost": cost_per_run(vault),
    }


# ---------- Postings per day ----------

def postings_per_day(vault: Path, profile: str | None, now: datetime) -> dict[str, Any]:
    today = now.astimezone().date()
    days = [today - timedelta(days=back) for back in range(DAYS - 1, -1, -1)]
    index = {day: at for at, day in enumerate(days)}
    seen: list[tuple[str, int, bool]] = []  # first Source, day index, under the filter
    for front in data.postings(vault).values():
        day = _local_day(front.get("first_seen"))
        sources = front.get("sources")
        if day not in index or not isinstance(sources, list) or not sources:
            continue
        seen.append((str(sources[0]), index[day], _found_by(front, profile)))

    colours = _source_colours(vault, {source for source, _, _ in seen})
    counts: dict[str, list[int]] = {}
    for source, at, shown in seen:
        key = source if source in colours else "other"
        row = counts.setdefault(key, [0] * DAYS)
        row[at] += shown
    series: list[dict[str, Any]] = [{"source": source, "label": data.source_label(source),
               "colour": colours[source], "counts": counts[source]}
              for source in colours if any(counts.get(source, ()))]
    if any(counts.get("other", ())):
        series.append({"source": "other", "label": "Other Sources", "colour": OTHER,
                       "counts": counts["other"]})
    return {"days": [day.isoformat() for day in days], "series": series,
            "total": sum(sum(entry["counts"]) for entry in series)}


def _source_colours(vault: Path, present: set[str]) -> dict[str, str]:
    """A colour for each Source with Postings in the window, in the sources note's order
    (its enabled Sources first), the ones past the palette left out (they are Other)."""
    listed = [item.name for item in data.sources(vault)[0]]
    ordered = [name for name in listed if name in present]
    ordered += sorted(present - set(listed))
    return dict(zip(ordered, SOURCE_COLOURS))


def _local_day(value: Any) -> date | None:
    if isinstance(value, datetime):
        moment = value
    elif isinstance(value, date):
        return value
    elif isinstance(value, str) and value:
        try:
            moment = datetime.fromisoformat(value)
        except ValueError:
            return None
    else:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone().date()


def _found_by(posting: dict[str, Any], profile: str | None) -> bool:
    found_by = posting.get("found_by")
    return profile is None or (isinstance(found_by, list) and profile in found_by)


# ---------- Routing outcome ----------

def routing(vault: Path, profile: str | None) -> dict[str, Any]:
    counts = dict.fromkeys((route for route, _, _ in ROUTES), 0)
    for front in data.postings(vault).values():
        route = front.get("route")
        if profile is not None:
            judged = front.get("profiles")
            own = judged.get(profile) if isinstance(judged, dict) else None
            route = own.get("route") if isinstance(own, dict) else None
        if route in counts:
            counts[route] += 1
    return {"slices": [{"route": route, "label": label, "colour": colour,
                        "count": counts[route]} for route, label, colour in ROUTES],
            "total": sum(counts.values())}


# ---------- Funnel ----------

def funnel(vault: Path, profile: str | None) -> dict[str, Any]:
    postings = data.postings(vault)
    applications = [front for front in data.applications(vault).values()
                    if data.under_profile(front, profile)]
    shortlisted = {pid for pid, front in postings.items()
                   if front.get("status") == "shortlisted" and data.under_profile(front, profile)}
    shortlisted |= {str(front.get("posting_id")) for front in applications}
    sent = [front for front in applications if data.is_sent(front)]
    approved = [front for front in applications
                if data.is_sent(front) or front.get("status") in _APPROVED
                or any(draft.get("approved_at") for draft in _drafts(front))]
    drafted = [front for front in applications
               if data.is_sent(front) or front.get("status") in _DRAFTED or _drafts(front)]
    steps = (
        ("Sighted", sum(_found_by(front, profile) for front in postings.values())),
        ("Shortlisted", len(shortlisted)),
        ("Drafted", len(drafted)),
        ("Approved", len(approved)),
        ("Sent", len(sent)),
    )
    return {"steps": [{"label": label, "count": count} for label, count in steps],
            "colour": FUNNEL_COLOUR}


def _drafts(application: dict[str, Any]) -> list[dict[str, Any]]:
    drafts = application.get("drafts")
    return [draft for draft in drafts if isinstance(draft, dict)] if isinstance(drafts, list) else []


# ---------- Agent cost per run ----------

def cost_per_run(vault: Path) -> dict[str, Any]:
    """Each run's cost: the run wrapper's own trace line holds the whole run's (every
    attempt, the agent and its tools). A run with no such line reads it from its saved
    summaries (the tools' cost the agent summed, plus the agent's own), and ended when
    it started (its run id). A run that ended OK without a summary was `--kill` or
    `--release`, not a run."""
    summaries: dict[str, list[dict[str, Any]]] = {}
    for record in data.run_records(vault):
        summaries.setdefault(record["run_id"], []).append(record)
    wrapper: dict[str, dict[str, Any]] = {}
    for traced in data.trace_lines(vault):
        if traced.get("tool") == "run" and isinstance(traced.get("run_id"), str):
            wrapper[traced["run_id"]] = traced

    runs: list[dict[str, Any]] = []
    for run_id in {*summaries, *wrapper}:
        line = wrapper.get(run_id)
        records = summaries.get(run_id, [])
        ok = line is None or line.get("exit") == 0
        if ok and not records:
            continue
        ended = _utc(line.get("ts") if line else None) or _utc(run_id)
        cost = line.get("cost_eur") if line else None
        if not is_number(cost):
            cost = _run_cost(records)
        if ended is None:
            continue
        dry = [record.get("dry_run") for record in records
               if isinstance(record.get("dry_run"), bool)]
        runs.append({"run_id": run_id, "ended": ended.strftime("%Y-%m-%dT%H:%M:%SZ"),
                     "cost_eur": round(float(cost), 4), "ok": ok,
                     "code": None if ok or line is None else line.get("code"),
                     "dry_run": dry[-1] if dry else None})
    runs.sort(key=lambda run: run["ended"])
    return {"runs": runs[-RUNS:], "colour": COST_COLOUR}


def _run_cost(records: list[dict[str, Any]]) -> float:
    """A run's cost from its saved records: the wrapper's summary of its last attempt
    holds the whole run; an older record holds only its own attempt."""
    whole = [record for record in records if record.get("written_by") == "wrapper"]
    if whole:
        return _summed(whole[-1])
    return sum(_summed(record) for record in records)


def _summed(record: dict[str, Any]) -> float:
    summary = record.get("summary")
    measured = record.get("measured")
    tools = summary.get("cost_eur") if isinstance(summary, dict) else None
    if record.get("written_by") == "wrapper":  # the whole run so far, the agent included
        return float(tools) if is_number(tools) else 0.0
    agent = measured.get("cost_eur") if isinstance(measured, dict) else None
    return sum(float(value) for value in (tools, agent) if is_number(value))


def _utc(value: Any) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        moment = datetime.fromisoformat(value)
    except ValueError:
        return None
    return moment.replace(tzinfo=timezone.utc) if moment.tzinfo is None else moment.astimezone(timezone.utc)
