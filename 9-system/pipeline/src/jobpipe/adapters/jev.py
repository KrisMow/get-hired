"""Adapter for Jev (TypeSafe AI System One): one bundle of typed questions about one state.

The request is System One's own body (docs.typesafe.ai, HTTP API):
POST https://api.typesafe.ai/v1/systemone with a Bearer key and
{"model", "state", "questions": {<id>: {"type", "instructions", "criteria"?}}}, the
criteria as jobpipe.questions defines them (noul true/false situations, choice option ->
description, score ordered levels). `request_body()` builds it; jobpipe.jev_ask scrubs
it of personal details, then `Jev.ask()` sends it. The model is pinned in the scoring note.

Jev answers {"model", "answers": {<id>: ...}, "usage": {"input_tokens", "output_tokens"}}:
noul -> `noul` (P(yes)); choice -> `choice`, `confidence`, `probabilities`; score ->
`score` (probability-weighted level), `confidence`, `legend`, `probabilities`.
`Reply.answers()` reads them into NoulAnswer / ChoiceAnswer / ScoreAnswer and raises
JevFailed when the call failed or the body is not in that shape (a recording in any
other shape included): a failed call is an error, never a "no".

Cost: the API returns no money figure, only `usage.input_tokens` (output tokens are
free), so the cost is those tokens at PRICE_USD_PER_MILLION_INPUT_TOKENS, in euros.

JEV_API_URL (optional) overrides the endpoint; a bare host gets /v1/systemone appended.
503 when Jev cannot be reached. Each call has a recording name: a Posting's bundle
score-<posting-id>; a Draft's QA check qa-<posting-id>-<kind>-<attempt>; the "same
job?" check of two Postings same-job-<posting-id>-<posting-id> (ids sorted); the
France Travail card filter's requests france-travail-cards-<n>, numbered per run.
Recordings are jev/<name>.json; the raw copy jobpipe.jev_ask saves is
9-system/data/raw/<day>/jev/<name>-<hash>.json (jobpipe.raw.safe_name). Both hold
{"request": <body sent>, "status", "body"}.
"""

from __future__ import annotations

import json
import math
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Sequence, Union

from jobpipe.adapters import ExternalService, Response, send_json
from jobpipe.money import usd_to_eur
from jobpipe.numbers import is_number

if TYPE_CHECKING:
    from jobpipe.questions import Question

TIMEOUT_S = 30
DEFAULT_URL = "https://api.typesafe.ai/v1/systemone"
# docs.typesafe.ai/go/models: jev-1.13.0 and jev-1.14.0 both cost $42 per billion
# input tokens; output tokens are free.
PRICE_USD_PER_MILLION_INPUT_TOKENS = 0.042
_SUM_TOLERANCE = 0.02


class JevFailed(ValueError):
    """Jev's call failed or its answer is out of shape: never read as an answer."""


@dataclass(frozen=True)
class NoulAnswer:
    p_yes: float


@dataclass(frozen=True)
class ChoiceAnswer:
    top: str
    probabilities: dict[str, float]
    confidence: float


@dataclass(frozen=True)
class ScoreAnswer:
    probabilities: list[float]  # per level, worst first
    position: float  # the probability-weighted level / (levels - 1), 0 to 1
    confidence: float


Answer = Union[NoulAnswer, ChoiceAnswer, ScoreAnswer]


def endpoint(url: str | None) -> str:
    if not url:
        return DEFAULT_URL
    parts = urllib.parse.urlsplit(url.strip())
    if parts.path in ("", "/", "/v1", "/v1/"):
        return urllib.parse.urlunsplit(parts._replace(path="/v1/systemone"))
    return url.strip()


def request_body(model: str, state: Any, questions: Sequence[Question]) -> dict[str, Any]:
    """System One's request body for `questions` about `state`."""
    asked: dict[str, Any] = {}
    for q in questions:
        asked[q.id] = {"type": q.type, "instructions": q.instructions, "criteria": q.criteria}
    return {"model": model, "state": state, "questions": asked}


