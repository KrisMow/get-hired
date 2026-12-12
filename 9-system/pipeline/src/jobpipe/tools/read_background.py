"""Read the Candidate's CV or career documents once, in code, and anonymise them.

  jobpipe-read-background --file <path> [--file <path> ...]

Each file is a CV or any document the Candidate wrote about their situation and career:
PDF, Word (.docx), Markdown or plain text, anywhere on disk. The tool extracts the text,
replaces every personal detail by a placeholder ({{FULL_NAME}}, {{EMAIL}}, {{PHONE}}…)
and writes all the files, one section each, to 2-profiles/background.md. That note is the
only background text an agent reads to build Profiles; the files themselves are never
shown to one. Running it again rewrites the note from the files given.

Personal details come from the identity note (2-profiles/identity.md). When the note is
missing, or lacks some keys, the tool fills them from the files by pattern: name,
email, phone, address and links. It never changes a value already there, and it never
prints a value, only the keys it filled: the Candidate checks the note themselves.

E002 when a file does not exist. E509 when a file cannot be read: unsupported type,
encrypted PDF, or no text (a scanned PDF). E003 when no name is on file and none was
found in the files: the anonymised text would still hold it, so nothing is written to
the background note (the other details found are kept in the identity note).
"""

from __future__ import annotations

import argparse
import re
import sys
import zipfile
from pathlib import Path
from xml.etree import ElementTree

from jobpipe import clock, layout
from jobpipe.cv import ADDRESS, EMAIL, PHONE, URL, Anonymiser, leftover_details
from jobpipe.errors import ToolError
from jobpipe.identity import IdentityRedactor
from jobpipe.notes import NoteFormatError, read_note, write_note
from jobpipe.tool import Success, Tool, argument_parser
from jobpipe.vault import vault_root

TEXT_SUFFIXES = {".md", ".markdown", ".txt"}
SUFFIXES = TEXT_SUFFIXES | {".pdf", ".docx"}
FOUND_KEYS = ("first_name", "last_name", "email", "phone", "address",
              "linkedin", "github", "website")


def read(args: argparse.Namespace) -> Success:
    vault = vault_root()
    texts = [(Path(given), _text(Path(given))) for given in args.file]
    identity, filled = _identity(vault, [text for _, text in texts])
    anonymiser = Anonymiser(identity)
    sections = [(anonymiser(path.stem), anonymiser(text)) for path, text in texts]
    _check_clean(identity, sections)

    placeholders = sorted("{{" + name + "}}" for name in anonymiser.used)
    body = ["# Background", "",
            "The Candidate's own documents, anonymised by read_background. Personal "
            "details are placeholders; the real values stay in the identity note.", ""]
    for name, text in sections:
        body += [f"## {name}", "", text.strip(), ""]
    write_note(
        vault / layout.BACKGROUND_NOTE,
        {"sources": [name for name, _ in sections],
         "read_at": clock.iso(clock.now()), "placeholders": placeholders},
        "\n".join(body),
    )
    return Success(
        data={
            "background": layout.BACKGROUND_NOTE,
            "sources": [{"name": name, "words": len(text.split())} for name, text in sections],
            "placeholders": placeholders,
            "identity_filled": filled,
        },
        checks=["files_read", "identity_complete", "no_personal_details"],
    )


# ---------- reading the files ----------

def _text(path: Path) -> str:
    shown = path.name
    if not path.is_file():
        raise ToolError("E002", f"No file at {path}.", param="file",
                        hint="Pass the path of the CV or document as the Candidate gave it.")
    suffix = path.suffix.casefold()
    if suffix not in SUFFIXES:
        raise _unreadable(f"{shown} is a {suffix or 'suffix-less'} file.")
    try:
        if suffix == ".pdf":
            text = _pdf_text(path)
        elif suffix == ".docx":
            text = _docx_text(path)
        else:
            text = path.read_bytes().decode("utf-8-sig")
    except ToolError:
        raise
    except Exception as error:  # a broken file of any kind: never show its content
        raise _unreadable(f"{shown} could not be read ({type(error).__name__}).") from None
    text = text.replace("\r\n", "\n").replace("\x00", "")
    if not text.strip():
        raise _unreadable(f"{shown} holds no text: it may be a scanned image.")
    return text


