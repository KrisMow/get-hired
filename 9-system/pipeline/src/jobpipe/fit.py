"""Fit per requirement: how much of what a Posting asks the Candidate's CV facts cover.

Code trims the Posting's text of boilerplate (about-us and benefits sections, and
benefits lines) and splits the rest into requirement lines: every bullet, plus the
sentences that carry a requirement marker in French or English, at most
MAX_LINES. A number of years is cut from a line: the too-senior check judges years
in code, so Jev is never asked to compare one.

Per line, questions join the Posting's one bundled Jev call:

- `req_<n>_kind`, a choice asked once per Posting: must-have, nice-to-have, or not a
  requirement at all (a duty, a perk, the company);
- `<slug>__req_<n>_met`, a yes/no asked for each judging Profile: do the CV facts in
  `candidate.<slug>.evidence` meet it?

`candidate.<slug>.evidence` is that Profile's anonymised CV facts (cv_facts--<lang>.md,
written by anonymise_cv), honest gaps included, without any fact about the
Candidate's own age or health.

From the answers code computes, per Profile, each line weighted by the probability of
its kind:

- `must_cov`: the share of must-haves met, sum(P(must) * P(met)) / sum(P(must));
- `nice_cov`: the same for nice-to-haves;
- `hard_miss`: the lines that are clearly must-haves (P(must) >= CLEAR) and clearly
  not met (P(met) <= 1 - CLEAR).

A coverage is None when the lines hold less than MIN_WEIGHT of that kind (less
than half a line's worth): there is nothing to cover.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Iterable

from jobpipe import questions as ask
from jobpipe.adapters.jev import Answer, ChoiceAnswer, JevFailed, NoulAnswer
from jobpipe.questions import Question
from jobpipe.years import without_durations

MAX_LINES = 20
MAX_LINE_LENGTH = 300
CLEAR = 0.7
MIN_WEIGHT = 0.5

KINDS = {
    "must_have": "Something the employer presents as needed to get the job: required, "
                 "mandatory, expected of whoever gets the job.",
    "nice_to_have": "A plus, a bonus or a preferred qualification: welcome, but the "
                    "employer does not require it.",
    "not_a_requirement": "Not something asked of the person hired: a duty of the job, a perk, "
                         "or a description of the company or the team.",
}

_BULLET = re.compile(r"^\s*(?:[-*+•·▪◦‣✓✔➢►>–—]|\d+[.)])\s+(.*\S)\s*$")
_HEADING = re.compile(r"^\s*#{1,6}\s+(.*?)\s*$")
_SENTENCE_END = re.compile(r"(?<=[.!?;])\s+")
_WORD = re.compile(r"[^\W\d_]{2,}")

# A section whose header names one of these is boilerplate, up to the next header.
_BOILERPLATE_HEADER = re.compile(
    r"qui sommes[- ]nous|à propos|a propos|about us|about the company|who we are"
    r"|notre (?:entreprise|société|histoire|équipe|mission)|l['’]entreprise|la société"
    r"|nos valeurs|our (?:company|story|values|mission)"
    r"|avantages|ce que nous (?:vous )?(?:offrons|proposons)|nous (?:vous )?(?:offrons|proposons)"
    r"|pourquoi nous rejoindre|why (?:join|work)|benefits|perks|what we offer"
    r"|rémunération|remuneration|salaire|package",
    re.IGNORECASE,
)
# A line naming a benefit is never a requirement, wherever it sits.
_BENEFIT = re.compile(
    r"tickets? restaurants?|titres?[- ]restaurants?|mutuelle|\brtt\b|intéressement"
    r"|participation aux bénéfices|comité d['’]entreprise|\bcse\b|\bprimes?\b|chèques? vacances"
    r"|meal vouchers?|health insurance|paid time off|stock options|\bbonus(?:es)? annual"
    r"|annual bonus|salaire|salary|rémunération",
    re.IGNORECASE,
)
# A sentence (not a bullet) is a requirement line only when it holds one of these.
_MARKER = re.compile(
    r"requis|exigée?s?|indispensable|impérati|obligatoire|maîtris|maitris|expérience"
    r"|connaissances?|compétences?|vous (?:avez|êtes|possédez|disposez|justifiez|maîtrisez)"
    r"|diplôm|titulaire|bac\s*\+|permis|souhaitée?s?|appréciée?s?|un atout|un plus|idéalement"
    r"|aisance|capacité à|\bmust\b|required|requirements?|you (?:have|are|will have)"
    r"|experience|knowledge|proficien|familiar|skills?|degree|ability to|able to"
    r"|nice to have|a plus|bonus|preferred|ideally|fluent",
    re.IGNORECASE,
)
# A CV fact about the Candidate's own age or health is never sent to Jev. Only
# wording about the person counts: a project for a health insurer or a clinic stays.
_OWN_AGE_OR_HEALTH = re.compile(
    r"\bnée?\s+(?:le|en)\b|\bborn\b|date de naissance|date of birth|\bâgée?\s+de\b"
    r"|\byears old\b|\baged\s+\d|\bmon âge\b|\bmy age\b"
    r"|\bma santé\b|état de santé|\bmy health\b|health (?:condition|issue|problem)s?"
    r"|medical (?:condition|leave)|handicap|disabilit|\bdisabled\b|\brqth\b"
    r"|(?:arrêt|congé) (?:de )?maladie|maladie chronique|chronic (?:illness|condition|pain)"
    r"|\billness\b|sick leave|thérapeutique|burn[- ]?out|enceinte|grossesse|pregnan"
    r"|arrêt de travail",
    re.IGNORECASE,
)
# A CV section with one of these headings is about the Candidate's own age or health.
_OWN_AGE_OR_HEALTH_SECTION = re.compile(
    r"\s*(?:santé|health|âge|age|medical|médical|état de santé|date de naissance"
    r"|date of birth)\s*",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Fit:
    must_cov: float | None
    hard_miss: int
    nice_cov: float | None


def requirement_lines(text: str) -> list[str]:
    """The requirement lines of a Posting's text, in reading order, at most MAX_LINES."""
    lines: list[str] = []
    for line in _kept_lines(text):
        for candidate in _candidates(line):
            candidate = _without_years(candidate)[:MAX_LINE_LENGTH].strip()
            if len(_WORD.findall(candidate)) >= 2 and candidate not in lines:
                lines.append(candidate)
    return lines[:MAX_LINES]


