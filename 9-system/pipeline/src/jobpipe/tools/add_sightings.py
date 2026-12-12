"""Add the Sightings the agent read from an alert email no parser understood.

Input (a JSON file, or `-` for stdin):
  {"message_id": "<id from fetch_alerts' unparsed list>",
   "sightings": [{"title", "company", "url", "source", "location"?, "text"?,
                  "remote"?, "contract"?, "language"?, "salary"?}]}

`salary` is the pay exactly as the email words it ("35-40 k€", "13 €/h"); leave it
out when the email states none. Each Sighting is normalised and deduplicated like a parsed one and written as a
Posting in Triage, found by every enabled Profile (an email answers no Profile's
query, so each of them judges it). The email then stops being returned as unparsed; an empty
`sightings` list dismisses an email that lists no jobs. If any Sighting fails
normalisation the call writes nothing and gives E201 naming the field.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from jobpipe import clock
from jobpipe.errors import ToolError
from jobpipe.identity import IdentityRedactor
from jobpipe.postings import PostingStore
from jobpipe.profiles import enabled_profiles
from jobpipe.raw import save_raw
from jobpipe.sightings import InvalidSighting, Sighting, normalise
from jobpipe.sourcing import record_sightings
from jobpipe.state import State
from jobpipe.tool import Success, Tool, argument_parser
from jobpipe.vault import vault_root


def add(args: argparse.Namespace) -> Success:
    vault = vault_root()
    moment = clock.now()
    now = clock.iso(moment)
    redact = IdentityRedactor.for_vault(vault)
    payload = redact.scrub(_read_input(args.input))
    message_id, raws = _shape(payload)
    sightings = _normalise_all(raws)
    found_by = [profile.slug for profile in enabled_profiles(vault)]

    save_raw(vault, moment.date(), "agent", f"{now}-{message_id or 'no-email'}", payload)
    with State(vault) as state:
        store = PostingStore(vault, state, now, redact)
        by_source: dict[str, list[Sighting]] = {}
        for sighting in sightings:
            by_source.setdefault(sighting.source, []).append(sighting)
        # Counts toward the usual count; an email has no query, so every enabled Profile.
        record_sightings(state, store, moment.date(), by_source, found_by)
        if message_id:
            state.mark_processed(message_id, sightings[0].source if sightings else None, now)
        store.check()
    return Success(
        data={
            "message_id": message_id,
            "sightings": len(sightings),
            "postings": store.summary(),
        },
        checks=["sightings_normalised", "postings_follow_schema", "no_personal_details"],
    )


def _read_input(where: str) -> Any:
    try:
        text = sys.stdin.read() if where == "-" else Path(where).read_text(encoding="utf-8")
        return json.loads(text)
    except (OSError, json.JSONDecodeError) as error:
        raise ToolError("E002", f"Could not read the Sightings JSON: {error}", param="input",
                        hint="Pass a JSON file (or - for stdin) shaped as in the tool's help.")


def _shape(payload: Any) -> tuple[str | None, list[Any]]:
    if not isinstance(payload, dict) or not isinstance(payload.get("sightings"), list):
        raise ToolError("E002", "The input must be an object with a `sightings` list.",
                        param="sightings",
                        hint='Send {"message_id": "...", "sightings": [...]}.')
    message_id = payload.get("message_id")
    return (str(message_id) if message_id else None), payload["sightings"]


def _normalise_all(raws: list[Any]) -> list[Sighting]:
    sightings, problems = [], {}
    for index, raw in enumerate(raws):
        try:
            if not isinstance(raw, dict):
                raise InvalidSighting({"": "must be an object"})
            sightings.append(normalise(raw))
        except InvalidSighting as invalid:
            for field, why in invalid.problems.items():
                problems[f"sightings[{index}].{field}".rstrip(".")] = why
    if problems:
        raise ToolError(
            "E201",
            "; ".join(f"{field}: {why}" for field, why in problems.items()),
            param=next(iter(problems)),
            hint="Re-read the email and fix these fields (title, company, url and source "
                 "are required), then send all the Sightings again. Nothing was written.",
        )
    return sightings


def _parser() -> argparse.ArgumentParser:
    parser = argument_parser("add_sightings", __doc__)
    parser.add_argument("--input", default="-", help="JSON file with the Sightings, or - for stdin")
    return parser


TOOL = Tool(name="add_sightings", stage="normalise", parser=_parser(), handler=add)


def main() -> None:
    sys.exit(TOOL.main())


if __name__ == "__main__":
    main()
