"""Anonymise one of a Profile's CVs once, in code, and list its CV facts.

Runs per Profile and language: --profile <slug> --language fr|en. Reads that CV's
text (Markdown or plain text, default 2-profiles/<profile>/cv/source/cv--<lang>.md)
and writes, under 2-profiles/<profile>/cv/:
  cv-anonymised--<lang>.md  the CV with every personal detail replaced by a placeholder
  cv_facts--<lang>.md       the CV facts: {id, section, text}, the only claims a Draft
                            in that language may make

These notes are the only CV text a model may read. Real values stay in the
identity note, which only code reads. Run it again after editing the CV: fact
ids stay the same for unchanged lines.

E002 when the Profile has no folder or the language is not fr or en. E509 when
the CV cannot be read (missing, empty, binary or not UTF-8, or a PDF or Word
file: extract its text to Markdown first). E003 when the identity note is
missing, since without it the name cannot be removed.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from jobpipe import clock, layout
from jobpipe.cv import Anonymiser, CvFact, extract_facts, facts_body, leftover_details
from jobpipe.cv_files import LANGUAGES
from jobpipe.errors import ToolError
from jobpipe.identity import IDENTITY_NOTE, IdentityRedactor
from jobpipe.notes import NoteFormatError, read_note, write_note
from jobpipe.tool import Success, Tool, argument_parser
from jobpipe.vault import vault_root

TEXT_SUFFIXES = {".md", ".markdown", ".txt"}


def anonymise(args: argparse.Namespace) -> Success:
    vault = vault_root()
    slug, language = args.profile, args.language
    _check_profile(vault, slug)
    identity = _identity(vault)
    anonymiser = Anonymiser(identity)
    given = args.cv or layout.cv_source(slug, language)
    source = anonymiser(given)
    raw = _read_cv(vault, Path(given), source, slug, language)
    anonymised_note = layout.anonymised_cv_note(slug, language)
    facts_note = layout.cv_facts_note(slug, language)

    text = anonymiser(raw)
    facts = extract_facts(text)
    if not facts:
        raise _unreadable(f"{source} holds no CV facts once anonymised.", slug, language)
    _check_clean(identity, text, facts)

    now = clock.iso(clock.now())
    placeholders = sorted("{{" + name + "}}" for name in anonymiser.used)
    write_note(
        vault / anonymised_note,
        {"source": source, "anonymised_at": now, "placeholders": placeholders},
        text if text.endswith("\n") else text + "\n",
    )
    write_note(
        vault / facts_note,
        {"source": source, "anonymised_at": now,
         "facts": [fact.as_dict() for fact in facts]},
        facts_body(facts),
    )
    return Success(
        data={
            "source": source,
            "anonymised_cv": anonymised_note,
            "cv_facts": facts_note,
            "facts": len(facts),
            "placeholders": placeholders,
        },
        checks=["cv_read", "facts_have_ids", "no_personal_details"],
    )


def _identity(vault: Path) -> dict[str, str]:
    path = vault / IDENTITY_NOTE
    hint = (f"Fill in {IDENTITY_NOTE} (first_name, last_name, email, phone, and address "
            "and links if the CV has them), then rerun.")
    if not path.is_file():
        raise ToolError("E003", f"{IDENTITY_NOTE} is missing, so the CV cannot be anonymised.",
                        param=IDENTITY_NOTE, hint=hint)
    try:
        front, _ = read_note(path)
    except NoteFormatError:
        # The message can quote the note; never show it.
        raise ToolError("E003", f"{IDENTITY_NOTE} has invalid frontmatter.",
                        param=IDENTITY_NOTE, hint=hint) from None
    identity = {str(key): str(value) for key, value in front.items() if value is not None}
    missing = [key for key in ("first_name", "last_name") if not identity.get(key, "").strip()]
    if missing:
        raise ToolError("E003", f"{IDENTITY_NOTE} lacks {', '.join(missing)}.",
                        param=IDENTITY_NOTE, hint=hint)
    return identity


def _check_profile(vault: Path, slug: str) -> None:
    if not layout.is_profile(vault, slug):
        raise ToolError("E002", f"There is no Profile {slug!r} in {layout.PROFILES}/.",
                        param="profile",
                        hint=f"Pass the slug of a Profile folder in {layout.PROFILES}/.")


def _read_cv(vault: Path, given: Path, shown: str, slug: str, language: str) -> str:
    def unreadable(detail: str) -> ToolError:
        return _unreadable(detail, slug, language)

    path = given if given.is_absolute() else vault / given
    if not path.is_file():
        raise unreadable(f"No CV file at {shown}.")
    if path.suffix.casefold() not in TEXT_SUFFIXES:
        raise unreadable(f"{shown} is not a Markdown or text file.")
    try:
        text = path.read_bytes().decode("utf-8-sig")
    except (OSError, UnicodeDecodeError) as error:
        raise unreadable(f"{shown} is not readable UTF-8 text ({type(error).__name__}).")
    if "\x00" in text:
        raise unreadable(f"{shown} holds binary data, not text.")
    if not text.strip():
        raise unreadable(f"{shown} is empty.")
    return text.replace("\r\n", "\n")


def _unreadable(detail: str, slug: str, language: str) -> ToolError:
    return ToolError(
        "E509", detail, param="cv",
        hint=f"Save the CV's text as UTF-8 Markdown (default {layout.cv_source(slug, language)}; "
             "extract it from the PDF or Word file first), then rerun. Nothing was written.",
    )


def _check_clean(identity: dict[str, str], text: str, facts: list[CvFact]) -> None:
    combined = "\n".join([text, *(f"{fact.section}\n{fact.text}" for fact in facts)])
    leaks = IdentityRedactor(identity).found_in(combined) + leftover_details(combined)
    if leaks:
        # A bug in the patterns: never write or show the text.
        raise RuntimeError(f"anonymised CV still holds personal details: {', '.join(leaks)}")


def _parser() -> argparse.ArgumentParser:
    parser = argument_parser("anonymise_cv", __doc__)
    parser.add_argument("--profile", required=True, help="the Profile's slug")
    parser.add_argument("--language", required=True, choices=LANGUAGES,
                        help="the CV's language")
    parser.add_argument("--cv", default=None,
                        help="CV text file, relative to the vault (Markdown or plain text; "
                        "default 2-profiles/<profile>/cv/source/cv--<language>.md)")
    return parser


TOOL = Tool(name="anonymise_cv", stage="draft", parser=_parser(), handler=anonymise)


def main() -> None:
    sys.exit(TOOL.main())


if __name__ == "__main__":
    main()
