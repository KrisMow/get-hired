"""Alert fetcher: job alert emails in the alias inbox become Postings in Triage.

Reads the Gmail label named in 3-settings/sources.md (the last
`alerts.lookback_days` days, or the last N with `--days N` or JOBPIPE_FETCH_DAYS), parses each new email with
its platform's parser, normalises and deduplicates the Sightings, and writes
Posting notes with status `to_triage`. Emails that no parser understands are
returned under `unparsed` for the agent to read; they stay pending until the
agent hands their Sightings (or none) to add_sightings with their message_id.

After doing all the work it could, it reports the first problem with the
results under `data`: E105 (exit 5) when a known sender's email yields no
Sightings (its layout changed); E104 (exit 5) when a source that usually has
Sightings has none today (rolling 7-day average); E201 (exit 2) when a parsed
Sighting fails normalisation, so the agent re-reads that email.
A label missing in Gmail is E003 (exit 5): a settings problem, never retried.
"""

from __future__ import annotations

import argparse
import sys
from datetime import timedelta
from typing import Any

from jobpipe import clock
from jobpipe.adapters.gmail import Gmail
from jobpipe.alerts import PARSERS, Email, RawSighting, parser_for, readable_text
from jobpipe.errors import ToolError
from jobpipe.fetch_window import add_days_argument, asked_days
from jobpipe.identity import IdentityRedactor
from jobpipe.postings import PostingStore
from jobpipe.raw import save_raw
from jobpipe.secrets import get_secret
from jobpipe.profiles import enabled_profiles
from jobpipe.settings import load_sources
from jobpipe.sightings import InvalidSighting, Sighting, normalise
from jobpipe.sourcing import record_sightings, silent_sources
from jobpipe.state import State
from jobpipe.tool import Success, Tool, argument_parser
from jobpipe.vault import vault_root

ALERT_SOURCES = tuple(parser.source for parser in PARSERS)


def fetch(args: argparse.Namespace) -> Success:
    vault = vault_root()
    moment = clock.now()
    now, today = clock.iso(moment), moment.date()
    sources = load_sources(vault)
    profiles = enabled_profiles(vault)
    found_by = [profile.slug for profile in profiles]
    redact = IdentityRedactor.for_vault(vault)
    enabled = [source for source in ALERT_SOURCES if sources.is_enabled(source)]

    emails: list[Email] = []
    if enabled:
        gmail = Gmail(get_secret("GMAIL_ADDRESS"), get_secret("GMAIL_APP_PASSWORD"))
        days = asked_days(args)
        since = today - timedelta(days=days) if days else sources.inbox_since(today)
        response = gmail.inbox(sources.inbox_label, since)
        _raise_for_status(response.status, response.body, sources.inbox_label)
        emails = [Email.from_recording(redact.scrub(raw)) for raw in response.body or []]

    sources_read = set(enabled)
    tally = {"read": 0, "already_processed": 0, "source_disabled": 0}
    unparsed: list[dict[str, Any]] = []
    problems: list[dict[str, Any]] = []
    with State(vault) as state:
        store = PostingStore(vault, state, now, redact)
        for email in emails:
            if state.is_processed(email.message_id):
                tally["already_processed"] += 1
                continue
            parser = parser_for(email)
            if parser is not None and parser.source not in sources_read:
                tally["source_disabled"] += 1
                continue
            tally["read"] += 1
            save_raw(vault, today, "gmail", email.message_id, email.as_dict())
            if parser is None:
                unparsed.append(_for_agent(email, None, "no_parser"))
                continue
            sightings, invalid = _normalise_each(parser.sightings(email))
            # Written before the email is marked processed, so none is lost.
            record_sightings(state, store, today, {parser.source: sightings}, found_by)
            if not sightings and not invalid:
                problems.append(_problem("E105", parser.source, email,
                                         f"{parser.source} email parsed into zero Sightings"))
                unparsed.append(_for_agent(email, parser.source, "layout_changed"))
            elif invalid:
                # Keep the valid Sightings; the agent re-reads the email for the rest.
                problems.append(_problem("E201", parser.source, email, "; ".join(invalid)))
                unparsed.append(_for_agent(email, parser.source, "invalid_sighting"))
            else:
                state.mark_processed(email.message_id, parser.source, now)

        # No new Sighting: this only reads each source's total for today.
        per_source = record_sightings(state, store, today, {s: [] for s in enabled})
        layout_changed = {p["source"] for p in problems if p["code"] == "E105"}
        problems += silent_sources(per_source, excused=layout_changed)
        store.check()

    data = {
        "emails": tally,
        "sources": per_source,
        "postings": store.summary(),
        "unparsed": unparsed,
        "problems": problems,
        "search": {profile.slug: profile.search.as_dict() for profile in profiles},
    }
    _escalate(problems, data)
    return Success(
        data=data,
        checks=["inbox_read", "each_sighting_has_url", "usual_count_compared",
                "postings_follow_schema", "no_personal_details"],
    )


