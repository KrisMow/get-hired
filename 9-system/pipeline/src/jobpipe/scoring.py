"""The Jev questions about one Posting, and the routing of Jev's answers, in code.

Gates are the questions whose `use` is `gate` (Training funnel, vivier, lead
role), judged before any score, plus the too-senior check: Jev only says whether
the ad states years of experience (`years_stated`); code reads the number
(jobpipe.years) and compares it to the search note's `max_years_required`, so Jev
never sees or compares a number. It is stored as Gate `too_senior`: an ad whose
years are within the limit passes; one above it fails when Jev is sure years are
stated and is otherwise unsure (never passed); one Jev says states years that
code cannot read is unsure. Distance is never asked: every source's search keeps
to the search note's `radius_km` through the platform's own distance setting.
Each Gate is stored as the probability that it passes (rounded for the note
only). A Gate fails when P(fail) reaches the scoring note's
`gate_thresholds.fail` (the Posting is archived with the Gate as its reason) and
passes when P(pass) reaches `gate_thresholds.pass`, both compared before any
rounding; anything in between is unsure and sends the Posting to Triage (the
tool reports it as E402: the Candidate decides there).

The score is the weighted mean of the Posting's fit terms and its salary term,
each stored under `score_answers`:

- `must_cov`, the share of the ad's must-haves the Candidate's CV facts meet
  (jobpipe.fit), weighed by `weights.must_cov` in the scoring note;
- the answer of any question whose `use` is `weight` (a Score, its normalised
  position), weighed by its own weight; none is asked today. Jev is never asked
  to count keywords or match a list of roles;
- the salary criterion, when the scoring note switches it on, worked out in
  code, never asked: the Posting's estimated net per month (the middle of its
  range) against `salary.target_net_monthly`, 1 at the target or above, 0 at 80 %
  of it or below, a straight line in between, weighed by `salary.weight`.

A term the Posting lacks is left out of the mean: no pay stated, no `must_cov`
(no requirement lines, no must-have among them, or no CV facts on file). Pay alone
is never a score: a Posting with no fit term (no `must_cov`, no `weight` answer)
gets no score and no priority, and waits in Triage once it passes its Gates. The
confidence is how sure Jev is of its least sure Gate, Poster type or `weight`
answer (|2p - 1| for a yes/no answer, TypeSafe's own confidence for a choice or a
score); it is recorded only and never routes. A Posting with HARD_MISS_CAP or more clear must-haves
missed (`hard_miss`) is never shortlisted: its route is capped at Triage.
An ESN Posting's priority is its score less the ESN
penalty; every other Poster type, Interim included, has priority = score.
When the Posting's Poster type is unknown, Jev picks one of the five Poster types
(each sent with its glossary meaning) and a companion yes/no question says
whether any of them fits; its pick is kept only when the top option's probability
and P(one fits) both reach `poster_type_min_probability`, else it stays unknown.
Only a Posting whose score reaches the shortlist line can be changed by its
Poster type (poster_type_decides); score_postings looks those few up in the
company register and settles them again with the register's Poster type.
Routing: an unsure Gate, or no score -> Triage; score under `archive` -> archived
(`low_score`, the score never carries the ESN penalty); priority at or over
`shortlist` -> shortlisted, unless `hard_miss` reaches HARD_MISS_CAP; anything
else -> Triage.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from jobpipe.adapters.jev import Answer, ChoiceAnswer, NoulAnswer, ScoreAnswer
from jobpipe import questions as ask
from jobpipe.questions import Question
from jobpipe.fit import Fit
from jobpipe.numbers import is_number
from jobpipe.settings import SalaryCriterion, Scoring
from jobpipe.years import Years

SALARY_FLOOR = 0.8  # share of the target at or below which the salary criterion is 0
HARD_MISS_CAP = 3  # this many clear must-haves missed and a Posting is never shortlisted
# The fit terms the scoring note's `weights` may name, besides `weight` questions.
FIT_TERMS = ("must_cov",)

POSTER_TYPES = ("direct", "esn", "cabinet", "interim", "training")
# Poster type -> what it means (GLOSSARY.md), sent to Jev as the option's description.
POSTER_TYPE_MEANINGS = {
    "direct": "The Poster is itself the Employer: the company that would employ the "
              "Candidate publishes its own job.",
    "esn": "An ESN (IT services company) that employs the Candidate and places them with "
           "its own clients.",
    "cabinet": "A recruitment firm recruiting on behalf of a hidden or named Employer; it "
               "would never employ the Candidate itself.",
    "interim": "A temporary-work agency that employs the Candidate on a temp contract.",
    "training": "A training organisation advertising training, RNCP, alternance "
                "or reconversion programmes as if they were jobs.",
}
# Route -> the Posting status it gives.
ROUTE_STATUS = {"archive": "archived", "triage": "to_triage", "draft": "shortlisted"}


def unknown_weights(scoring: Scoring, asked: list[Question]) -> list[str]:
    """The terms the scoring note weighs that are neither a fit term nor a `weight`
    question asked (such as a question fit per requirement replaced)."""
    known = set(FIT_TERMS) | {q.id for q in asked if q.use.kind == "weight"}
    return sorted(set(scoring.weights) - known)


def questions(ask_poster_type: bool) -> list[Question]:
    asked: list[Question] = [
        ask.noul("training_funnel",
                 "Does the posting in `posting.title` and `posting.text` recruit students for "
                 "a training programme?", ask.gate(fails_on=True),
                 true="The ad enrols learners in a course, diploma, RNCP certification, "
                      "alternance programme or career-change bootcamp run by the publisher: "
                      "the person who answers it would be a trainee or student first, and any job "
                      "comes after or through the training.",
                 false="The ad hires someone to do the work it describes, under an "
                       "employment, fixed-term or temp contract, even when it mentions "
                       "on-the-job training or onboarding."),
        ask.noul("vivier",
                 "Is the posting in `posting.title` and `posting.text` a call for CVs that "
                 "names no specific opening?", ask.gate(fails_on=True),
                 true="The ad collects CVs for future needs (vivier, candidature "
                      "spontanée, talent pool, \"we recruit all year round\"): it describes "
                      "the company or a broad field but no single post with its own duties "
                      "to fill now.",
                 false="The ad describes one specific post to fill: a job title with its "
                       "own duties, usually with a place, a contract type and a start."),
        ask.noul("years_stated",
                 "Does the posting in `posting.title` and `posting.text` state how many "
                 "years of experience the person hired must have?", ask.INTERNAL,
                 true="The ad gives a duration of experience it expects from the "
                      "person hired, as a figure or in words: a number of years or months, "
                      "a range of years, or a minimum such as \"at least\" a number of "
                      "years.",
                 false="The ad gives no duration of experience: it asks for none, or "
                       "only for \"some\", \"solid\" or \"a first\" experience, or the "
                       "only durations it names are about something else, such as the "
                       "company's age or the contract's length."),
        ask.noul("lead_role",
                 "Is the job in `posting.title` and `posting.text` a leadership role (lead, "
                 "architect, manager)?",
                 ask.gate(fails_on=True),
                 true="The job is a lead, architect or manager role: tech lead, lead "
                      "developer, team leader, solution or software architect, head of, "
                      "manager or director, where the main duty is to lead a team, own "
                      "the architecture or manage people or a department.",
                 false="The job is an individual contributor role: the person hired does "
                       "the hands-on work themselves, even when they work with others, "
                       "mentor a junior now and then or take part in design choices."),
    ]
    if ask_poster_type:
        asked += [
            ask.choice("poster_type", "Which kind of organisation published this job "
                                      "(`posting.poster` and `posting.text`)?",
                       {name: POSTER_TYPE_MEANINGS[name] for name in POSTER_TYPES},
                       ask.INTERNAL),
            ask.noul("poster_type_fits", "Does one of these describe who published this job "
                                         "(`posting.poster` and `posting.text`): the "
                                         "employer itself, an ESN, a recruitment firm, a "
                                         "temporary-work agency, or a training organisation?", ask.INTERNAL,
                     true="The ad shows who published it, and that publisher is the "
                          "employer itself, an IT services company placing staff with its "
                          "clients, a recruitment firm, a temporary-work agency or a training "
                          "organisation.",
                     false="The ad does not show who published it, or the publisher is "
                           "something else, such as a job board, a public body relaying "
                           "the job or a franchise network."),
        ]
    return asked


@dataclass
class Routed:
    route: str  # archive | triage | draft
    archive_reason: str | None
    gates: dict[str, float]
    score_answers: dict[str, float] = field(default_factory=dict)
    score: float | None = None
    confidence: float | None = None
    priority: float | None = None
    poster_type: str | None = None  # Jev's choice, when it was asked and sure
    unsure_gates: list[str] = field(default_factory=list)  # sent to Triage for them
    hard_miss: int = 0  # clear must-haves missed (jobpipe.fit)

    @property
    def status(self) -> str:
        return ROUTE_STATUS[self.route]


def salary_fit(front: dict[str, Any], criterion: SalaryCriterion | None) -> float | None:
    """The salary criterion for a Posting, from its salary fields; None when the
    criterion is off or the Posting states no pay figure."""
    figures = [value for value in (front.get("salary_net_min"), front.get("salary_net_max"))
               if is_number(value)]
    if criterion is None or not figures:
        return None
    ratio = (sum(figures) / len(figures)) / criterion.target_net_monthly
    return round(min(1.0, max(0.0, (ratio - SALARY_FLOOR) / (1 - SALARY_FLOOR))), 3)


def route(
    asked: list[Question], answers: dict[str, Answer], scoring: Scoring, poster_type: str,
    salary: float | None = None, years: Years | None = None, fit: Fit | None = None,
) -> Routed:
    """`answers` are Jev's as the adapter reads them (every asked question answered).
    `salary` is the Posting's salary criterion (salary_fit), None to leave it out.
    `years` is what the too-senior check compares (the years read from the ad).
    `fit` is the Posting's fit per requirement (jobpipe.fit), None without one."""
    judged: dict[str, _Gate] = {}  # Gate -> its chances, unrounded
    answered: dict[str, tuple[float, float]] = {}  # `weight` question -> weight, position
    sure: list[float] = []  # how sure Jev is of each Gate, Poster type and `weight` answer
    chosen: str | None = None
    for question in asked:
        answer = answers[question.id]
        fails = question.p_fail(answer) if question.use.kind == "gate" else None
        if fails is not None:
            judged[question.id] = _Gate(fails, 1 - fails)
            sure.append(abs(2 * fails - 1))
        elif question.id == "years_stated" and isinstance(answer, NoulAnswer):
            judged["too_senior"] = _too_senior(answer.p_yes, years)
            sure.append(abs(2 * answer.p_yes - 1))
        elif question.id == "poster_type" and isinstance(answer, ChoiceAnswer):
            chosen = answer.top if (answer.probabilities[answer.top]
                                    >= scoring.poster_type_min_probability) else None
            sure.append(answer.confidence)
        elif question.use.kind == "weight" and isinstance(answer, ScoreAnswer):
            answered[question.id] = (question.use.weight, answer.position)
            sure.append(answer.confidence)
    confidence = round(min(sure), 3) if sure else None

    fits = answers.get("poster_type_fits")
    if not (isinstance(fits, NoulAnswer) and fits.p_yes >= scoring.poster_type_min_probability):
        chosen = None  # none of the options fits: the Poster type stays unknown
    poster = chosen or poster_type
    gates = {gate: round(chances.stored, 3) for gate, chances in judged.items()}
    failed = [gate for gate, chances in judged.items() if chances.fail >= scoring.gate_fail]
    if failed:
        return Routed("archive", failed[0], gates, confidence=confidence, poster_type=chosen)
    unsure = [gate for gate, chances in judged.items() if chances.passes < scoring.gate_pass]

    values = dict(answered)
    if fit is not None and fit.must_cov is not None:
        values["must_cov"] = (scoring.weights.get("must_cov", 0.0), fit.must_cov)
    fit_total = sum(weight for weight, _ in values.values())
    if salary is not None and scoring.salary is not None:
        values["salary"] = (scoring.salary.weight, salary)
    total = sum(weight for weight, _ in values.values())
    score = (round(sum(weight * value for weight, value in values.values()) / total, 3)
             if fit_total else None)  # pay alone is never a score
    routed = Routed("triage", None, gates,
                    {qid: value for qid, (_, value) in values.items()},
                    score, confidence, None, chosen, unsure,
                    fit.hard_miss if fit is not None else 0)
    return settle(routed, scoring, poster)


