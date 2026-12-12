"""Drafts: which Channel and format an Application gets, the CV facts a Draft may
cite, and where the Draft goes in the Application note.

MVP Channel rule: `email` only when the Application's contact is verified
`valid` (and has an address), otherwise `form`. LinkedIn notes are not used
until contact lookup exists.

Format rule, from the Poster type and the Channel:
  follow_up                      the Application's current Draft is its Follow-up
  linkedin_note                  Channel linkedin
  agency_reply                   Poster is a Cabinet (it is never the Employer)
  direct_email                   any other Poster (an ESN or Interim is the Employer), Channel email
  form_field                     any other Poster, Channel form
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from jobpipe import cv_files, layout
from jobpipe.cv import PLACEHOLDER_KEYS
from jobpipe.errors import ToolError
from jobpipe.identity import IDENTITY_NOTE
from jobpipe.notes import NoteFormatError, read_note

# Posters that recruit for a hidden or named Employer: their reader gets an agency_reply.
CABINET_POSTERS = {"cabinet"}
MAX_QA_ATTEMPTS = 3  # the first check and at most 2 rewrites; the third failure is E507
LINKEDIN_MAXLENGTH = 300
DRAFT_KINDS = {"initial": "initial", "follow_up": "follow-up"}  # kind -> heading word


@dataclass(frozen=True)
class DraftPlan:
    """The next Draft of an Application: its kind, Channel and format."""
    kind: str
    channel: str
    format: str

    def maxlength(self, given: int | None) -> int | None:
        """The field's character limit: the one given, or LinkedIn's for a note."""
        if given is None and self.format == "linkedin_note":
            return LINKEDIN_MAXLENGTH
        return given


def current_kind(application: dict[str, Any]) -> str:
    """The kind of the Application's current Draft (the latest one not yet sent)."""
    return "follow_up" if application.get("current_draft") == "follow_up" else "initial"


def plan_draft(application: dict[str, Any], posting: dict[str, Any]) -> DraftPlan:
    kind = current_kind(application)
    channel = application.get("channel") if kind == "follow_up" else None
    if channel not in ("email", "form", "linkedin"):
        contact = application.get("contact")
        valid = (isinstance(contact, dict) and contact.get("verified") == "valid"
                 and bool(contact.get("email")))
        channel = "email" if valid else "form"
    if kind == "follow_up":
        fmt = "follow_up"
    elif channel == "linkedin":
        fmt = "linkedin_note"
    elif str(posting.get("poster_type") or "").casefold() in CABINET_POSTERS:
        fmt = "agency_reply"
    elif channel == "email":
        fmt = "direct_email"
    else:
        fmt = "form_field"
    return DraftPlan(kind, channel, fmt)


def draft_entry(application: dict[str, Any], kind: str) -> dict[str, Any] | None:
    """The Application's `drafts` entry of that kind, if it has one."""
    for entry in application.get("drafts") or []:
        if isinstance(entry, dict) and entry.get("kind") == kind:
            return entry
    return None


def requested_language(posting: dict[str, Any]) -> str:
    """The language a Draft must be written in: the Posting's own."""
    return str(posting.get("language") or "fr")


def placeholders(identity_keys: set[str]) -> set[str]:
    """The placeholders the Send pack can fill: the CV's, plus one per identity key."""
    names = {*PLACEHOLDER_KEYS.values(), "FULL_NAME"}
    names |= {PLACEHOLDER_KEYS.get(key, re.sub(r"\W", "_", key).upper()) for key in identity_keys}
    return names


def identity_keys(vault: Path) -> set[str]:
    """The identity note's keys (never its values), for the placeholders they allow."""
    path = vault / IDENTITY_NOTE
    if not path.is_file():
        return set()
    front, _ = read_note(path)
    return {str(key) for key, value in front.items() if value}


def load_note(path: Path, what: str, param: str) -> dict[str, Any]:
    if not path.is_file():
        raise ToolError("E002", f"No {what} at {path.parent.name}/{path.name}.", param=param,
                        hint=f"Pass the id of a Posting that has an {what}.")
    try:
        front, _ = read_note(path)
    except NoteFormatError as error:
        # The note is the Candidate's vault data, not the tool's input: E003, escalate.
        raise ToolError("E003", f"The {what}'s properties cannot be read: {error}",
                        param=f"{path.parent.name}/{path.name}",
                        hint=f"Ask the Candidate to fix the {what} note's frontmatter in "
                             "Obsidian; do not edit it yourself.") from None
    return front


@dataclass(frozen=True)
class CvFacts:
    """The CV facts a Draft for one Posting may cite: the Profile's, in the Posting's
    language, or in its other language with `fallback` saying so."""
    facts: dict[str, dict[str, str]]
    language: str
    fallback: str | None


def facts_choice(vault: Path, slug: str, wanted: str) -> cv_files.Choice | None:
    """The language whose CV facts the Profile uses for a Posting in `wanted`."""
    written = {language for language in cv_files.LANGUAGES
               if (vault / layout.cv_facts_note(slug, language)).is_file()}
    return cv_files.choose(wanted, written)


def cv_facts(vault: Path, slug: str, wanted: str) -> CvFacts:
    """The Profile's CV facts by id for a Posting in `wanted`. E509 when the
    anonymiser has written them in no language."""
    hint = (f"Run anonymise_cv --profile {slug} --language {wanted} first: it writes the "
            "CV facts a Draft may cite.")
    choice = facts_choice(vault, slug, wanted)
    if choice is None:
        note = layout.cv_facts_note(slug, wanted)
        raise ToolError("E509", f"{note} is missing.", param="cv_facts", hint=hint)
    note = layout.cv_facts_note(slug, choice.language)
    try:
        front, _ = read_note(vault / note)
    except NoteFormatError:
        raise ToolError("E509", f"{note} cannot be read.", param="cv_facts", hint=hint) from None
    facts = front.get("facts")
    if not isinstance(facts, list) or not facts:
        raise ToolError("E509", f"{note} lists no CV facts.", param="cv_facts", hint=hint)
    by_id = {str(fact["id"]): fact for fact in facts if isinstance(fact, dict) and "id" in fact}
    fallback = cv_files.fallback_text(slug, "CV facts", choice) if choice.fallback else None
    return CvFacts(by_id, choice.language, fallback)


def heading(kind: str) -> str:
    return f"## Draft: {DRAFT_KINDS[kind]}"


def with_draft(body: str, kind: str, subject: str | None, text: str) -> str:
    """The note body with the Draft's section replaced, or added at the end; every
    other section is kept as it was."""
    title = heading(kind)
    sections = re.split(r"(?m)^(?=## )", body)
    kept = [section for section in sections
            if section.rstrip("\n") != title and not section.startswith(title + "\n")]
    lines = [title, ""]
    if subject:
        lines += [f"**Subject:** {subject}", ""]
    kept.append("\n".join([*lines, text.strip("\n"), ""]))
    return "".join(section if section.endswith("\n\n") else section.rstrip("\n") + "\n\n"
                   for section in kept).rstrip("\n") + "\n"


def draft_section(body: str, kind: str) -> str | None:
    title = heading(kind)
    for section in re.split(r"(?m)^(?=## )", body):
        if section.startswith(title + "\n"):
            return section
    return None
