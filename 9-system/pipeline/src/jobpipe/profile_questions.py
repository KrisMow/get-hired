"""A Profile's own Jev questions (ADR 0004), declared in 2-profiles/<slug>/jev-questions.md.

The note's frontmatter holds `questions:`, a list of question definitions in the shape
every Jev question has (jobpipe.questions) plus `version`:

    questions:
      - id: workshop_only          # snake_case, unique in the note; never sent to Jev
        type: noul                 # noul | choice | score
        instructions: Is the job in `posting.title` and `posting.text` done in a workshop?
        criteria: {true: <situation>, false: <situation>}   # choice: option -> description;
                                                           # score: levels, worst first
        use: flag                  # flag | {gate: <failing answer>} | {weight: <w>}
        version: 1                 # raise it when the wording changes

A question is asked, in the Posting's one bundled call and under the id
`<slug>__<id>`, only when its Profile scores the Posting. A `flag` question's answer
is recorded under the Profile's entry in the Posting's `profiles` (`flags`, with the
version) and shown in Triage; it never changes a route. The note is optional: no
note, no questions of its own.

Promotion (spec stories 42-43): a question starts as `flag`. Once the probe tool
(jobpipe.tools.probe_questions) has written a probe report for its current version
(layout.probe_report_note), it may become:

- `use: {gate: true|false}`, a yes/no question only: a Gate of that Profile, failing
  on that answer (`gate: false` fails a Posting Jev says "no" about), judged with the
  Profile's Gate thresholds like the shared Gates; it archives under its own id;
- `use: {weight: <number above 0>}`, a score question only: a term of the Profile's
  weighted score (its normalised position), with that weight.

A promoted question whose current version has no probe report is refused
(`not_probed`), and so is one whose wording (type, instructions, criteria) differs
from what its report probed (`wording_changed`): reword it, raise its version, and
probe again. The probe tool itself loads the questions without that check
(`probed=False`), so a bumped question can be probed.

Every question is checked when the Profiles load, against the rules the shared
questions follow; a broken one stops the tool with E003, its `data` naming the
Profile, the question (`field` questions[<i>], `question` its id) and the `problem`:

- `bad_id` (also an id the shared questions or the score use, such as `vivier`),
  `duplicate_id`, `bad_type`, `no_version` (a whole number >= 1);
- `bad_use`: not `flag`, `{gate: true|false}` on a yes/no question or
  `{weight: <number>}` on a score question;
- `not_probed`, `wording_changed`: a promoted question without a probe report for its
  current version and wording (see above);
- `no_criteria`: a yes/no without both its true and false situations, a choice
  without two described options, a score without 2 to 10 levels;
- `no_state_path`: the instructions name no part of the Posting Jev reads, in
  backticks (`posting.title`, `posting.text`, ...);
- `asks_for_number`: it asks Jev for a number ("how many", "combien") or to compare
  one ("more than 5 years"): numbers are read and compared in code;
- `several_things`: more than one question mark, or two questions joined by
  "and" / "or" ("... in a workshop and does it pay overtime?").

These are wording checks, not a judge of meaning: they catch the usual slips.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from jobpipe import layout
from jobpipe.adapters.jev import Answer, ChoiceAnswer, NoulAnswer, ScoreAnswer
from jobpipe.errors import ToolError
from jobpipe.jev_ask import posting_state
from jobpipe.notes import read_note
from jobpipe.numbers import is_number
from jobpipe.questions import FLAG, Question, Use, gate, weight
from jobpipe.scoring import FIT_TERMS, questions as shared_questions

TYPES = ("noul", "choice", "score")
PROMOTED = ("gate", "weight")  # a `use` only a probed question may have
# Ids the Posting's own Gates and score terms already use (a Profile's Gate or weight
# is recorded beside them under its own id).
RESERVED = frozenset({q.id for q in shared_questions(ask_poster_type=True)}
                     | {"too_senior", "salary", *FIT_TERMS})
_ID = re.compile(r"^[a-z][a-z0-9]*(?:_[a-z0-9]+)*$")
_RESERVED_ID = re.compile(r"^req_\d+_(?:met|kind)$")  # fit per requirement (jobpipe.fit)
_STATE_PATH = re.compile(r"`posting\.(" + "|".join(posting_state({})) + r")`")
_ASKS_NUMBER = re.compile(
    r"\bhow (?:many|long|old)\b|\bnumber of\b|\bwhat (?:is the )?(?:amount|number|"
    r"percentage|salary)\b|\bcombien\b|\bnombre de\b|\bquel(?:le)?s? (?:est|sont) "
    r"(?:le|la|les) (?:nombre|montant|salaire)\b", re.IGNORECASE)
_COMPARES_NUMBER = re.compile(
    r"(?:\b(?:more|less|fewer|greater|higher|lower) than|\bat (?:least|most)|\bover|"
    r"\bunder|\babove|\bbelow|\bup to|\b(?:plus|moins) de|\bau (?:moins|plus)|"
    r"\bau-delà de|\bjusqu'à|[<>≤≥])\s*\d", re.IGNORECASE)
_JOINED = re.compile(
    r"\b(?:and|or|et|ou)\s+(?:does|do|is|are|has|have|can|will|would|should|"
    r"est-ce|est-il|est-elle|a-t-il|a-t-elle)\b", re.IGNORECASE)


@dataclass(frozen=True)
class ProfileQuestion:
    question: Question  # under its own id, as the note names it
    version: int

    def asked(self, slug: str) -> Question:
        """The question as sent in the bundled call, its id prefixed by the Profile slug."""
        q = self.question
        return Question(asked_id(slug, q.id), q.type, q.instructions, q.criteria, q.use)


def asked_id(slug: str, qid: str) -> str:
    return f"{slug}__{qid}"


def wording(question: Question) -> str:
    """A short fingerprint of what Jev is asked (type, instructions, criteria), which a
    probe report records: a promoted question must still ask what was probed."""
    asked = {"type": question.type, "instructions": question.instructions,
             "criteria": question.criteria}
    return hashlib.sha256(json.dumps(asked, ensure_ascii=False, sort_keys=True)
                          .encode("utf-8")).hexdigest()[:16]


def load_questions(vault: Path, slug: str, *, probed: bool = True) -> list[ProfileQuestion]:
    """A Profile's own questions, checked; none when it has no jev-questions.md.
    With `probed` false, a promoted question's probe report is not checked (the
    probe tool's own load)."""
    note = layout.jev_questions_note(slug)
    if not (vault / note).is_file():
        return []
    front, _ = read_note(vault / note)
    raws = front.get("questions")
    if raws is None:
        return []
    if not isinstance(raws, list):
        raise ToolError(
            "E003", f"Profile {slug}: {note} needs `questions` as a list of questions.",
            param=note, data={"profile": slug, "field": "questions"},
            hint=f"Ask the Candidate to fix {note}; do not edit it yourself.")
    loaded: list[ProfileQuestion] = []
    for index, raw in enumerate(raws):
        try:
            question = _question(raw, {pq.question.id for pq in loaded})
            if probed and question.question.use.kind in PROMOTED:
                _check_probed(vault, slug, question)
            loaded.append(question)
        except _Refused as refused:
            qid = raw.get("id") if isinstance(raw, dict) else None
            raise ToolError(
                "E003", f"Profile {slug}: question {qid} in {note} is refused "
                f"({refused.problem}): {refused.why}", param=note,
                data={"profile": slug, "field": f"questions[{index}]", "question": qid,
                      "problem": refused.problem},
                hint=f"Ask the Candidate to rewrite the question in {note}; do not edit "
                     "it yourself.") from None
    return loaded


