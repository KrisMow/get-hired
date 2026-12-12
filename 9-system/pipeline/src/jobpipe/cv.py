"""Anonymise the Candidate's CV and turn it into CV facts.

The only CV text a model ever sees is the output of `Anonymiser`: every personal
detail is replaced by a placeholder, which the Send pack builder later fills in
from the identity note. Placeholders:

  {{FULL_NAME}} {{FIRST_NAME}} {{LAST_NAME}} {{EMAIL}} {{PHONE}} {{ADDRESS}}
  {{LINKEDIN_URL}} {{GITHUB_URL}} {{WEBSITE_URL}}, and {{KEY}} for any other
  identity note key.

Values on file in the identity note are replaced wherever they appear. Emails,
phone numbers, street addresses and links are also replaced by pattern, so a
detail missing from the identity note does not slip through.

CV facts are the claims a Draft may make: one per bullet or paragraph, with the
heading path it sits under. A fact's id hashes its section and text, so it stays
the same across runs and when other lines of the CV change.
"""

from __future__ import annotations

import hashlib
import re
import unicodedata
from dataclasses import dataclass
from typing import Callable, Iterable

PLACEHOLDER_KEYS = {
    "first_name": "FIRST_NAME",
    "last_name": "LAST_NAME",
    "email": "EMAIL",
    "phone": "PHONE",
    "address": "ADDRESS",
    "linkedin": "LINKEDIN_URL",
    "github": "GITHUB_URL",
    "website": "WEBSITE_URL",
}
NAME_KEYS = ("first_name", "last_name")
MIN_LENGTH = 3

PLACEHOLDER = re.compile(r"\{\{[A-Z_]+\}\}")
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_URL_CHARS = r"[^\s<>()\[\]{}\"'`]"
# Any link with a scheme or www; a bare host only with a path (so product names
# like Make.com stay) or on a profile site.
URL = re.compile(
    rf"(?:https?://|www\.){_URL_CHARS}+"
    rf"|\b(?:[a-z0-9-]+\.)+(?:com|fr|io|net|org|dev|me|eu|app|co|info|page|site|tech|ai)/{_URL_CHARS}*"
    rf"|\b(?:linkedin\.com|github\.com|gitlab\.com|malt\.fr|behance\.net|dribbble\.com)\b",
    re.IGNORECASE,
)
PHONE = re.compile(
    r"(?<![\w+])(?:\+\d{1,3}(?:[\s.\-]?\(?\d{1,4}\)?){2,6}|0\d(?:[\s.\-]?\d{2}){4})(?![\w])"
)
_STREET_TYPES = (
    "rue|avenue|av\\.|boulevard|bd|chemin|allée|allee|impasse|place|route|quai|cours"
    "|square|résidence|residence|lieu-dit|street|road|lane"
)
ADDRESS = re.compile(
    rf"\b\d{{1,4}}(?:\s?(?:bis|ter))?,?\s+(?:{_STREET_TYPES})\b[^,\n·|]*"
    r"(?:,\s*\d{5}\s+[^\W\d][\w' -]*?)?(?=\s*(?:$|[,\n·|]))",
    re.IGNORECASE | re.MULTILINE,
)


class Anonymiser:
    def __init__(self, identity: dict[str, str]) -> None:
        values = {key: str(value).strip() for key, value in identity.items() if value}
        names = {key: values.pop(key) for key in NAME_KEYS if key in values}
        self._details = _value_patterns(values)
        name_values: dict[str, str] = {}
        if len(names) == 2:
            first, last = names["first_name"], names["last_name"]
            name_values["full_name"] = f"{first} {last}"
            name_values["full_name_reversed"] = f"{last} {first}"
        self._names = _value_patterns({**name_values, **names})
        self.used: set[str] = set()

    def __call__(self, text: str) -> str:
        text = self._apply(self._details, text)
        text = URL.sub(lambda match: self._link(match.group(0)), text)
        text = EMAIL.sub(self._replacer("EMAIL"), text)
        text = PHONE.sub(self._phone, text)
        text = ADDRESS.sub(self._replacer("ADDRESS"), text)
        return self._apply(self._names, text)

    def _apply(self, patterns: list[tuple[re.Pattern[str], str]], text: str) -> str:
        for pattern, placeholder in patterns:
            text = pattern.sub(self._replacer(placeholder), text)
        return text

    def _replacer(self, name: str) -> Callable[[re.Match[str]], str]:
        return lambda _: self._use(name)

    def _use(self, name: str) -> str:
        self.used.add(name)
        return "{{" + name + "}}"

    def _link(self, url: str) -> str:
        trailing = ""
        while url and url[-1] in ".,;:!?":
            url, trailing = url[:-1], url[-1] + trailing
        host = url.casefold()
        if "linkedin." in host:
            name = "LINKEDIN_URL"
        elif "github." in host or "gitlab." in host:
            name = "GITHUB_URL"
        else:
            name = "WEBSITE_URL"
        return self._use(name) + trailing

    def _phone(self, match: re.Match[str]) -> str:
        if sum(char.isdigit() for char in match.group(0)) < 8:
            return match.group(0)
        return self._use("PHONE")