def trimmed(text: str) -> str:
    """The Posting's text without its boilerplate sections and benefits lines: what
    Jev reads of the ad. Section headers outside boilerplate are kept."""
    kept: list[str] = []
    skipping = False
    for line in text.splitlines():
        header = _header(line)
        if header is not None:
            skipping = bool(_BOILERPLATE_HEADER.search(header))
            if not skipping:
                kept.append(line)
        elif not (skipping or _BENEFIT.search(line)):
            kept.append(line)
    return "\n".join(kept).strip()


def _kept_lines(text: str) -> Iterable[str]:
    """The text's lines outside boilerplate sections, without benefits lines."""
    skipping = False
    for line in text.splitlines():
        header = _header(line)
        if header is not None:
            skipping = bool(_BOILERPLATE_HEADER.search(header))
            continue
        if skipping or _BENEFIT.search(line):
            continue
        yield line


def _header(line: str) -> str | None:
    """A section header's text: a Markdown heading, or a short line ending with ':' or
    '?' that is not a bullet. None for any other line."""
    heading = _HEADING.match(line)
    if heading:
        return heading.group(1)
    stripped = line.strip()
    if (stripped and not _BULLET.match(line) and len(stripped.split()) <= 8
            and (stripped[-1] == ":" or (stripped[-1] == "?" and not _MARKER.search(stripped)))):
        return stripped
    return None


