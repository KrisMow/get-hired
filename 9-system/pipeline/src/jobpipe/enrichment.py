"""Looking a Poster up in the company register, and writing what was found on its Posting.

Used by enrich_company (one Posting, on request) and by score_postings, which
looks up only the few Postings about to be shortlisted, in one batch (see
docs/adr/0002-enrich-only-postings-about-to-be-shortlisted.md).

look_up() raises the register's outcomes as ToolErrors: E103 rate-limited, E101
down, E302 several companies bear the name, E301 none does. The enricher never
guesses: on any of them the Posting's company fields stay empty. Every register
response is saved under 9-system/data/raw/<day>/register/.
"""

from __future__ import annotations

import os
import time
from datetime import date
from pathlib import Path
from typing import Any, Callable

from jobpipe.adapters.register import CompanyRegister
from jobpipe.companies import Company, lookup, poster_type_for
from jobpipe.errors import ToolError
from jobpipe.notes import append_event
from jobpipe.raw import save_raw

COMPANY_FIELDS = ("company_siren", "naf_code", "company_size")
RATE_LIMIT_RETRY_AFTER = 60
OUTAGE_RETRY_AFTER = 300
# The register allows 7 requests a second; one a second keeps well clear of it.
REGISTER_GAP_S = 1.0


def look_up(vault: Path, day: date, poster: str, pid: str) -> Company:
    """The one company in the register named `poster`, or a ToolError saying why not."""
    response = CompanyRegister().search(poster)
    save_raw(vault, day, "register", poster,
             {"query": poster, "status": response.status, "body": response.body})
    if response.status == 429:
        raise ToolError("E103", "The company register rate-limited the lookup.",
                        hint="Retry after the wait.", retry_after=RATE_LIMIT_RETRY_AFTER)
    if response.status != 200:
        raise ToolError("E101", f"The company register answered HTTP {response.status}.",
                        hint="Retry after the wait; the register is down, not the request.",
                        retry_after=OUTAGE_RETRY_AFTER)
    found = lookup(poster, response.body)
    if len(found.matches) == 1:
        return found.matches[0]
    if found.matches:
        raise ToolError(
            "E302", f"{len(found.matches)} companies in the register are named {poster!r}.",
            hint="Do not guess. Ask the Candidate which SIREN is the Poster; the Posting's "
                 "company fields were left empty.",
            data={"posting_id": pid, "candidates": _listed(found.matches)},
        )
    raise ToolError(
        "E301", f"No company in the register is named {poster!r}.",
        hint="Continue without company fields; Jev decides the Poster type. The near names "
             "the register offered are in data.candidates.",
        data={"posting_id": pid, "candidates": _listed(found.candidates)},
    )


def apply(front: dict[str, Any], company: Company, now: str) -> str | None:
    """Write the company found on the Posting's frontmatter; set the Poster type when its
    NAF code decides one, and return that type (None: the NAF code decides nothing)."""
    rule = poster_type_for(company.naf_code)
    front["company_siren"] = company.siren
    front["naf_code"] = company.naf_code
    front["company_size"] = company.size
    if rule:
        front["poster_type"] = rule
    append_event(front, now, "enriched", f"{company.siren} {company.naf_code or 'no NAF'}")
    return rule


class PacedRegister:
    """Register lookups one at a time, REGISTER_GAP_S apart, none after a 429 or an outage.

    JOBPIPE_HOST_DELAY (seconds) overrides the gap for tests and replays."""

    def __init__(self, sleep: Callable[[float], None] = time.sleep,
                 clock: Callable[[], float] = time.monotonic) -> None:
        override = os.environ.get("JOBPIPE_HOST_DELAY")
        self._gap = REGISTER_GAP_S if override is None else float(override)
        self._sleep, self._clock = sleep, clock
        self._last: float | None = None
        self.stopped: ToolError | None = None  # the 429 or outage that ended the lookups

    def look_up(self, vault: Path, day: date, poster: str, pid: str) -> Company:
        if self.stopped is not None:
            raise self.stopped
        if self._last is not None:
            wait = self._last + self._gap - self._clock()
            if wait > 0:
                self._sleep(wait)
        try:
            return look_up(vault, day, poster, pid)
        except ToolError as error:
            if error.error.code in ("E101", "E103"):
                self.stopped = error
            raise
        finally:
            self._last = self._clock()


def _listed(companies: list[Company]) -> list[dict[str, Any]]:
    return [company.as_dict() for company in companies]