def _check_probed(vault: Path, slug: str, pq: ProfileQuestion) -> None:
    q = pq.question
    report = layout.probe_report_note(slug, q.id, pq.version)
    if not (vault / report).is_file():
        raise _Refused("not_probed", f"`use: {q.use.kind}` needs a probe report for version "
                                     f"{pq.version} ({report}): run probe_questions first, "
                                     "or keep `use: flag`.")
    front, _ = read_note(vault / report)
    if front.get("wording") != wording(q):
        raise _Refused("wording_changed", f"the question was reworded after {report} probed "
                                          "it; raise its `version` and probe it again.")


class _Refused(Exception):
    def __init__(self, problem: str, why: str) -> None:
        super().__init__(problem)
        self.problem, self.why = problem, why


def _question(raw: Any, taken: set[str]) -> ProfileQuestion:
    if not isinstance(raw, dict):
        raise _Refused("bad_id", "each question is a set of fields starting with `id`.")
    qid, kind = raw.get("id"), raw.get("type")
    if (not isinstance(qid, str) or not _ID.match(qid) or _RESERVED_ID.match(qid)
            or qid in RESERVED):
        raise _Refused("bad_id", "`id` is lowercase words joined by `_` (such as "
                                 "`workshop_only`), not an id the shared questions or "
                                 "the score already use.")
    if qid in taken:
        raise _Refused("duplicate_id", "another question in the note has this `id`.")
    if kind not in TYPES:
        raise _Refused("bad_type", f"`type` is one of {', '.join(TYPES)}.")
    use = _use(kind, raw.get("use"))
    version = raw.get("version")
    if isinstance(version, bool) or not isinstance(version, int) or version < 1:
        raise _Refused("no_version", "`version` is a whole number from 1, raised whenever "
                                     "the wording changes.")
    criteria = _criteria(kind, raw.get("criteria"))
    instructions = raw.get("instructions")
    if not isinstance(instructions, str) or not _STATE_PATH.search(instructions):
        raise _Refused("no_state_path", "the instructions name the part of the Posting Jev "
                                        "reads, in backticks, such as `posting.text`.")
    texts = [instructions, *(criteria.values() if isinstance(criteria, dict) else criteria)]
    if _ASKS_NUMBER.search(instructions) or any(_COMPARES_NUMBER.search(t) for t in texts):
        raise _Refused("asks_for_number", "Jev is never asked for a number or to compare "
                                          "one; ask whether the ad states it, and let code "
                                          "read and compare the value.")
    if instructions.count("?") > 1 or _JOINED.search(instructions):
        raise _Refused("several_things", "a question asks one observable thing; split it "
                                         "into one question per thing.")
    return ProfileQuestion(Question(qid, kind, instructions.strip(), criteria, use), version)