def _candidates(line: str) -> list[str]:
    bullet = _BULLET.match(line)
    if bullet:
        return [bullet.group(1)]
    return [sentence for sentence in _SENTENCE_END.split(line.strip())
            if _MARKER.search(sentence)]


def _without_years(line: str) -> str:
    cut = without_durations(line)
    return cut[:1].upper() + cut[1:] if cut and line[:1].isupper() else cut


def evidence(facts: Iterable[dict[str, Any]]) -> list[str]:
    """What `candidate.<slug>.evidence` holds: each anonymised CV fact with the heading it sits
    under (so a gap reads as a gap), never one about age or health."""
    kept = []
    for fact in facts:
        section, text = str(fact.get("section") or ""), str(fact.get("text") or "").strip()
        if not text or about_own_age_or_health(fact):
            continue
        kept.append(f"{section}: {text}" if section else text)
    return kept


def about_own_age_or_health(fact: dict[str, Any]) -> bool:
    """Whether a CV fact is about the Candidate's own age or health: never sent to Jev."""
    section, text = str(fact.get("section") or ""), str(fact.get("text") or "")
    return bool(_OWN_AGE_OR_HEALTH_SECTION.fullmatch(section)
                or _OWN_AGE_OR_HEALTH.search(f"{section}\n{text}"))


def kind_questions(lines: list[str]) -> list[Question]:
    """What each requirement line is (must-have, nice-to-have, not a requirement),
    numbered from 1: asked once per Posting, whatever the number of Profiles."""
    return [ask.choice(f"req_{number}_kind",
                       f"In the ad in `posting.text`, how is this line used: «{line}»?",
                       KINDS, ask.INTERNAL)
            for number, line in enumerate(lines, start=1)]


def evidence_path(slug: str) -> str:
    """The state path of a Profile's CV facts: `candidate.<slug>.evidence`."""
    return f"candidate.{slug}.evidence"


def met_questions(lines: list[str], slug: str) -> list[Question]:
    """Whether a Profile's CV facts meet each requirement line, asked as
    `<slug>__req_<n>_met` against `candidate.<slug>.evidence`."""
    path = evidence_path(slug)
    return [ask.noul(f"{slug}__req_{number}_met",
                     f"Do the facts in `{path}` show that the candidate meets "
                     f"this requirement: «{line}»?", ask.INTERNAL,
                     true="A listed fact covers it directly, or a listed tool or "
                          "experience is clearly equivalent.",
                     false=f"No listed fact covers it, or `{path}` lists it as a gap.")
            for number, line in enumerate(lines, start=1)]


def measure(lines: list[str], answers: dict[str, Answer], slug: str) -> Fit | None:
    """A Profile's fit for the Posting from Jev's answers to `kind_questions(lines)` and
    `met_questions(lines, slug)`; None without lines."""
    if not lines:
        return None
    must: list[tuple[float, float]] = []
    nice: list[tuple[float, float]] = []
    for number in range(1, len(lines) + 1):
        kind, met = answers[f"req_{number}_kind"], answers[f"{slug}__req_{number}_met"]
        if not (isinstance(kind, ChoiceAnswer) and isinstance(met, NoulAnswer)):
            raise JevFailed(f"requirement {number} was not answered as asked")
        must.append((kind.probabilities.get("must_have", 0.0), met.p_yes))
        nice.append((kind.probabilities.get("nice_to_have", 0.0), met.p_yes))
    hard_miss = sum(1 for p_must, p_met in must if p_must >= CLEAR and p_met <= 1 - CLEAR)
    return Fit(_coverage(must), hard_miss, _coverage(nice))


def _coverage(lines: list[tuple[float, float]]) -> float | None:
    total = sum(weight for weight, _ in lines)
    if total < MIN_WEIGHT:
        return None
    return round(sum(weight * met for weight, met in lines) / total, 3)
