"""Where things live in the vault, relative to its root (ADR 0003).

What the Candidate works with carries a number, so Obsidian's file explorer
lists it in this order. Notes reached through the Bases (Postings,
Applications) and the system's own files are hidden in the explorer by the
`hide-system-folders` CSS snippet, not by a leading dot: Obsidian does not
index dot folders, so the Bases would show nothing.

Every vault path in the code is built from these names: renaming a folder is
a change here, plus a migration script for vaults already in use
(scripts/migrate_vault_layout.py, scripts/migrate_profiles.py).

Profiles (ADR 0004): `2-profiles/` holds the shared identity note at its top and
one folder per Profile, named by its slug. Every per-Profile path comes from the
functions below, which refuse a slug that is not lowercase, one word or hyphenated.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

BASES = "1-bases"
PROFILES = "2-profiles"
SETTINGS = "3-settings"
OUTBOX = "4-outbox"
POSTINGS = "5-job-postings"
APPLICATIONS = "6-job-applications"
SYSTEM = "9-system"

DATA = f"{SYSTEM}/data"
PROFILE_TEMPLATE = f"{SYSTEM}/profile-template"  # what a new Profile folder starts from
LOGS = f"{SYSTEM}/logs"
PROMPTS = f"{SYSTEM}/prompts"
DIGESTS = f"{SYSTEM}/digests"
IDENTITY_NOTE = f"{PROFILES}/identity.md"
# Files the Candidate uploaded for a Profile not set up yet (the web UI's New Profile,
# jobpipe-profiles add): its documents and CV PDFs, private like the CVs. A dot folder,
# so no Profile loader takes it for a Profile.
UPLOADS = f"{PROFILES}/.uploads"
# What each such Profile waits for (no personal detail: counts and languages).
PROFILE_REQUESTS = f"{DATA}/profile-requests"
# The Candidate's CV and career documents, anonymised by read_background: the only
# background text an agent reads when it builds a Profile. Shared by every Profile.
BACKGROUND_NOTE = f"{PROFILES}/background.md"
# What every Profile shares about Jev: the switch, the pinned model, the same-job line.
JEV_SETTINGS_NOTE = f"{SETTINGS}/jev.md"

# What no agent reads or edits, and no tool copies anywhere an agent could read it:
# secrets, the identity note (and its place before Profiles, 2-profile/), each
# Profile's CV text and CV PDFs, and the Send packs. Globs as Claude Code's deny rules
# write them, each matching at any depth: the vault's and the repo's
# .claude/settings.json deny exactly `Read(**/<glob>)` and `Edit(**/<glob>)` for these,
# the vault's .codex/config.toml and .geminiignore deny `**/<glob>`, and Gemini CLI's run
# policies refuse them by pattern (tests/test_vault_protection.py
# keeps them in step).
PRIVATE = (
    ".env",
    "2-profile/identity.md",
    IDENTITY_NOTE,
    f"{PROFILES}/*/cv/source/**",
    f"{PROFILES}/*/cv/*.pdf",
    f"{OUTBOX}/**",
    f"{UPLOADS}/**",
)


def _glob(pattern: str) -> re.Pattern[str]:
    """A deny-rule glob as a regex: `**` crosses folders, `*` does not, and the pattern
    may start at any depth (`**/` in front). A trailing `/**` also matches the folder."""
    parts = re.split(r"(\*\*|\*)", pattern.removesuffix("/**"))
    body = "".join(".*" if part == "**" else "[^/]*" if part == "*" else re.escape(part)
                   for part in parts)
    tail = "(?:/.*)?" if pattern.endswith("/**") else ""
    return re.compile(rf"(?:^|.*/){body}{tail}")


_PRIVATE = tuple(_glob(pattern) for pattern in PRIVATE)


def is_private(path: str) -> bool:
    """Whether a path, relative or absolute, `/`-separated, is one PRIVATE covers."""
    return any(glob.fullmatch(path) for glob in _PRIVATE)


PROFILE_SLUG = re.compile(r"^[a-z][a-z0-9]*(?:-[a-z0-9]+)*$")


def is_profile_slug(slug: str) -> bool:
    """Lowercase, one word or hyphenated: `menuisier`, `ia-btp`."""
    return bool(PROFILE_SLUG.match(slug))


def profile_folders(vault: Path) -> list[str]:
    """The names of the folders in 2-profiles/ (dot folders left out), in order, whether
    or not each is named by a Profile slug: Profile loading refuses one that is not."""
    folder = vault / PROFILES
    if not folder.is_dir():
        return []
    return sorted(path.name for path in folder.iterdir()
                  if path.is_dir() and not path.name.startswith("."))


def profile_slugs(vault: Path) -> list[str]:
    """The Profile folders named by a Profile slug, in slug order, unchecked otherwise:
    for code that only names or links Profiles (jobpipe.profiles loads and checks them)."""
    return [name for name in profile_folders(vault) if is_profile_slug(name)]


def is_profile(vault: Path, slug: Any) -> bool:
    """Whether `slug` names a Profile folder of the vault."""
    return (isinstance(slug, str) and is_profile_slug(slug)
            and (vault / profile_dir(slug)).is_dir())


def profile_dir(slug: str) -> str:
    if not is_profile_slug(slug):
        raise ValueError(f"Not a Profile slug: {slug!r}")
    return f"{PROFILES}/{slug}"


def search_note(slug: str) -> str:
    return f"{profile_dir(slug)}/search.md"


def scoring_note(slug: str) -> str:
    return f"{profile_dir(slug)}/scoring.md"


def jev_questions_note(slug: str) -> str:
    return f"{profile_dir(slug)}/jev-questions.md"


def probe_report_note(slug: str, question: str, version: int) -> str:
    """The probe report of one version of a Profile's own Jev question
    (jobpipe.tools.probe_questions)."""
    return f"{profile_dir(slug)}/probe-reports/{question}--v{version}.md"


def triage_note(slug: str) -> str:
    """The Profile's own Triage view: the Postings Base's `Profile triage` view,
    embedded (it shows the Postings under the Profile of the folder it is in)."""
    return f"{profile_dir(slug)}/triage.md"


def notes_note(slug: str) -> str:
    """Imported research that has no other home yet."""
    return f"{profile_dir(slug)}/notes.md"


def source_note(slug: str) -> str:
    """The original note a Profile was imported from."""
    return f"{profile_dir(slug)}/source.md"


def wanted_sources_note(slug: str) -> str:
    """The platforms the Profile's research names that have no scraper yet."""
    return f"{profile_dir(slug)}/wanted-sources.md"