def _pdf_text(path: Path) -> str:
    from pypdf import PdfReader

    reader = PdfReader(path)
    if reader.is_encrypted:
        raise _unreadable(f"{path.name} is a password-protected PDF.")
    return "\n\n".join((page.extract_text() or "").strip() for page in reader.pages)


_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def _docx_text(path: Path) -> str:
    """The document's paragraphs and tables as Markdown, headers and footers first
    (contact details often sit there)."""
    with zipfile.ZipFile(path) as docx:
        names = docx.namelist()
        parts = [name for name in names
                 if re.fullmatch(r"word/(header|footer)\d*\.xml", name)]
        parts.append("word/document.xml")
        blocks = []
        for name in parts:
            root = ElementTree.fromstring(docx.read(name))
            container = root.find(f"{_W}body")
            blocks += _docx_blocks(root if container is None else container)
    return "\n\n".join(block for block in blocks if block.strip())


def _docx_blocks(container: ElementTree.Element) -> list[str]:
    blocks = []
    for element in container:
        if element.tag == f"{_W}p":
            blocks.append(_docx_paragraph(element))
        elif element.tag == f"{_W}tbl":
            rows = []
            for row in element.iter(f"{_W}tr"):
                cells = [" ".join(_docx_run_text(p) for p in cell.iter(f"{_W}p")).strip()
                         for cell in row.iter(f"{_W}tc")]
                rows.append("| " + " | ".join(cells) + " |")
            blocks.append("\n".join(rows))
    return blocks


def _docx_paragraph(paragraph: ElementTree.Element) -> str:
    text = _docx_run_text(paragraph).strip()
    style_element = paragraph.find(f"{_W}pPr/{_W}pStyle")
    style = (style_element.get(f"{_W}val") or "") if style_element is not None else ""
    level = re.search(r"(?:heading|titre)\s*(\d)", style, re.IGNORECASE)
    if text and level:
        return "#" * min(int(level.group(1)) + 1, 6) + " " + text
    if text and style.casefold() == "title":
        return "# " + text
    if text and (paragraph.find(f"{_W}pPr/{_W}numPr") is not None
                 or "list" in style.casefold()):
        return "- " + text
    return text


def _docx_run_text(paragraph: ElementTree.Element) -> str:
    pieces = []
    for element in paragraph.iter():
        if element.tag == f"{_W}t":
            pieces.append(element.text or "")
        elif element.tag == f"{_W}tab":
            pieces.append("\t")
        elif element.tag in (f"{_W}br", f"{_W}cr"):
            pieces.append(" ")
    return "".join(pieces)


def _unreadable(detail: str) -> ToolError:
    return ToolError(
        "E509", detail, param="file",
        hint="Give a PDF with selectable text, a Word .docx, or a Markdown or text file. "
             "Nothing was written.")


# ---------- the identity note ----------

def _identity(vault: Path, texts: list[str]) -> tuple[dict[str, str], list[str]]:
    """The identity note's values, with the missing keys filled from the files and
    saved. Returns the values and the keys filled (never the values)."""
    path = vault / layout.IDENTITY_NOTE
    front: dict[str, object] = {}
    body = ("# Identity\n\nFilled by read_background from the Candidate's documents. "
            "Check every value, and fix any that is wrong. Only code reads this note.\n")
    if path.is_file():
        try:
            front, body = read_note(path)
        except NoteFormatError:
            # The message can quote the note; never show it.
            raise ToolError("E003", f"{layout.IDENTITY_NOTE} has invalid frontmatter.",
                            param=layout.IDENTITY_NOTE,
                            hint="Fix its properties by hand, then rerun.") from None
    have = {str(key): str(value) for key, value in front.items()
            if value is not None and str(value).strip()}
    found = _found(texts)
    filled = [key for key in FOUND_KEYS if key not in have and key in found]
    if filled:
        write_note(path, {**front, **{key: found[key] for key in filled}}, body)
        have.update({key: found[key] for key in filled})
    missing = [key for key in ("first_name", "last_name") if key not in have]
    if missing:
        raise ToolError(
            "E003", f"No {' or '.join(missing)} in {layout.IDENTITY_NOTE}, and none "
                    "found in the documents.", param=layout.IDENTITY_NOTE,
            data={"identity_filled": filled},
            hint=f"The Candidate adds first_name and last_name to {layout.IDENTITY_NOTE} "
                 "themselves (copy 9-system/profile-template/identity.md if it is "
                 "missing), then rerun. Nothing was written to the background note.")
    return have, filled


