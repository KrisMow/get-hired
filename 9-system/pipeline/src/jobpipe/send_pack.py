"""The Send pack builder: the approved Draft with real values, and which CV to attach.

A Send pack is the only place personal details appear (GLOSSARY). It lives in
4-outbox/<posting-id>/<draft kind>/, gitignored and read-denied to agents:

  message.md   who to send to (or the Posting to apply on), the subject, a link
               to the CV file to attach and the name to upload it under, then
               the Draft text with every placeholder filled from the identity note

The CV is linked, not copied: CV files are versioned per language in the
Profile (cv--<lang>--v<n>--<date>.pdf, see jobpipe.cv_files) and the highest
version is the current one, so the Application's `cv_file` says which one each
Send pack used.

The Draft is read from the Application note body, so the Candidate's edits are
what gets sent. Notes only ever hold the Send pack's path.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from jobpipe import layout
from jobpipe.cv import PLACEHOLDER, placeholder_for
from jobpipe.drafting import draft_section, heading
from jobpipe.identity import IDENTITY_NOTE
from jobpipe.notes import read_note

SEND_PACK_AREA = layout.OUTBOX
MESSAGE = "message.md"
SUBJECT_LINE = "**Subject:** "
_POSTING_ID = re.compile(r"^[\w-]+$")


class PackError(ValueError):
    """The Send pack cannot be built: for the Candidate to fix."""


@dataclass(frozen=True)
class DraftCopy:
    """The Draft as it stands in the Application note body."""
    subject: str | None
    text: str


def read_draft(body: str, kind: str) -> DraftCopy:
    section = draft_section(body, kind)
    if section is None:
        raise PackError(f"the note body has no `{heading(kind)}` section")
    lines = section.splitlines()[1:]
    while lines and not lines[0].strip():
        lines.pop(0)
    subject = None
    if lines and lines[0].startswith(SUBJECT_LINE):
        subject = lines.pop(0)[len(SUBJECT_LINE):].strip() or None
    text = "\n".join(lines).strip("\n")
    if not text.strip():
        raise PackError(f"the `{heading(kind)}` section is empty")
    return DraftCopy(subject, text)


def identity_values(vault: Path) -> dict[str, str]:
    """Placeholder name -> real value, from the identity note."""
    path = vault / IDENTITY_NOTE
    if not path.is_file():
        return {}
    front, _ = read_note(path)
    values = {str(key): str(value).strip() for key, value in front.items() if value}
    filled = {placeholder_for(key): value for key, value in values.items()}
    if "first_name" in values and "last_name" in values:
        filled.setdefault("FULL_NAME", f"{values['first_name']} {values['last_name']}")
    return filled


def fill(text: str, values: dict[str, str]) -> str:
    """The text with every placeholder replaced by its real value. PackError when
    the identity note has no value for one, or a brace is left that is not a
    placeholder (QA's E502 would have flagged it before the Candidate's edits)."""
    missing = sorted({match[2:-2] for match in PLACEHOLDER.findall(text)
                      if match[2:-2] not in values})
    if missing:
        raise PackError("the identity note has no value for " + ", ".join(
            "{{" + name + "}}" for name in missing))
    filled = PLACEHOLDER.sub(lambda match: values[match.group(0)[2:-2]], text)
    if has_placeholder(filled):
        raise PackError("the Draft holds template text in {{ }} that is not a placeholder")
    return filled


def upload_name(values: dict[str, str]) -> str:
    """The file name to upload the CV under: the Candidate's name, not the version."""
    name = re.sub(r"[^\w-]+", "-", values.get("FULL_NAME", "")).strip("-")
    return f"{name}-CV.pdf" if name else "CV.pdf"


def has_placeholder(text: str) -> bool:
    """True when the text still holds a placeholder (or what is left of one)."""
    return "{{" in text or "}}" in text


def pack_dir(vault: Path, pid: str, kind: str) -> Path:
    if not _POSTING_ID.match(pid) or not _POSTING_ID.match(kind):
        raise RuntimeError(f"unsafe Send pack path for {pid!r}/{kind!r}")
    area = (vault / SEND_PACK_AREA).resolve()
    folder = (area / pid / kind).resolve()
    if area not in folder.parents:
        raise RuntimeError(f"Send pack for {pid} would leave {SEND_PACK_AREA}")
    return folder


def relative_path(vault: Path, folder: Path) -> str:
    return folder.relative_to(vault.resolve()).as_posix()


def compose_message(draft: DraftCopy, values: dict[str, str], application: dict[str, Any],
            posting: dict[str, Any], cv_link: str) -> str:
    """message.md: the headers the Candidate needs to send it, then the text."""
    lines = []
    contact = application.get("contact")
    if application.get("channel") == "email" and isinstance(contact, dict) and contact.get("email"):
        lines.append(f"To: {contact['email']}")
    else:
        lines.append(f"Channel: {application.get('channel') or 'form'}")
        if posting.get("url"):
            lines.append(f"Apply at: {posting['url']}")
    if draft.subject:
        lines.append(f"Subject: {fill(draft.subject, values)}")
    lines.append(f"Attachment: [[{cv_link}]] (upload it as {upload_name(values)})")
    return "\n".join([*lines, "", fill(draft.text, values), ""])


def write_pack(folder: Path, text: str) -> bool:
    """Write the Send pack; True when it is new or its content changed."""
    target = folder / MESSAGE
    stale = [path for path in folder.iterdir() if path.name != MESSAGE] if folder.is_dir() else []
    if not stale and target.is_file() and target.read_text(encoding="utf-8") == text:
        return False
    folder.mkdir(parents=True, exist_ok=True)
    for path in stale:
        path.unlink()  # a CV copy from before CVs were linked
    temporary = folder / (MESSAGE + ".tmp")
    temporary.write_text(text, encoding="utf-8", newline="\n")
    os.replace(temporary, target)
    return True
