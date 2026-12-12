"""The code QA check on a Draft: the AI-writing tells code can find for free.

The rules come from the application-voice skill's banned-phrases.yaml, the only
copy of the list: the skill self-checks against the same file. Each failure
carries its E-code and a hint specific enough for a rewrite:

  E502  leftover template text ({company}, [NOM], {{COMPANY}}); the placeholders
        the Send pack fills ({{FIRST_NAME}}, {{EMAIL}}…) are allowed
  E503  over the field's maxlength
  E504  a banned phrase (FR or EN), too many em dashes or exclamation marks
        (the subject counts for exclamation marks, not for its em dash), emoji
        in the text or subject, two sentences opening with the same word, or a
        Draft not in the requested language (a simple FR/EN word count)

A Draft never goes over its maxlength, whatever `hard_max` the list gives.
Warnings (`severity: warn` phrases, a form answer outside the list's
`target_fill_ratio` min to ideal_max of its maxlength) are passed on as hints
and never fail the check.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from jobpipe.sightings import language_counts

SKILL_DIR = ".agents/skills/application-voice"
BANNED_PHRASES = f"{SKILL_DIR}/banned-phrases.yaml"

LANGUAGES = {"fr": "French", "en": "English"}
# The other language must clearly dominate: a few loan words are not a failure.
MIN_OTHER_LANGUAGE_WORDS = 3

_PLACEHOLDER = re.compile(r"\{\{([A-Z_]+)\}\}")
_SENTENCE_BREAK = re.compile(r"(?<=[.!?…])\s+|\n+")
_FIRST_WORD = re.compile(r"[^\W\d_][\w'’-]*")
_EMOJI = re.compile("[\U0001F000-\U0001FAFF☀-➿️]")


class RulesError(ValueError):
    """banned-phrases.yaml is missing or not shaped as expected."""


@dataclass(frozen=True)
class Finding:
    code: str  # E-code for a failure, "" for a warning
    rule: str
    hint: str

    def as_dict(self) -> dict[str, str]:
        found = {"rule": self.rule, "hint": self.hint}
        return {"code": self.code, **found} if self.code else found


@dataclass
class Result:
    failures: list[Finding] = field(default_factory=list)
    warnings: list[Finding] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return not self.failures


@dataclass(frozen=True)
class _Phrase:
    pattern: re.Pattern[str]
    block: bool
    exception: re.Pattern[str] | None


class Rules:
    def __init__(self, data: Any) -> None:
        if not isinstance(data, dict) or not isinstance(data.get("structure"), dict):
            raise RulesError("needs a `structure` mapping")
        try:
            self._phrases = [
                _phrase(entry) for lang in ("fr", "en") for entry in data.get(lang) or []
            ]
            structure = data["structure"]
            self._em_dashes = int(structure["max_em_dashes"])
            short = structure["max_em_dashes_if_maxlength_under"]
            self._short_under, self._short_em_dashes = int(short["maxlength"]), int(short["max"])
            self._exclamations = int(structure["max_exclamation_marks"])
            self._no_emoji = set(structure.get("no_emoji_formats") or [])
            self._same_opening = int(structure["max_same_sentence_opening"])
            self._leftover = re.compile(structure["leftover_template_regex"], re.IGNORECASE)
            fill = structure["target_fill_ratio"]
            self._fill = (float(fill["min"]), float(fill["ideal_max"]))
            # Never over maxlength, whatever the list says.
            self._hard_max = min(float(fill.get("hard_max", 1.0)), 1.0)
        except (KeyError, TypeError, ValueError, re.error) as error:
            raise RulesError(f"invalid entry ({type(error).__name__}: {error})") from None

    @classmethod
    def for_vault(cls, vault: Path) -> Rules:
        path = vault / BANNED_PHRASES
        try:
            data = yaml.safe_load(path.read_text(encoding="utf-8"))
        except (OSError, yaml.YAMLError) as error:
            raise RulesError(f"cannot be read ({type(error).__name__})") from None
        return cls(data)

    def check(
        self, text: str, subject: str | None, fmt: str, maxlength: int | None,
        placeholders: set[str], language: str,
    ) -> Result:
        result = Result()
        whole = f"{subject}\n{text}" if subject else text
        self._leftovers(whole, placeholders, result)
        self._length(text, maxlength, result)
        self._banned(whole, result)
        self._punctuation(text, whole, fmt, maxlength, result)
        self._openings(text, result)
        self._language(whole, language, result)
        return result

    def _leftovers(self, whole: str, placeholders: set[str], result: Result) -> None:
        cleaned = _PLACEHOLDER.sub(
            lambda match: "" if match.group(1) in placeholders else match.group(0), whole
        )
        found = sorted({match.group(0) for match in self._leftover.finditer(cleaned)})
        if found:
            allowed = ", ".join("{{" + name + "}}" for name in sorted(placeholders))
            result.failures.append(Finding(
                "E502", "leftover_template",
                f"Leftover template text: {', '.join(found)}. Write the real words from the "
                f"Posting or CV facts instead; the only placeholders allowed are {allowed}.",
            ))

    def _length(self, text: str, maxlength: int | None, result: Result) -> None:
        if not maxlength:
            return
        count, limit = len(text), int(maxlength * self._hard_max)
        low, high = (round(maxlength * ratio) for ratio in self._fill)
        if count > limit:
            result.failures.append(Finding(
                "E503", "over_maxlength",
                f"{count} characters, {count - limit} over the maxlength of {maxlength}. Cut "
                f"the weakest clause first (never the hook or the ask) to reach {low}–{high}.",
            ))
        elif not low <= count <= high:
            result.warnings.append(Finding(
                "", "fill_ratio",
                f"{count} of {maxlength} characters ({count / maxlength:.0%}); "
                f"aim for {low}–{high} ({self._fill[0]:.0%}–{self._fill[1]:.0%}).",
            ))

    def _banned(self, whole: str, result: Result) -> None:
        for phrase in self._phrases:
            match = phrase.pattern.search(whole)
            if not match or (phrase.exception and phrase.exception.search(whole)):
                continue
            hint = (f"«{match.group(0)}» is a banned phrase: replace it with a concrete "
                    "statement about the Posting or a CV fact, not a synonym of the cliché.")
            if phrase.block:
                result.failures.append(Finding("E504", "banned_phrase", hint))
            else:
                result.warnings.append(Finding("", "discouraged_phrase", hint))

    def _punctuation(
        self, text: str, whole: str, fmt: str, maxlength: int | None, result: Result,
    ) -> None:
        """Em dashes count in the text only (the subject may hold its one); exclamation
        marks and emoji count in the subject too."""
        em_limit = self._em_dashes
        if maxlength is not None and maxlength < self._short_under:
            em_limit = self._short_em_dashes
        dashes = text.count("—")
        if dashes > em_limit:
            result.failures.append(Finding(
                "E504", "em_dash",
                f"{dashes} em dashes (—), at most {em_limit} allowed here. Use a comma, a "
                "colon or two sentences instead.",
            ))
        marks = whole.count("!")
        if marks > self._exclamations:
            result.failures.append(Finding(
                "E504", "exclamation_mark",
                f"{marks} exclamation marks, at most {self._exclamations}. End the sentences "
                "with a full stop; let the content carry the energy.",
            ))
        if fmt in self._no_emoji and _EMOJI.search(whole):
            result.failures.append(Finding(
                "E504", "emoji", f"No emoji in a {fmt}. Remove them.",
            ))

    def _openings(self, text: str, result: Result) -> None:
        openings: Counter[str] = Counter()
        for sentence in _SENTENCE_BREAK.split(_PLACEHOLDER.sub("", text)):
            word = _FIRST_WORD.match(sentence.strip())
            if word:
                openings[word.group(0).casefold()] += 1
        repeated = sorted(word for word, count in openings.items() if count > self._same_opening)
        if repeated:
            words = ", ".join(f"«{word}» ({openings[word]}×)" for word in repeated)
            result.failures.append(Finding(
                "E504", "repeated_opening",
                f"Sentences open with the same word: {words}. Start each one differently "
                "(reorder the sentence or merge two).",
            ))


    def _language(self, whole: str, language: str, result: Result) -> None:
        if language not in LANGUAGES:
            return
        counts = language_counts(_PLACEHOLDER.sub("", whole))
        other = next(lang for lang in LANGUAGES if lang != language)
        if counts[other] >= MIN_OTHER_LANGUAGE_WORDS and counts[other] > counts[language]:
            result.failures.append(Finding(
                "E504", "language",
                f"The Draft reads as {LANGUAGES[other]}; it must be in {LANGUAGES[language]}, "
                "the Posting's language. Rewrite it in that language, keeping the same facts.",
            ))


def _phrase(entry: dict[str, Any]) -> _Phrase:
    exception = entry.get("except")
    return _Phrase(
        pattern=re.compile(entry["pattern"], re.IGNORECASE),
        block=entry.get("severity", "block") == "block",
        exception=re.compile(exception, re.IGNORECASE) if exception else None,
    )