def _found(texts: list[str]) -> dict[str, str]:
    """The details the files show, by pattern; the first one found wins."""
    found: dict[str, str] = {}
    for text in texts:
        name = _name(text)
        if name:
            found.setdefault("first_name", name[0])
            found.setdefault("last_name", name[1])
        for key, pattern in (("email", EMAIL), ("address", ADDRESS)):
            match = pattern.search(text)
            if match:
                found.setdefault(key, match.group(0).strip())
        for match in PHONE.finditer(text):
            if sum(char.isdigit() for char in match.group(0)) >= 8:
                found.setdefault("phone", match.group(0).strip())
                break
        for match in URL.finditer(text):
            url = match.group(0).rstrip(".,;:!?")
            host = url.casefold()
            key = ("linkedin" if "linkedin." in host
                   else "github" if "github." in host or "gitlab." in host
                   else "website")
            found.setdefault(key, url)
    return found


_LABELLED_NAME = re.compile(
    r"^\W*(?:name|full name|nom(?: et prénom| complet)?|prénom et nom)\s*:\s*(.+?)\s*$",
    re.IGNORECASE)
_NAME_WORD = re.compile(r"^[^\W\d_][^\W\d_'’\-]*(?:['’\-][^\W\d_]+)*$")
_NOT_NAMES = {
    "curriculum", "vitae", "cv", "resume", "résumé", "profile", "profil", "contact",
    "experience", "expérience", "expériences", "skills", "compétences", "summary",
    "about", "me", "formation", "education", "page", "my", "mon", "parcours",
}


def _name(text: str) -> tuple[str, str] | None:
    """The Candidate's name: a `Name:` line anywhere, else the first short line of
    two to four capitalised words near the top (a CV's header)."""
    lines = [re.sub(r"^[#>*\s]+|[*_\s]+$", "", line).strip().replace("**", "")
             for line in text.splitlines()]
    for line in lines:
        labelled = _LABELLED_NAME.match(line)
        if labelled:
            split = _split_name(labelled.group(1))
            if split:
                return split
    for line in [line for line in lines if line][:8]:
        split = _split_name(line)
        if split:
            return split
    return None


def _split_name(line: str) -> tuple[str, str] | None:
    words = line.split()
    if not 2 <= len(words) <= 4 or len(line) > 40:
        return None
    if not all(_NAME_WORD.match(word) and word[0].isupper() for word in words):
        return None
    if any(word.casefold() in _NOT_NAMES for word in words):
        return None
    capitals = [word for word in words if len(word) > 1 and word.isupper()]
    if capitals and len(capitals) < len(words):  # "DURAND Camille": the surname in capitals
        first = [word for word in words if word not in capitals]
        return " ".join(first), " ".join(capitals)
    return words[0], " ".join(words[1:])


def _check_clean(identity: dict[str, str], sections: list[tuple[str, str]]) -> None:
    combined = "\n".join(f"{name}\n{text}" for name, text in sections)
    leaks = IdentityRedactor(identity).found_in(combined) + leftover_details(combined)
    if leaks:
        # A bug in the patterns: never write or show the text.
        raise RuntimeError(f"anonymised background still holds personal details: "
                           f"{', '.join(leaks)}")


def _parser() -> argparse.ArgumentParser:
    parser = argument_parser("read_background", __doc__)
    parser.add_argument("--file", action="append", required=True, metavar="PATH",
                        help="a CV or career document (PDF, .docx, Markdown or text); "
                             "repeat for several")
    return parser


TOOL = Tool(name="read_background", stage="agent", parser=_parser(), handler=read)


def main() -> None:
    sys.exit(TOOL.main())


if __name__ == "__main__":
    main()
