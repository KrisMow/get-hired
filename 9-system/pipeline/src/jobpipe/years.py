"""The years of experience an ad asks for, read in code from its text (French and English).

Jev only says whether the ad states a years-of-experience requirement; the number
is read here and compared to the search note's `max_years_required` by
jobpipe.scoring. A duration counts only when an experience word ("expérience",
"experience") sits in the same sentence near it, so "10 ans après la création de
l'agence" is not a requirement. A range ("3 à 5 ans", "3-5 years") asks for its
lower end, "5+ years" for 5, and months count as a share of a year. When the ad
names several durations, the largest one is the requirement.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

WORDS = {
    "un": 1, "une": 1, "deux": 2, "trois": 3, "quatre": 4, "cinq": 5, "six": 6,
    "sept": 7, "huit": 8, "neuf": 9, "dix": 10, "quinze": 15, "vingt": 20,
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "seven": 7,
    "eight": 8, "nine": 9, "ten": 10, "fifteen": 15, "twenty": 20,
}
_NUMBER = r"(\d+(?:[.,]\d+)?|" + "|".join(sorted(WORDS, key=len, reverse=True)) + r")"
_DURATION = re.compile(
    r"(?<![\w+])" + _NUMBER
    + r"(?:\s*(?:à|a|-|–|to|ou|or)\s*" + _NUMBER + r")?"
    + r"\s*\+?\s*(ans?\b(?:\(s\))?|années?|years?|yrs?|mois|months?)",
    re.IGNORECASE,
)
# A duration with what joins it to its sentence ("de 2 ans", "3+ years of"), to cut it.
_JOINED_DURATION = re.compile(
    r"(?:\b(?:d['’]au moins|au moins|de|minimum|min\.?|at least|of)\s+)?"
    + _DURATION.pattern + r"\+?(?:\s+(?:of\b|d['’]))?\s*",
    re.IGNORECASE,
)
_EXPERIENCE = re.compile(r"exp[ée]rience", re.IGNORECASE)
NEAR = 60  # characters around a duration in which an experience word must appear


def years_required(text: str) -> float | None:
    """The years of experience the ad asks for, or None when no duration near an
    experience word can be read."""
    found: list[float] = []
    for sentence in re.split(r"[.;!?\n]+", text):
        for match in _DURATION.finditer(sentence):
            around = sentence[max(0, match.start() - NEAR):match.end() + NEAR]
            if not _EXPERIENCE.search(around):
                continue
            value = _value(match.group(1))
            unit = match.group(3).casefold()
            found.append(value / 12 if unit.startswith(("mois", "month")) else value)
    return max(found) if found else None


def without_durations(text: str) -> str:
    """`text` with every duration cut out, so that no number of years reaches Jev."""
    return _JOINED_DURATION.sub("", text).strip()


def _value(number: str) -> float:
    word = number.casefold()
    return float(WORDS[word]) if word in WORDS else float(word.replace(",", "."))


@dataclass(frozen=True)
class Years:
    """What the too-senior check compares: the years the ad asks for (None when
    none can be read) against the search note's `max_years_required`."""
    required: float | None
    most: int
