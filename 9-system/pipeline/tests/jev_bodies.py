"""Jev answers as TypeSafe's System One API returns them (POST /v1/systemone), for
recordings. Each helper builds one answer; `body` wraps them in a full response.

The shapes follow the OpenAPI spec: a Noul gives `noul` (P(yes)); a Choice gives the
top option `choice`, its `confidence` and `probabilities` per option; a Score gives
`score` (the probability-weighted level, 0 to levels-1), `confidence`, `legend` and
`probabilities` per level ("0", "1", ...). `usage` holds input and output tokens.
"""

from __future__ import annotations

import math

MODEL = "jev-1.14.0"
LEVELS = 5


def noul(p_yes: float) -> dict:
    return {"type": "noul", "noul": p_yes}


def choice(top: str, options: list[str] | tuple[str, ...], p: float = 0.9,
           confidence: float | None = None) -> dict:
    """`top` gets probability `p`, the other options share the rest."""
    others = [option for option in options if option != top]
    rest = round((1 - p) / len(others), 6) if others else 0.0
    probabilities = {option: (p if option == top else rest) for option in options}
    n = len(options)
    spread = (p - 1 / n) / (1 - 1 / n) if n > 1 else 1.0
    return {"type": "choice", "choice": top, "probabilities": probabilities,
            "confidence": round(spread if confidence is None else confidence, 6)}


def score(position: float, confidence: float = 0.9, levels: int = LEVELS) -> dict:
    """A Score answer whose normalised position (score / (levels-1)) is `position`:
    its probability sits on the two levels around it."""
    at = position * (levels - 1)
    low = min(math.floor(at), levels - 2)
    high_p = round(at - low, 6)
    probabilities = {str(level): 0.0 for level in range(levels)}
    probabilities[str(low)] = round(1 - high_p, 6)
    probabilities[str(low + 1)] = high_p
    return {"type": "score", "score": round(at, 6), "confidence": confidence,
            "legend": {str(level): f"level {level}" for level in range(levels)},
            "probabilities": probabilities}


def body(answers: dict[str, dict], input_tokens: int = 1200, model: str = MODEL) -> dict:
    return {"model": model, "answers": answers,
            "usage": {"input_tokens": input_tokens, "output_tokens": 12}}
