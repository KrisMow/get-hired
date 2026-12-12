"""Full-text fetcher: every Posting with only a summary gets its full text.

For each Posting not archived and not yet `text_status: full` (or only the one
given with --posting-id), it fetches the Posting URL, reads a JSON-LD
`JobPosting` description first and the page's readable content second, and
writes the text into the Posting (`text_status: full`). Every fetched page is
saved under 9-system/data/raw/<day>/pages/.

Fetching is polite: one request at a time, a few seconds between two requests
to the same host, and no more requests to a host after its first 429 or 403.

After doing all the work it could, it lists every problem, one per Posting,
under `data.problems` (each with its code and next_step):
- E103 (wait) when the Posting's host answered 429, so it waits for a later run;
- E102 (give_up) when the host answered 403: it refuses us, so do not retry;
- E202 (wait) when the page could not be fetched;
- E403 (fix_request) when the text is still under 300 characters, so that
  Posting is held back (`text_status: held_back`) and must not be scored.
When every problem has the same code, the call reports that code. When they
differ, it reports E204 (exit 6, partial): continue, and act on each problem
by its own next_step, so no problem hides another.
"""

from __future__ import annotations

import argparse
import sys
from typing import Any

from jobpipe import clock
from jobpipe.adapters.web import Web
from jobpipe.errors import CODES, ToolError
from jobpipe.fulltext import MIN_TEXT_LENGTH, PoliteFetcher, extract, host_of
from jobpipe.identity import IdentityRedactor
from jobpipe.postings import PostingStore
from jobpipe.raw import save_raw
from jobpipe.state import State
from jobpipe.tool import Success, Tool, argument_parser
from jobpipe.vault import vault_root

RATE_LIMIT_RETRY_AFTER = 3600
UNREACHABLE_RETRY_AFTER = 300

# What each problem tells the agent: (hint, retry_after).
_RECOVERY: dict[str, tuple[str, int | None]] = {
    "E103": ("A host rate-limited us (429). Do not fetch from it again this run; its "
             "Postings keep their summary and are fetched on a later run.",
             RATE_LIMIT_RETRY_AFTER),
    "E102": ("A host refused access (403). Do not fetch from it again; its Postings keep "
             "their summary. Tell the Candidate if the host keeps refusing.", None),
    "E202": ("These pages could not be fetched; their Postings keep their summary. "
             "Run fetch_full_text again after the wait.", UNREACHABLE_RETRY_AFTER),
    "E403": ("These Postings are held back (text_status: held_back): do not score them. "
             "A later run fetches them again; leave them in Triage meanwhile.", None),
}
_PARTIAL_HINT = ("Postings failed in different ways. Continue, and act on each entry of "
                 "data.problems by its own next_step.")


def fetch(args: argparse.Namespace) -> Success:
    vault = vault_root()
    moment = clock.now()
    now, today = clock.iso(moment), moment.date()
    redact = IdentityRedactor.for_vault(vault)
    fetcher = PoliteFetcher.for_run(Web().page)

    outcome: dict[str, list[str]] = {
        "filled": [], "held_back": [], "failed": [], "waiting": [], "refused": [],
    }
    problems: list[dict[str, Any]] = []
    requests: dict[str, int] = {}
    with State(vault) as state:
        store = PostingStore(vault, state, now, redact)
        waiting = store.awaiting_text()
        if args.posting_id:
            waiting = [(pid, url) for pid, url in waiting if pid == args.posting_id]
            if not waiting:
                raise ToolError("E002", f"No Posting {args.posting_id} is waiting for its text.",
                                param="posting_id",
                                hint="Pass the id of a Posting that is not archived and has "
                                     "no full text yet, or leave --posting-id out.")
        for pid, url in waiting:
            host = host_of(url)
            fetched = fetcher.fetch(url)
            response = fetched.response
            if response is not None:
                requests[host] = requests.get(host, 0) + 1
                page = redact(response.body if isinstance(response.body, str) else "")
                save_raw(vault, today, "pages", url,
                         {"url": url, "status": response.status, "fetched_at": now,
                          "html": page})
            if fetched.blocked:
                status = fetcher.blocked[host]
                code = "E102" if status == 403 else "E103"
                outcome["refused" if code == "E102" else "waiting"].append(pid)
                asked = "" if response is not None else " earlier"
                problems.append(_problem(code, pid, url, f"{host} answered HTTP {status}"
                                         f"{asked}; no more requests to it this run"))
            elif response is None or response.status != 200:
                outcome["failed"].append(pid)
                status_text = response.status if response else None
                problems.append(_problem("E202", pid, url, f"{host} answered HTTP "
                                         f"{status_text or 'nothing (unreachable)'}"))
            else:
                found = extract(page)
                if len(found.text) >= MIN_TEXT_LENGTH:
                    store.fill_text(pid, found.text, found.method)
                    outcome["filled"].append(pid)
                else:
                    detail = (f"E403: text is {len(found.text)} chars; at least "
                              f"{MIN_TEXT_LENGTH} are needed")
                    store.hold_back(pid, detail)
                    outcome["held_back"].append(pid)
                    problems.append(_problem("E403", pid, url, detail))
        store.check()

    data = {
        "postings": outcome,
        "hosts": {host: {"requests": count, "blocked_by": fetcher.blocked.get(host)}
                  for host, count in requests.items()},
        "problems": problems,
    }
    _report(problems, data)
    return Success(
        data=data,
        checks=["sequential_per_host", "min_length", "postings_follow_schema",
                "no_personal_details"],
        posting_id=args.posting_id,
    )




def _problem(code: str, pid: str, url: str, detail: str) -> dict[str, Any]:
    return {"code": code, "next_step": CODES[code].next_step, "posting_id": pid,
            "url": url, "detail": detail, "hint": _RECOVERY[code][0]}


def _report(problems: list[dict[str, Any]], data: dict[str, Any]) -> None:
    """Raise for the problems, if any: their one code, or E204 when they differ."""
    if not problems:
        return
    codes = sorted({problem["code"] for problem in problems})
    detail = "; ".join(f"{problem['posting_id']}: {problem['code']} {problem['detail']}"
                       if len(codes) > 1 else f"{problem['posting_id']}: {problem['detail']}"
                       for problem in problems)
    if len(codes) > 1:
        raise ToolError("E204", detail, hint=_PARTIAL_HINT, data=data)
    hint, retry_after = _RECOVERY[codes[0]]
    raise ToolError(codes[0], detail, hint=hint, retry_after=retry_after, data=data)


def _parser() -> argparse.ArgumentParser:
    parser = argument_parser("fetch_full_text", __doc__)
    parser.add_argument("--posting-id", help="fetch only this Posting")
    return parser


TOOL = Tool(name="fetch_full_text", stage="normalise", parser=_parser(), handler=fetch)


def main() -> None:
    sys.exit(TOOL.main())


if __name__ == "__main__":
    main()