@dataclass(frozen=True)
class _Gate:
    """A Gate's chances from Jev's answer: P(fail) and P(pass). They sum to 1, except
    for the too-senior check, which code can stop from failing or from passing."""
    fail: float
    passes: float

    @property
    def stored(self) -> float:
        """What the Posting records: the probability that the Gate passes."""
        return 1 - self.fail if self.fail else self.passes


def _too_senior(p_stated: float, years: Years | None) -> _Gate:
    """The too-senior check's chances. Jev only says whether the ad states years
    (`p_stated`); code read the number.

    - A number within `max_years_required` passes.
    - A number above it fails when Jev is sure the ad states years, and is otherwise
      unsure (Triage): code and Jev disagree, so the Candidate decides. It never passes.
    - No number read: the check never fails. It passes when Jev is sure the ad states
      none, and is unsure when Jev says years are stated but code cannot read them."""
    required = years.required if years else None
    if required is None or years is None:
        return _Gate(0.0, 1 - p_stated)
    if required <= years.most:
        return _Gate(0.0, 1.0)
    return _Gate(p_stated, 0.0)


def settle(routed: Routed, scoring: Scoring, poster_type: str) -> Routed:
    """Set a scored Posting's priority and route for `poster_type`, in place.

    Used once Jev has answered, and again when the register gives the Poster type
    of a Posting about to be shortlisted. Only the priority depends on the Poster
    type, so no question is asked again. A Posting without a score waits in Triage."""
    routed.route, routed.archive_reason = "triage", None
    score = routed.score
    if score is None:
        routed.priority = None
        return routed
    routed.priority = round(score - scoring.esn_penalty if poster_type == "esn" else score, 3)
    if routed.unsure_gates:
        return routed
    if score < scoring.archive:
        routed.route, routed.archive_reason = "archive", "low_score"
    elif routed.priority >= scoring.shortlist and routed.hard_miss < HARD_MISS_CAP:
        routed.route = "draft"
    return routed


