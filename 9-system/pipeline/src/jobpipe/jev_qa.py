"""The Jev QA check on a Draft that passed the code QA check: generic copy code cannot see.

Yes/no questions, each with true/false criteria, about the anonymised Draft, the CV
facts and the Posting, nothing else:

  claims_backed      is every statement about the Candidate backed by a CV fact? (E505)
  claim_<n>          does claim n's own CV fact support it? (E505) The claim and the
                     text of the CV fact it cites sit side by side in state
                     `claims.claim_<n>`, so Jev compares them without any lookup.
  posting_detail     is it specific to this job: does it name a detail of the Posting? (E506)
  sendable_anywhere  is it generic: could it be sent unchanged to another company? (E506)
  flattery           does it praise the company in generic terms? (E504)

Each is a Draft QA check (`questions.check`), judged on Jev's probability that it fails:
  fail    P(fail) >= FAIL_AT: a qa.Finding with a hint for the rewrite, joining the code
          check's failures in the same loop and under the same rewrite cap;
  pass    P(pass) >= PASS_AT;
  unsure  anything in between: no rewrite, the Draft goes to Approval flagged for the
          Candidate.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from jobpipe import questions as ask
from jobpipe.adapters.jev import Answer, ChoiceAnswer, JevFailed, NoulAnswer, ScoreAnswer
from jobpipe.fit import about_own_age_or_health
from jobpipe.jev_ask import posting_state
from jobpipe.qa import Finding
from jobpipe.questions import Question

FAIL_AT = 0.7  # Jev at least this sure a check fails: the Draft is rewritten
PASS_AT = 0.7  # Jev at least this sure a check passes; in between, the Draft is flagged

CHECKS: tuple[Question, ...] = (
    ask.noul(
        "claims_backed",
        "Is every statement draft.text makes about the Candidate supported by one of the "
        "CV facts in cv_facts?",
        ask.check(fails_on=False),
        true="Each statement draft.text makes about the Candidate's experience, skills and "
             "results says only what one of the facts in cv_facts says. Placeholders such "
             "as {{FIRST_NAME}} are not statements.",
        false="At least one statement draft.text makes about the Candidate's experience, "
              "skills and results says something that no fact in cv_facts says."),
    ask.noul(
        "posting_detail",
        "Does draft.text name a specific detail taken from posting.text, other than the "
        "job title and the company name?",
        ask.check(fails_on=False),
        true="draft.text names at least one thing posting.text names, such as a task, a "
             "tool, a product, a team, a problem, that is neither posting.title nor "
             "posting.poster.",
        false="The only things draft.text takes from the Posting are its job title and "
              "its company name."),
    ask.noul(
        "sendable_anywhere",
        "Could draft.text be sent unchanged to another company hiring for a similar job, "
        "once the company name is swapped?",
        ask.check(fails_on=True),
        true="Every sentence of draft.text would still fit a similar job at another "
             "company once the company name is swapped.",
        false="At least one sentence of draft.text refers to something that only this "
              "Posting states."),
    ask.noul(
        "flattery",
        "Does draft.text praise the company in generic terms?",
        ask.check(fails_on=True),
        true="draft.text praises the company with words that would fit any company: its "
             "reputation, its values, its leadership, its innovation, being a great place "
             "to work.",
        false="draft.text holds no generic praise of the company; every reason it gives "
              "for applying comes from posting.text."),
)
# What each check means to the Candidate, for the flag on an unsure Draft.
CHECK_NAMES = {"claims_backed": "claims backed by the CV facts",
               "posting_detail": "specific to this job",
               "sendable_anywhere": "not generic",
               "flattery": "no generic flattery"}
# What a clear failure of each check tells the rewrite: E-code, rule, hint.
CHECK_FINDINGS: dict[str, tuple[str, str, str]] = {
    "claims_backed": (
        "E505", "jev_unbacked_statement",
        "The text says things about the Candidate that no CV fact supports. Keep only "
        "what the cited CV facts state; remove the rest or tie each one to a fact from "
        "cv_facts and list it in claims."),
    "posting_detail": (
        "E506", "jev_no_posting_detail",
        "The Draft names nothing specific to this Posting. Open on one concrete detail "
        "from the Posting's text (a task, tool, product or problem it names) and link it "
        "to a CV fact."),
    "sendable_anywhere": (
        "E506", "jev_sendable_anywhere",
        "The Draft could be sent unchanged to any company. Tie the hook and at least one "
        "claim to this Posting's own needs, and cut sentences that would fit any employer."),
    "flattery": (
        "E504", "jev_flattery",
        "The Draft flatters the company in generic terms. Replace the praise with a "
        "concrete reason taken from the Posting (what the team builds, the problem named)."),
}
ANSWER_TYPES = {"noul": NoulAnswer, "choice": ChoiceAnswer, "score": ScoreAnswer}


@dataclass
class Judged:
    """Jev's answers to the QA questions, judged."""
    fail_p: dict[str, float] = field(default_factory=dict)  # check id -> P(fail)
    findings: list[Finding] = field(default_factory=list)  # one per clearly failed check
    unsure: list[str] = field(default_factory=list)  # checks in the unsure band


