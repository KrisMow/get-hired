"""Which CV a Profile uses in a language (ADR 0004).

A Profile holds one CV per language in its CV folder, versioned by name:
`cv--<lang>--v<n>--<date>.pdf` (lang `fr` or `en`, the Posting languages). The
highest `n` per language is the current CV, so adding a new version is all it
takes to switch. A PDF named any other way is never attached: it is listed with
the name it should have.

When the Posting's language has no CV, the Profile's other language is used and
the Application is flagged (`cv_fallback`). The same rule picks the CV facts.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Collection

from jobpipe import layout
# One CV per Posting language; re-exported, as callers name a CV's language from here.
from jobpipe.sightings import LANGUAGES as LANGUAGES

LANGUAGE_NAMES = {"fr": "French", "en": "English"}
CV_PATTERN = "cv--<lang>--v<n>--<date>.pdf"
_CV_NAME = re.compile(r"^cv--([a-z]{2})--v(\d+)--(\d{4}-\d{2}-\d{2})\.pdf$")
_VERSION = re.compile(r"v(\d+)", re.IGNORECASE)
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")


@dataclass(frozen=True)
class Choice:
    """The language used for a Posting, and why when it is not the Posting's."""
    language: str
    wanted: str

    @property
    def fallback(self) -> bool:
        return self.language != self.wanted


def choose(wanted: str, available: Collection[str]) -> Choice | None:
    """The Posting's language when available, else the Profile's other language."""
    if wanted in available:
        return Choice(wanted, wanted)
    for language in LANGUAGES:
        if language in available:
            return Choice(language, wanted)
    return None


def fallback_text(slug: str, what: str, choice: Choice) -> str:
    return (f"Profile {slug} has no {_name(choice.wanted)} {what}, so this "
            f"{_name(choice.wanted)} Posting uses the {_name(choice.language)} {what}.")


@dataclass
class CvFolder:
    """A Profile's CV PDFs: the current one per language, and the misnamed ones."""
    slug: str
    current: dict[str, str] = field(default_factory=dict)  # language -> vault-relative path
    errors: dict[str, str] = field(default_factory=dict)  # vault-relative path -> error


def cv_folder(vault: Path, slug: str, today: str) -> CvFolder:
    folder = CvFolder(slug)
    directory = layout.cv_dir(slug)
    versions: dict[str, tuple[int, str]] = {}
    for path in sorted((vault / directory).glob("*")):
        if not path.is_file() or path.suffix.casefold() != ".pdf":
            continue
        relative = f"{directory}/{path.name}"
        match = _CV_NAME.match(path.name)
        if not match or match[1] not in LANGUAGES:
            folder.errors[relative] = _misnamed(path.name, today)
            continue
        version = int(match[2])
        if version > versions.get(match[1], (-1, ""))[0]:
            versions[match[1]] = (version, relative)
    folder.current = {language: relative for language, (_, relative) in versions.items()}
    return folder


def example_name(today: str, language: str = LANGUAGES[0], version: int = 1) -> str:
    return f"cv--{language}--v{version}--{today}.pdf"


def _misnamed(name: str, today: str) -> str:
    version = _VERSION.search(name)
    date = _DATE.search(name)
    example = example_name(date[0] if date else today, version=int(version[1]) if version else 1)
    return (f"{name} is not attached: a CV PDF must be named {CV_PATTERN} with lang one of "
            f"{', '.join(LANGUAGES)} (for example {example}).")


def _name(language: str) -> str:
    return LANGUAGE_NAMES.get(language, language)