@dataclass(frozen=True)
class Reply:
    request: dict[str, Any]  # the body as sent
    status: int
    body: Any

    @property
    def raw(self) -> dict[str, Any]:
        """What to save under 9-system/data/raw: the request and Jev's whole answer."""
        return {"request": self.request, "status": self.status, "body": self.body}

    def answers(self) -> dict[str, Answer]:
        """Every asked question's answer; JevFailed when the call failed or any answer
        is missing or out of TypeSafe's shape."""
        if self.status != 200:
            raise JevFailed(f"Jev answered HTTP {self.status}")
        body = self.body if isinstance(self.body, dict) else {}
        answers = body.get("answers")
        if not isinstance(answers, dict) or not isinstance(body.get("usage"), dict):
            raise JevFailed("Jev's body is not a System One response "
                            "(no `answers` and `usage`)")
        return {qid: _read(qid, asked, answers.get(qid))
                for qid, asked in self.request["questions"].items()}

    @property
    def cost_eur(self) -> float:
        """What the call cost, from the input tokens Jev reports; 0 when it reports none."""
        usage = self.body.get("usage") if isinstance(self.body, dict) else None
        tokens = usage.get("input_tokens") if isinstance(usage, dict) else None
        if not is_number(tokens) or tokens < 0:
            return 0.0
        return usd_to_eur(float(tokens) * PRICE_USD_PER_MILLION_INPUT_TOKENS / 1_000_000)


def _read(qid: str, asked: dict[str, Any], answer: Any) -> Answer:
    kind = asked["type"]
    if not isinstance(answer, dict) or answer.get("type") != kind:
        raise JevFailed(f"Jev's answer to {qid} is not a System One {kind} answer: {answer!r}")
    if kind == "noul":
        return NoulAnswer(_probability(qid, "noul", answer.get("noul")))
    confidence = _probability(qid, "confidence", answer.get("confidence"))
    probabilities = answer.get("probabilities")
    if kind == "choice":
        options = list(asked["criteria"])
        top = answer.get("choice")
        if top not in options:
            raise JevFailed(f"Jev chose {top!r} for {qid}, not one of {options}")
        spread = _distribution(qid, probabilities, options)
        return ChoiceAnswer(str(top), dict(zip(options, spread)), confidence)
    levels = len(asked["criteria"])
    spread = _distribution(qid, probabilities, [str(level) for level in range(levels)])
    value = answer.get("score")
    if not is_number(value) or not 0 <= value <= levels - 1:
        raise JevFailed(f"Jev's score for {qid} is not a level from 0 to {levels - 1}")
    return ScoreAnswer(spread, round(float(value) / (levels - 1), 6), confidence)


def _distribution(qid: str, probabilities: Any, keys: list[str]) -> list[float]:
    if not isinstance(probabilities, dict) or set(probabilities) != set(keys):
        raise JevFailed(f"Jev's probabilities for {qid} do not cover {keys}")
    spread = [_probability(qid, f"probabilities[{key}]", probabilities[key]) for key in keys]
    if not math.isclose(sum(spread), 1.0, abs_tol=_SUM_TOLERANCE):
        raise JevFailed(f"Jev's probabilities for {qid} do not sum to 1")
    return spread


def _probability(qid: str, field: str, value: Any) -> float:
    if not is_number(value) or not 0 <= value <= 1:
        raise JevFailed(f"Jev's answer to {qid} has no {field} from 0 to 1")
    return float(value)


class Jev(ExternalService):
    name = "jev"

    def __init__(self, api_key: str | None, url: str | None) -> None:
        super().__init__(api_key)
        self.url = url
        self.spent_eur = 0.0  # what every call so far cost

    def ask(self, recording: str, body: dict[str, Any]) -> Reply:
        """Send one request body (from request_body(), scrubbed); `recording` names its
        recording: score-<posting-id>, qa-<name>, same-job-<a>-<b> or
        france-travail-cards-<n>."""
        response = self.call(recording, payload=body)
        reply = Reply(body, response.status, response.body)
        self.spent_eur += reply.cost_eur
        return reply

    def live(self, request: str, **params: Any) -> Response:
        if not self.api_key:
            return Response(503, {"error": "Jev is not configured"})
        http = urllib.request.Request(
            endpoint(self.url),
            data=json.dumps(params["payload"], ensure_ascii=False).encode("utf-8"),
            method="POST",
            headers={"Authorization": f"Bearer {self.api_key}",
                     "Content-Type": "application/json", "Accept": "application/json"},
        )
        return send_json(http, TIMEOUT_S, "Jev")
