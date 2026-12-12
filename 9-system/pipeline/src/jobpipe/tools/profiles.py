"""Ask for a new Profile with the Candidate's documents, or remove a Profile, as the web
UI's Profiles screen does.

  jobpipe-profiles add <slug> [--file <path> …] [--cv <lang>=<pdf> …]
  jobpipe-profiles remove <slug>

`add` asks for Profile <slug> (lowercase, one word or hyphenated) before it exists:
each --file (a CV or any career document: PDF, Word, Markdown, text) is copied into
2-profiles/.uploads/<slug>/documents/ and read by jobpipe-read-background, which
rewrites 2-profiles/background.md from them, anonymised; each --cv, a CV PDF to send
in that language (fr, en), is copied to 2-profiles/.uploads/<slug>/send/cv--<lang>.pdf.
The uploads folder is private, like the CVs (layout.PRIVATE): no agent reads it. It
records the request in 9-system/data/profile-requests/<slug>.json (counts and
languages only), so the UI shows the Profile as waiting for setup. The Profile itself
is written by the profile-setup skill (jobpipe-write-profile), which moves the CV
PDFs into its cv/ folder and clears the request. Refused (E002, nothing kept) when
the slug is taken, a file is missing or a CV is not a PDF; a document
jobpipe-read-background cannot read gives its own error, and the uploads are removed.

`remove` deletes Profile <slug>: its folder in 2-profiles/ (notes, CVs and CV facts)
and any uploads and request; for a Profile still waiting for setup, its uploads and
request. Refused (E002) while an Application under the Profile is being drafted,
waits for approval or is approved: decide it first. Postings found by it keep their
`found_by`; the Profile's Applications already sent stay as they are.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path
from typing import Any

from jobpipe import clock, layout
from jobpipe.cv_files import LANGUAGES
from jobpipe.errors import ToolError
from jobpipe.notes import NoteFormatError, read_note
from jobpipe.tool import Success, Tool, argument_parser
from jobpipe.tools import read_background
from jobpipe.vault import vault_root

DOCUMENTS = "documents"
SEND = "send"
# The Application statuses that still need their Profile (its CV, its Send pack).
IN_PROGRESS = ("drafting", "to_approve", "approved")


def profiles(args: argparse.Namespace) -> Success:
    vault = vault_root()
    slug = _slug(args.slug)
    if args.action == "add":
        return _add(vault, slug, args.file or [], args.cv or [])
    return _remove(vault, slug)


# ---------- add ----------

def _add(vault: Path, slug: str, files: list[str], cvs: list[str]) -> Success:
    if layout.is_profile(vault, slug):
        raise _refused("slug", f"There is already a Profile {slug!r}.",
                       "Choose another name, or remove that Profile first.")
    if (vault / layout.profile_request(slug)).exists():
        raise _refused("slug", f"Profile {slug!r} is already waiting for setup.",
                       "Set it up with your AI, or remove the request first.")
    documents = [_existing(given, "file") for given in files]
    send = _cv_pdfs(cvs)
    uploads = vault / layout.upload_dir(slug)
    shutil.rmtree(uploads, ignore_errors=True)  # a request removed half-way
    try:
        copied = [_copy(path, uploads / DOCUMENTS, path.name) for path in documents]
        for language, path in send.items():
            _copy(path, uploads / SEND, f"cv--{language}.pdf")
        background: dict[str, Any] = {}
        if copied:
            background = read_background.read(argparse.Namespace(
                file=[str(path) for path in copied])).data
    except BaseException:
        shutil.rmtree(uploads, ignore_errors=True)
        raise
    record = {"slug": slug, "requested": clock.iso(clock.now()),
              "documents": len(copied), "cv_languages": sorted(send)}
    target = vault / layout.profile_request(slug)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8", newline="\n")
    return Success(
        data={**record, "request": layout.profile_request(slug),
              "background": layout.BACKGROUND_NOTE if copied else None,
              "identity_filled": background.get("identity_filled", []),
              "next": f"Ask your AI to set up the Profile {slug} (profile-setup skill)."},
        checks=["slug_free", "uploads_private", "files_read"],
    )


def _cv_pdfs(given: list[str]) -> dict[str, Path]:
    found: dict[str, Path] = {}
    for item in given:
        language, _, where = item.partition("=")
        if language not in LANGUAGES or not where:
            raise _refused("cv", f"--cv takes <lang>=<pdf>, the language one of "
                                 f"{', '.join(LANGUAGES)}: not {item!r}.",
                           "Give each CV PDF with its language.")
        path = _existing(where, "cv")
        with path.open("rb") as handle:
            if handle.read(5) != b"%PDF-":
                raise _refused("cv", f"The {language} CV {path.name} is not a PDF.",
                               "Export the CV as a PDF and give that file.")
        found[language] = path
    return found


def _copy(path: Path, folder: Path, name: str) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / _safe_name(name)
    number = 2
    while target.exists():
        target = folder / f"{Path(_safe_name(name)).stem}-{number}{Path(name).suffix}"
        number += 1
    shutil.copyfile(path, target)
    return target


def _safe_name(name: str) -> str:
    kept = "".join(char if char.isalnum() or char in "._- " else "_" for char in name)
    return kept.strip(". ") or "document"


# ---------- remove ----------

def _remove(vault: Path, slug: str) -> Success:
    folder = vault / layout.profile_dir(slug)
    request = vault / layout.profile_request(slug)
    uploads = vault / layout.upload_dir(slug)
    if not folder.is_dir() and not request.exists() and not uploads.exists():
        raise _refused("slug", f"There is no Profile {slug!r}.",
                       "Reload the page to see the Profiles the vault has now.")
    busy = _busy_applications(vault, slug)
    if busy:
        raise _refused("slug", f"Profile {slug!r} still has {len(busy)} Application"
                               f"{'s' * (len(busy) != 1)} in progress ({', '.join(busy[:3])}"
                               f"{'…' if len(busy) > 3 else ''}).",
                       "Send or reject them first, then remove the Profile.",
                       applications=busy)
    removed = []
    if folder.is_dir():
        shutil.rmtree(folder)
        removed.append(layout.profile_dir(slug))
    if uploads.exists():
        shutil.rmtree(uploads)
        removed.append(layout.upload_dir(slug))
    if request.exists():
        request.unlink()
        removed.append(layout.profile_request(slug))
    return Success(data={"profile": slug, "removed": removed},
                   checks=["no_application_in_progress"])


def _busy_applications(vault: Path, slug: str) -> list[str]:
    folder = vault / layout.APPLICATIONS
    busy = []
    for path in sorted(folder.glob("*.md")) if folder.is_dir() else []:
        try:
            front, _ = read_note(path)
        except (NoteFormatError, OSError):
            continue
        if front.get("profile") == slug and front.get("status") in IN_PROGRESS:
            busy.append(path.stem)
    return busy


# ---------- shared ----------

def _slug(given: str) -> str:
    if not layout.is_profile_slug(given):
        raise _refused("slug", f"{given!r} is not a Profile name.",
                       "Use lowercase letters and digits, one word or hyphenated: "
                       "`menuisier`, `ia-btp`.")
    return given


def _existing(given: str, param: str) -> Path:
    path = Path(given).expanduser()
    if not path.is_file():
        raise _refused(param, f"No file at {given}.", "Give the path of an existing file.")
    return path


def _refused(param: str, detail: str, hint: str, **data: Any) -> ToolError:
    return ToolError("E002", detail, param=param, hint=hint, data=data or None)


def _parser() -> argparse.ArgumentParser:
    parser = argument_parser("profiles", __doc__)
    parser.add_argument("action", choices=("add", "remove"))
    parser.add_argument("slug")
    parser.add_argument("--file", action="append",
                        help="a CV or career document (add; repeatable)")
    parser.add_argument("--cv", action="append", metavar="LANG=PDF",
                        help="a CV PDF to send, in that language (add; repeatable)")
    return parser


TOOL = Tool(name="profiles", stage="agent", parser=_parser(), handler=profiles)


def main() -> None:
    sys.exit(TOOL.main())


if __name__ == "__main__":
    main()