def _use(kind: str, use: Any) -> Use:
    """`flag`; `{gate: true|false}` (a yes/no question, failing on that answer); or
    `{weight: <number above 0>}` (a score question)."""
    if use == "flag":
        return FLAG
    named, value = (next(iter(use.items())) if isinstance(use, dict) and len(use) == 1
                    else (use, None))
    if named == "gate" and kind == "noul" and isinstance(value, bool):
        return gate(fails_on=value)
    if (named == "weight" and kind == "score" and is_number(value)
            and not isinstance(value, bool) and value > 0):
        return weight(float(value))
    raise _Refused("bad_use", "`use` is `flag`, `{gate: true|false}` on a yes/no question "
                              "(the answer that fails it) or `{weight: <number>}` on a "
                              "score question, the last two once the question is probed.")


def _criteria(kind: str, criteria: Any) -> dict[str, str] | list[str]:
    def said(text: Any) -> bool:
        return isinstance(text, str) and bool(text.strip())

    if kind == "noul" and isinstance(criteria, dict):
        situations = {_key(key): text for key, text in criteria.items()}
        if set(situations) == {"true", "false"} and all(map(said, situations.values())):
            return situations
    if kind == "choice" and isinstance(criteria, dict) and len(criteria) >= 2:
        options = {str(name): text for name, text in criteria.items()}
        if all(map(said, options)) and all(map(said, options.values())):
            return options
    if kind == "score" and isinstance(criteria, list) and 2 <= len(criteria) <= 10:
        if all(map(said, criteria)):
            return list(criteria)
    raise _Refused("no_criteria", {
        "noul": "a yes/no question needs `criteria` with its `true` and `false` situations.",
        "choice": "a choice needs `criteria` naming at least two options, each described.",
        "score": "a score needs `criteria` listing 2 to 10 levels, worst first.",
    }[kind])


def _key(key: Any) -> str:
    """A criteria key as text: YAML reads an unquoted `true:` / `false:` as a bool."""
    return str(key).lower() if isinstance(key, bool) else str(key)


def promoted(questions: list[ProfileQuestion] | tuple[ProfileQuestion, ...]
             ) -> list[Question]:
    """A Profile's Gates and weighted questions, under their own ids, for routing."""
    return [pq.question for pq in questions if pq.question.use.kind in PROMOTED]


def flags(questions: list[ProfileQuestion], slug: str,
          answers: dict[str, Answer]) -> dict[str, dict[str, Any]]:
    """A Profile's `flags`: each flag question's answer, with the question's version.
    A yes/no answer is P(yes), a choice its top option, a score its normalised position."""
    return {pq.question.id: {"answer": _value(answers[asked_id(slug, pq.question.id)]),
                             "version": pq.version}
            for pq in questions if pq.question.use.kind == "flag"}


def flag_text(flags: Any) -> str | None:
    """A Profile's `flags` as the Posting shows them flat in Triage, such as
    `workshop_only 0.91 · main_material solid_wood`; None when there is none."""
    if not isinstance(flags, dict):
        return None
    shown = []
    for qid, flag in flags.items():
        answer = flag.get("answer") if isinstance(flag, dict) else None
        shown.append(f"{qid} {answer:.2f}" if isinstance(answer, (int, float))
                     else f"{qid} {answer}")
    return " · ".join(shown) or None


def _value(answer: Answer) -> float | str:
    if isinstance(answer, NoulAnswer):
        return round(answer.p_yes, 3)
    if isinstance(answer, ChoiceAnswer):
        return answer.top
    assert isinstance(answer, ScoreAnswer)
    return round(answer.position, 3)
