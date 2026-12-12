"""The run summary and its schema check, and the short report the agent ends with.

The wrapper writes the run summary (jobpipe.run) from the commands it ran and the
ones it saw the agent run:

  {"counts": {"<stage>": <int >= 0>, ...},
   "exit_codes": {"<exit code 0-6>": <int >= 0>, ...},
   "cost_eur": <number >= 0>,
   "escalations": [{"code": "E...", "posting_id"?: "...", "detail"?: "..."}],  (optional)
   "notes": "<text>"}                                                         (optional)

The agent's last message holds one JSON object, bare or in a ```json block, with
only what the wrapper cannot see: what to escalate and its notes (E805 otherwise):

  {"escalations": [{"code": "E...", "posting_id"?: "...", "detail"?: "..."}],
   "notes": "<text>"}                                                         (optional)
"""

from __future__ import annotations

import json
import re
from typing import Any

from jobpipe.numbers import is_number

STAGES = {
    "sourcing", "normalise", "dedup", "enrich", "score",
    "draft", "draft_qa", "send", "track", "agent",
}
EXIT_CODES = {str(code) for code in range(7)}
REQUIRED = {"counts", "exit_codes", "cost_eur"}
OPTIONAL = {"escalations", "notes"}

AGENT_REQUIRED = {"escalations"}

AGENT_HINT = (
    "End with one JSON object: {\"escalations\": [{\"code\", \"posting_id\"?, "
    "\"detail\"?}], \"notes\"?: <text>}. The wrapper counts the commands itself."
)

_FENCED = re.compile(r"```(?:json)?\s*\n(.*?)```", re.DOTALL)


def check_summary(text: str) -> tuple[dict[str, Any] | None, list[str]]:
    """Return (summary, []) when valid, else (None, the problems found)."""
    summary = _extract(text)
    if summary is None:
        return None, ["the final message holds no JSON object"]
    problems = _problems(summary)
    return (None, problems) if problems else (summary, [])


def check_agent_report(text: str) -> tuple[dict[str, Any] | None, list[str]]:
    """The agent's final report: (report, []) when valid, else (None, the problems)."""
    report = _extract(text)
    if report is None:
        return None, ["the final message holds no JSON object"]
    problems = [f"`{key}` is missing" for key in sorted(AGENT_REQUIRED - report.keys())]
    problems += [f"`{key}` is not part of the report"
                 for key in sorted(report.keys() - AGENT_REQUIRED - OPTIONAL)]
    problems += _escalations_and_notes(report)
    return (None, problems) if problems else (report, [])


def _extract(text: str) -> dict[str, Any] | None:
    for candidate in [text.strip(), *reversed(_FENCED.findall(text))]:
        try:
            value = json.loads(candidate)
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict):
            return value
    return None


def _problems(summary: dict[str, Any]) -> list[str]:
    problems = [f"`{key}` is missing" for key in sorted(REQUIRED - summary.keys())]
    problems += [f"`{key}` is not part of the summary"
                 for key in sorted(summary.keys() - REQUIRED - OPTIONAL)]
    if "counts" in summary:
        problems += _counts(summary["counts"], "counts", STAGES)
    if "exit_codes" in summary:
        problems += _counts(summary["exit_codes"], "exit_codes", EXIT_CODES)
    cost = summary.get("cost_eur", 0)
    if not is_number(cost) or cost < 0:
        problems.append("`cost_eur` must be a number >= 0")
    return problems + _escalations_and_notes(summary)


def _escalations_and_notes(value: dict[str, Any]) -> list[str]:
    problems = []
    escalations = value.get("escalations", [])
    if not isinstance(escalations, list) or not all(
        isinstance(item, dict) and isinstance(item.get("code"), str) for item in escalations
    ):
        problems.append("`escalations` must be a list of objects with a `code`")
    if not isinstance(value.get("notes", ""), str):
        problems.append("`notes` must be text")
    return problems


def _counts(value: Any, name: str, allowed: set[str]) -> list[str]:
    if not isinstance(value, dict):
        return [f"`{name}` must be an object"]
    problems = []
    for key, count in value.items():
        if key not in allowed:
            problems.append(f"`{name}.{key}` is not a known key")
        if isinstance(count, bool) or not isinstance(count, int) or count < 0:
            problems.append(f"`{name}.{key}` must be a whole number >= 0")
    return problems