def _normalise_each(raws: list[RawSighting]) -> tuple[list[Sighting], list[str]]:
    sightings, invalid = [], []
    for index, raw in enumerate(raws):
        try:
            sightings.append(normalise(raw))
        except InvalidSighting as error:
            invalid.append(f"Sighting {index + 1} ({raw.get('title') or 'no title'}): {error}")
    return sightings, invalid


def _problem(code: str, source: str, email: Email, detail: str) -> dict[str, Any]:
    return {"code": code, "source": source, "message_id": email.message_id, "detail": detail}


def _for_agent(email: Email, source: str | None, reason: str) -> dict[str, Any]:
    return {
        "message_id": email.message_id, "from": email.sender, "subject": email.subject,
        "date": email.date, "source": source, "reason": reason,
        "text": readable_text(email.html),
    }


def _raise_for_status(status: int, body: Any, label: str) -> None:
    if status == 200:
        return
    message = (body or {}).get("error", f"HTTP {status}") if isinstance(body, dict) else status
    if status == 404:
        raise ToolError("E003", f"Gmail has no label '{label}' (alerts.inbox_label in "
                        "3-settings/sources.md).", param="alerts.inbox_label",
                        hint="Do not retry. The Candidate must create the label in Gmail "
                             "or fix inbox_label in 3-settings/sources.md.")
    if status in (401, 403):
        raise ToolError("E102", f"Gmail refused access: {message}",
                        hint="Do not retry. The Candidate must renew the Gmail app password in .env.")
    raise ToolError("E101", f"Gmail could not be read: {message}",
                    hint="Retry after the wait; Gmail is down, not the request.")


def _escalate(problems: list[dict[str, Any]], data: dict[str, Any]) -> None:
    for code, hint in (
        ("E105", "A parser needs updating: report it. Meanwhile read the `unparsed` emails, "
                 "extract their Sightings and pass them to add_sightings."),
        ("E104", "Report the silent source to the Candidate; check its alert still exists. "
                 "Then carry on with the `unparsed` emails, if any."),
        ("E201", "A parser read a Sighting it could not normalise; its valid Sightings are "
                 "saved. Read the `unparsed` email and send all its Sightings to add_sightings."),
    ):
        found = [problem for problem in problems if problem["code"] == code]
        if found:
            detail = "; ".join(problem["detail"] for problem in found)
            raise ToolError(code, detail, hint=hint, data=data)


def _parser() -> argparse.ArgumentParser:
    parser = argument_parser("fetch_alerts", __doc__)
    add_days_argument(parser)
    return parser


TOOL = Tool(name="fetch_alerts", stage="sourcing", parser=_parser(), handler=fetch)


def main() -> None:
    sys.exit(TOOL.main())


if __name__ == "__main__":
    main()