def upload_dir(slug: str) -> str:
    """The files uploaded for Profile `slug` before it is set up: documents/ (read by
    jobpipe-read-background) and send/cv--<lang>.pdf (moved into its cv/ folder when
    jobpipe-write-profile writes it)."""
    return f"{UPLOADS}/{profile_dir(slug).rsplit('/', 1)[1]}"


def profile_request(slug: str) -> str:
    """The record of a Profile asked for in the web UI and not written yet."""
    return f"{PROFILE_REQUESTS}/{profile_dir(slug).rsplit('/', 1)[1]}.json"


def cv_dir(slug: str) -> str:
    """The Profile's CV PDFs (cv--<lang>--v<n>--<date>.pdf, see jobpipe.cv_files), its
    CV text per language in source/, and the anonymised CV and CV facts per language."""
    return f"{profile_dir(slug)}/cv"


def cv_source(slug: str, language: str) -> str:
    """The CV text in one language, which only code reads (anonymise_cv's input)."""
    return f"{cv_dir(slug)}/source/cv--{_language(language)}.md"


def anonymised_cv_note(slug: str, language: str) -> str:
    return f"{cv_dir(slug)}/cv-anonymised--{_language(language)}.md"


def cv_facts_note(slug: str, language: str) -> str:
    return f"{cv_dir(slug)}/cv_facts--{_language(language)}.md"


def _language(language: str) -> str:
    if not re.fullmatch(r"[a-z]{2}", language):
        raise ValueError(f"Not a language code: {language!r}")
    return language
