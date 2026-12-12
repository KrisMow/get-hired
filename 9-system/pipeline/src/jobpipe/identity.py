"""Keep the Candidate's personal details out of everything a tool writes or prints.

Alert emails are addressed to the Candidate ("Bonjour Camille", the alias
address). Every string that came from outside passes through IdentityRedactor
before it is saved, parsed or returned, using the values in the identity note,
which only code reads.

A phone number matches whatever its format: the digits are compared, and a
French number matches as +33 6…, 0033 6…, +33 (0)6… or 06….
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from jobpipe import layout
from jobpipe.notes import read_note

IDENTITY_NOTE = layout.IDENTITY_NOTE
MIN_LENGTH = 3
MIN_PHONE_DIGITS = 6
_PHONE_CHARS = re.compile(r"^[\d\s.\-+()]+$")
_SEPARATOR = r"[\s.\-]*"
# How a French number may start before its 9 significant digits.
_FRENCH_PREFIX = rf"(?:(?:\+|00){_SEPARATOR}33{_SEPARATOR}(?:\(0\){_SEPARATOR})?|0)"


class IdentityRedactor:
    def __init__(self, values: dict[str, str]) -> None:
        forms: dict[str, str] = {}
        phones: dict[str, str] = {}  # significant digits -> key
        for key, value in values.items():
            digits = _phone_digits(value)
            if digits:
                phones.setdefault(digits, key)
                continue
            for form in _forms(value):
                forms.setdefault(form.casefold(), key)
        # Longest first, so "camille.durand" goes before "camille".
        ordered = sorted(forms, key=len, reverse=True)
        self._keys = forms
        self._phones = phones
        alternatives = [_phone_pattern(digits) for digits in phones]
        alternatives += [_flexible(form) for form in ordered]
        self._pattern = (
            re.compile("|".join(alternatives), re.IGNORECASE) if alternatives else None
        )

    @classmethod
    def for_vault(cls, vault: Path) -> IdentityRedactor:
        path = vault / IDENTITY_NOTE
        if not path.is_file():
            return cls({})
        front, _ = read_note(path)
        return cls({str(key): str(value) for key, value in front.items() if value})

    def __call__(self, text: str) -> str:
        if self._pattern is None:
            return text
        return self._pattern.sub(
            lambda match: f"[REDACTED:identity.{self._key(match.group(0))}]", text
        )

    def scrub(self, value: Any) -> Any:
        """Redact every string inside a JSON-like value."""
        if isinstance(value, str):
            return self(value)
        if isinstance(value, list):
            return [self.scrub(item) for item in value]
        if isinstance(value, dict):
            return {key: self.scrub(item) for key, item in value.items()}
        return value

    def found_in(self, text: str) -> list[str]:
        """Identity keys whose values appear in text (empty when clean)."""
        if self._pattern is None:
            return []
        return sorted({self._key(match.group(0)) for match in self._pattern.finditer(text)})

    def _key(self, matched: str) -> str:
        digits = _phone_digits(matched)
        if digits in self._phones:
            return self._phones[digits]
        compact = _compact(matched)
        return next((key for form, key in self._keys.items() if _compact(form) == compact), "value")


def _compact(text: str) -> str:
    return re.sub(r"[\s.\-]", "", text.casefold())


def _forms(value: str) -> list[str]:
    value = value.strip()
    forms = [value]
    if "@" in value:
        forms.append(value.split("@", 1)[0])  # the alias keeps the local part
    return [form for form in forms if len(form) >= MIN_LENGTH]


def _phone_digits(value: str) -> str | None:
    """A phone number's significant digits (a French one without +33 or its 0), or None
    when the value is not a phone number."""
    value = value.strip()
    if not _PHONE_CHARS.match(value):
        return None
    digits = re.sub(r"\D", "", value.replace("(0)", ""))
    if len(digits) < MIN_PHONE_DIGITS:
        return None
    for prefix in ("0033", "33") if value.startswith(("+", "00")) else ():
        if digits.startswith(prefix):
            return digits[len(prefix):]
    if digits.startswith("0") and len(digits) == 10:
        return digits[1:]
    return digits


def _phone_pattern(digits: str) -> str:
    """The number whatever its separators, with any French prefix when it has 9 digits."""
    body = _SEPARATOR.join(re.escape(digit) for digit in digits)
    prefix = f"(?:{_FRENCH_PREFIX}{_SEPARATOR})?" if len(digits) == 9 else ""
    return rf"(?<![\w+]){prefix}{body}(?!\d)"


def _flexible(form: str) -> str:
    """Match a value whole."""
    return rf"(?<![\w]){re.escape(form)}(?![\w])"