ROUTE_RANK = {"archive": 0, "triage": 1, "draft": 2}  # shortlist > Triage > archive


def best(judged: dict[str, Routed]) -> str:
    """The Profile a Posting goes under: the best route (shortlist > Triage > archive),
    then the highest priority, then the highest score; the first slug on a tie."""
    def rank(slug: str) -> tuple[int, float, float]:
        routed = judged[slug]
        return (ROUTE_RANK[routed.route], _or_lowest(routed.priority), _or_lowest(routed.score))
    return max(sorted(judged), key=rank)


def other_profiles(judged: dict[str, Routed], chosen: str) -> str | None:
    """The other judging Profiles' scores in a short text, best first, such as
    `hybrid 0.62 · btp 0.41` (`–` for a Profile with no score); None when there is none."""
    return other_scores({slug: routed.score for slug, routed in judged.items()}, chosen)


def other_scores(scores: dict[str, float | None], chosen: str | None) -> str | None:
    """`other_profiles` from each judging Profile's score (see other_profiles)."""
    others = sorted((slug for slug in scores if slug != chosen),
                    key=lambda slug: (-_or_lowest(scores[slug]), slug))
    return " · ".join(f"{slug} {score:.2f}" if (score := scores[slug]) is not None
                      else f"{slug} –" for slug in others) or None


def _or_lowest(value: float | None) -> float:
    return value if value is not None else float("-inf")


def poster_type_decides(routed: Routed, scoring: Scoring) -> bool:
    """Whether the Poster type can change this Posting's route: it passed every Gate,
    misses fewer than HARD_MISS_CAP clear must-haves and its score reaches the
    shortlist line, so only the ESN penalty stands between it and the shortlist. The
    penalty only lowers priority, so a score under the line is never shortlisted,
    whatever the Poster type."""
    return (routed.score is not None and not routed.unsure_gates
            and routed.hard_miss < HARD_MISS_CAP and routed.score >= scoring.shortlist)