def questions(claims: list[dict[str, Any]]) -> list[Question]:
    """The QA questions for a Draft with these claims."""
    return [*CHECKS, *(_claim_question(n) for n in range(1, len(claims) + 1))]


def _claim_question(n: int) -> Question:
    slot = f"claims.claim_{n}"
    return ask.noul(
        f"claim_{n}",
        f"Does the CV fact in {slot}.cv_fact support everything the claim in "
        f"{slot}.claim says?",
        ask.check(fails_on=False),
        true=f"Everything {slot}.claim says, {slot}.cv_fact also says; the claim adds no "
             "tool, number, result, scope beyond it.",
        false=f"{slot}.claim says something {slot}.cv_fact does not: a tool, a number, a "
              "result, a scope it never mentions.")


def state(
    text: str, subject: str | None, claims: list[dict[str, Any]],
    facts: dict[str, dict[str, Any]], posting: dict[str, Any],
) -> dict[str, Any]:
    """What Jev reads: only the anonymised Draft, each claim beside the text of the CV
    fact it cites, the CV facts' texts and the Posting. No CV fact id is sent, and no
    fact about the Candidate's own age or health (a claim citing one gets an empty
    fact, so Jev finds it unbacked)."""
    return {
        "draft": {"subject": subject, "text": text},
        "claims": {f"claim_{n}": {"claim": claim["claim"],
                                  "cv_fact": _fact_text(facts, claim["cv_fact_id"])}
                   for n, claim in enumerate(claims, start=1)},
        "cv_facts": [text for text in (_fact_text(facts, fid) for fid in facts) if text],
        "posting": posting_state(posting),
    }


def _fact_text(facts: dict[str, dict[str, Any]], fid: str) -> str:
    """A CV fact's text as Jev may read it: empty for one about the Candidate's own
    age or health (jobpipe.fit), which is never sent."""
    fact = facts.get(fid) or {}
    return "" if about_own_age_or_health(fact) else str(fact.get("text") or "")


def judge(
    asked: list[Question], answers: dict[str, Answer], claims: list[dict[str, Any]],
    facts: dict[str, dict[str, Any]],
) -> Judged:
    """Jev's answers (as the adapter reads them) as the probability each check fails, a
    Finding per clearly failed check, and the checks Jev is unsure about. JevFailed when
    an answer is missing or does not match the question asked."""
    judged = Judged()
    for question in asked:
        answer = answers.get(question.id)
        fails = (question.p_fail(answer) if answer is not None
                 and isinstance(answer, ANSWER_TYPES[question.type]) else None)
        if fails is None:
            raise JevFailed(f"Jev's answer to {question.id} does not match the "
                            f"{question.type} question asked: {answer!r}")
        judged.fail_p[question.id] = round(fails, 3)
        if fails >= FAIL_AT:
            judged.findings.append(_finding(question.id, claims, facts))
        elif 1 - fails < PASS_AT:
            judged.unsure.append(question.id)
    return judged


def check_name(qid: str) -> str:
    """A check as the Candidate reads it."""
    number = _claim_number(qid)
    if number is not None:
        return f"claim {number} backed by its CV fact"
    return CHECK_NAMES[qid]


def _claim_number(qid: str) -> int | None:
    """n for a claim_<n> check, None for any other."""
    return int(qid.removeprefix("claim_")) if qid.startswith("claim_") else None


def _finding(qid: str, claims: list[dict[str, Any]], facts: dict[str, dict[str, Any]]) -> Finding:
    number = _claim_number(qid)
    if number is not None:
        claim = claims[number - 1]
        return Finding(
            "E505", "jev_claim_not_backed",
            f"Claim «{claim['claim']}» goes beyond its CV fact {claim['cv_fact_id']} "
            f"(«{_fact_text(facts, claim['cv_fact_id'])}»). Reword it to say only what that "
            "fact says, or cite the CV fact that does; never add what no fact states.",
        )
    return Finding(*CHECK_FINDINGS[qid])
