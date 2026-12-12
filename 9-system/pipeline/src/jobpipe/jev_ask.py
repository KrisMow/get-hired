"""How every tool asks Jev: what of a Posting it may read, and the one call sequence.

`posting_state()` is the only map from a Posting note to what Jev reads of it
(state `posting`): its title, the Poster as shown, its location and contract text,
and its text trimmed of boilerplate (jobpipe.fit). Never a value from the profile
or the identity note.

`ask()` builds System One's request, scrubs it of identity values, refuses to send
it if one is still there, sends it, and saves the request and Jev's whole answer
under 9-system/data/raw/<day>/jev/ by the call's recording name.
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any, Sequence

from jobpipe.adapters.jev import Jev, Reply, request_body
from jobpipe.fit import trimmed
from jobpipe.identity import IdentityRedactor
from jobpipe.questions import Question
from jobpipe.raw import save_raw

JEV_RETRY_AFTER = 300  # seconds to wait after Jev errs (E401)


def posting_state(front: dict[str, Any]) -> dict[str, Any]:
    """What Jev reads of a Posting."""
    text = str(front.get("text") or "")
    return {
        "title": front.get("title"),
        "poster": front.get("company_raw"),
        "location": front.get("location_raw"),
        "contract": front.get("contract"),
        "text": trimmed(text) or text,
    }


def ask(
    vault: Path, day: date, jev: Jev, redact: IdentityRedactor, model: str, name: str,
    state: dict[str, Any], questions: Sequence[Question],
) -> Reply:
    """Ask `questions` about `state` in one call; `name` is its recording name."""
    request = redact.scrub(request_body(model, state, questions))
    leaked = redact.found_in(json.dumps(request, ensure_ascii=False))
    if leaked:  # the redactor removes them; this guards the guard
        raise RuntimeError(f"The Jev request {name} holds personal details: {leaked}")
    reply = jev.ask(name, request)
    save_raw(vault, day, "jev", name, reply.raw)
    return reply