def leftover_details(text: str) -> list[str]:
    """Kinds of personal detail the patterns still find in anonymised text."""
    found = []
    for kind, pattern in (("email", EMAIL), ("link", URL), ("address", ADDRESS)):
        if pattern.search(text):
            found.append(kind)
    if any(sum(c.isdigit() for c in m.group(0)) >= 8 for m in PHONE.finditer(text)):
        found.append("phone")
    return found


def placeholder_for(key: str) -> str:
    if key.startswith("full_name"):
        return "FULL_NAME"
    return PLACEHOLDER_KEYS.get(key, re.sub(r"\W", "_", key).upper())


def _value_patterns(values: dict[str, str]) -> list[tuple[re.Pattern[str], str]]:
    forms: dict[str, str] = {}
    for key, value in values.items():
        for form in _forms(value):
            forms.setdefault(form, placeholder_for(key))
    ordered = sorted(forms, key=len, reverse=True)  # "Camille Durand" before "Camille"
    return [(re.compile(_flexible(form), re.IGNORECASE), forms[form]) for form in ordered]


def _forms(value: str) -> list[str]:
    forms = [value, _strip_accents(value)]
    return [form for form in dict.fromkeys(forms) if len(form) >= MIN_LENGTH]


def _strip_accents(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(char for char in decomposed if not unicodedata.combining(char))


def _flexible(form: str) -> str:
    """Match a value whole, letting the separators between its parts vary."""
    if any(char.isdigit() for char in form) and not re.search(r"[@/]|[^\W\d_]{3}", form):
        digits = [re.escape(char) for char in form if char.isdigit() or char == "+"]
        body = r"[\s.\-]?".join(digits)  # phone numbers
    else:
        parts = [re.escape(part) for part in re.split(r"[\s,.\-_]+", form) if part]
        body = r"[\s,.\-_]+".join(parts)
    return rf"(?<![\w]){body}(?![\w])"


# ---------- CV facts ----------

@dataclass(frozen=True)
class CvFact:
    id: str
    section: str
    text: str

    def as_dict(self) -> dict[str, str]:
        return {"id": self.id, "section": self.section, "text": self.text}


def facts_body(facts: list[CvFact]) -> str:
    """The body of a CV facts note: the facts by section, each with its id."""
    lines = ["# CV facts", "",
             "The only claims a Draft may make. Cite each claim by its id.", ""]
    section = None
    for fact in facts:
        if fact.section != section:
            section = fact.section
            lines += ["", f"## {section or 'Summary'}", ""]
        lines.append(f"- `{fact.id}` {fact.text}")
    return "\n".join(lines) + "\n"


_HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
_BULLET = re.compile(r"^\s*(?:[-*+•]|\d+[.)])\s+(.*)$")
_TABLE_RULE = re.compile(r"^\s*\|?[\s:|\-]+\|?\s*$")
_WORD = re.compile(r"(?=\w*[^\W\d_])\w{2,}")  # a word with a letter in it (n8n counts)


def extract_facts(text: str) -> list[CvFact]:
    """The claims in anonymised CV Markdown, in reading order."""
    facts: dict[str, CvFact] = {}
    for section, claim in _claims(text.splitlines()):
        if not _is_claim(claim):
            continue
        fact = CvFact(fact_id(section, claim), section, claim)
        facts.setdefault(fact.id, fact)
    return list(facts.values())


def fact_id(section: str, text: str) -> str:
    key = f"{_normal(section)}\n{_normal(text)}"
    return "cvf-" + hashlib.sha256(key.encode("utf-8")).hexdigest()[:8]


def _claims(lines: Iterable[str]) -> Iterable[tuple[str, str]]:
    headings: list[tuple[int, str]] = []
    paragraph: list[str] = []

    def section() -> str:
        return " > ".join(title for _, title in headings if _is_claim(title, words=1))

    def flush() -> Iterable[tuple[str, str]]:
        if paragraph:
            yield section(), " ".join(paragraph)
            paragraph.clear()

    for line in lines:
        heading = _HEADING.match(line)
        bullet = _BULLET.match(line)
        if heading or bullet or not line.strip() or _TABLE_RULE.match(line):
            yield from flush()
        if heading:
            level = len(heading.group(1))
            headings[:] = [(lvl, title) for lvl, title in headings if lvl < level]
            headings.append((level, heading.group(2).strip()))
        elif bullet:
            yield section(), bullet.group(1).strip()
        elif line.strip() and not _TABLE_RULE.match(line):
            paragraph.append(line.strip())
    yield from flush()


def _is_claim(text: str, words: int = 2) -> bool:
    """Enough words left once placeholders are gone (a contact line is not a claim)."""
    return len(_WORD.findall(PLACEHOLDER.sub(" ", text))) >= words


def _normal(text: str) -> str:
    return " ".join(text.casefold().split())

