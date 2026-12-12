"""One definition for every question the pipeline asks Jev (scoring, Draft QA, "same job?").

A Question has:

- `id`: the key Jev answers under; never shown to Jev as text;
- `type`: `noul` (P(yes)), `choice` (one of named options) or `score` (ordered levels);
- `instructions`: the question itself, naming the state path it reads;
- `criteria`, sent the way TypeSafe documents them:
    noul   -> {"true": <situation>, "false": <situation>};
    choice -> {<option name>: <description>};
    score  -> [<level>, ...], worst first;
- `use`: how its answer feeds the decision, read by code:
    gate(fails_on)  a Gate: the Posting is archived on that yes/no answer;
    check(fails_on) a Draft QA check: the Draft fails it on that yes/no answer;
    weight(w)       a term of the weighted score, with its weight;
    FLAG            shown only (a Profile's own question): never changes a route;
    INTERNAL        read by code (the Poster type, fit per requirement, "same job?").
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, Union

from jobpipe.adapters.jev import Answer, NoulAnswer

QuestionType = Literal["noul", "choice", "score"]
Criteria = Union[dict[str, str], list[str]]


@dataclass(frozen=True)
class Use:
    kind: Literal["gate", "check", "weight", "flag", "internal"]
    fails_on: bool | None = None  # gate, check: the yes/no answer that fails it
    weight: float = 0.0  # weight: its weight in the score


def gate(fails_on: bool) -> Use:
    return Use("gate", fails_on=fails_on)


def check(fails_on: bool) -> Use:
    return Use("check", fails_on=fails_on)


def weight(value: float) -> Use:
    return Use("weight", weight=value)


INTERNAL = Use("internal")
FLAG = Use("flag")


@dataclass(frozen=True)
class Question:
    id: str
    type: QuestionType
    instructions: str
    criteria: Criteria
    use: Use

    def __post_init__(self) -> None:
        if self.type == "noul" and not (isinstance(self.criteria, dict)
                                        and set(self.criteria) == {"true", "false"}):
            raise ValueError(f"{self.id}: a noul's criteria are its true and false situations")
        if self.type == "choice" and not (isinstance(self.criteria, dict) and self.criteria):
            raise ValueError(f"{self.id}: a choice needs option name -> description criteria")
        if self.type == "score" and not (isinstance(self.criteria, list)
                                         and 2 <= len(self.criteria) <= 10):
            raise ValueError(f"{self.id}: a score needs 2 to 10 ordered levels")
        if self.use.fails_on is not None and self.type != "noul":
            raise ValueError(f"{self.id}: only a yes/no question can fail a Gate or a check")

    def p_fail(self, answer: Answer) -> float | None:
        """The probability that this Gate or Draft QA check fails, from Jev's answer;
        None when it has no failing answer or the answer is not a yes/no one."""
        if self.use.fails_on is None or not isinstance(answer, NoulAnswer):
            return None
        return answer.p_yes if self.use.fails_on else 1 - answer.p_yes


def noul(qid: str, instructions: str, use: Use, *, true: str, false: str) -> Question:
    return Question(qid, "noul", instructions, {"true": true, "false": false}, use)


def choice(qid: str, instructions: str, options: dict[str, str], use: Use) -> Question:
    return Question(qid, "choice", instructions, dict(options), use)


def score(qid: str, instructions: str, levels: list[str], use: Use) -> Question:
    return Question(qid, "score", instructions, list(levels), use)
