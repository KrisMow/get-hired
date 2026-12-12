"""Write a whole Profile folder from a structured payload (the profile-setup skill's output).

Input (a JSON file, or `-` for stdin):
  {"slug": "hybrid",                       # lowercase, one word or hyphenated
   "search": {"target_roles": [...], "keywords": [...], "location": "...",
              "radius_km": 30, "remote": "france" | null, "max_years_required": 5},
   "queries": {"france_travail": [{"domaines": ["M18"], "commune": "31555"}]},  # optional
   "scoring": {<the whole scoring note's properties, as in a Profile's scoring.md>},
   "questions": [{"id", "type", "instructions", "criteria", "version"?}],  # optional
   "cv": {"fr": [{"section": "...", "text": "..."}], "en": [...]},  # CV facts, anonymised
   "notes": "Markdown: what has no other home yet",                  # optional
   "wanted_sources": ["Platform without a scraper", ...],           # optional
   "source": [{"name": "hybrid--research.md", "text": "..."}]}

`--source <note>` (repeatable) adds an original note from its file instead, verbatim and
under its file name, so `source` can be left out of the payload. A path to the identity
note, a secrets file, a Send pack, a CV source or CV PDF (any path in layout.PRIVATE,
the agents' deny rules) is refused.

It writes, in 2-profiles/<slug>/: search.md (with `queries`, and always
`enabled: false`: the Candidate enables the Profile after reviewing it), scoring.md,
jev-questions.md (every question `use: flag`, `version` 1 unless given),
cv/cv_facts--<lang>.md per language, notes.md, wanted-sources.md and source.md
(the original note or notes, verbatim, one section each).

A Profile asked for in the web UI (jobpipe-profiles add) is set up here: once its
notes are written, each CV PDF uploaded for it
(2-profiles/.uploads/<slug>/send/cv--<lang>.pdf) is moved, unopened, to its cv/
folder as cv--<lang>--v1--<today>.pdf (when that language has no CV PDF yet), and its
uploads and request are removed (`uploaded_cvs` lists the languages moved).

Everything is checked before anything is written, by the rules Profile loading uses
(required fields, CV languages, question rules, queries naming known Sources), and
the CV facts must hold no personal detail. A refused payload gives E002, `param`
naming the payload field (such as `search.radius_km`, `cv.de`,
`questions[0]`, `queries.indeed`); nothing is written. An existing Profile folder is
refused unless --replace is given; --replace rewrites only the files above.

The tool reads only its input and the Profile it writes: never the identity note,
CV PDFs or Send packs.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any

from jobpipe import clock, layout
from jobpipe.cv import CvFact, fact_id, facts_body, leftover_details
from jobpipe.cv_files import LANGUAGES
from jobpipe.errors import ToolError
from jobpipe.notes import write_note
from jobpipe.profiles import load_profile
from jobpipe.tool import Success, Tool, argument_parser
from jobpipe.vault import vault_root

Note = tuple[dict[str, Any], str]  # frontmatter, body


def write(args: argparse.Namespace) -> Success:
    vault = vault_root()
    payload = _with_source_files(_read_input(args.input), args.source)
    slug = _slug(payload)
    notes = _notes(payload, slug, clock.iso(clock.now()))
    _check_free(vault, slug, args.replace)
    _check_loads(notes, slug)
    for path, (front, body) in notes.items():
        write_note(vault / path, front, body)
    profile = load_profile(vault, slug)
    if profile.enabled:
        raise RuntimeError(f"Profile {slug} was written enabled")
    uploaded = _take_uploads(vault, slug)
    return Success(
        data={
            "profile": slug,
            "enabled": profile.enabled,
            "written": sorted(notes),
            "cv_languages": sorted(payload["cv"]),
            "questions": len(profile.questions),
            "wanted_sources": len(payload.get("wanted_sources") or []),
            "uploaded_cvs": uploaded,
        },
        checks=["payload_valid", "profile_loads", "profile_paused"],
    )


def _take_uploads(vault: Path, slug: str) -> list[str]:
    """Move the CV PDFs uploaded for the Profile into its cv/ folder (never opened),
    then remove its uploads and request. The languages moved."""
    send = vault / layout.upload_dir(slug) / "send"
    today = clock.now().date().isoformat()
    cv_dir = vault / layout.cv_dir(slug)
    moved = []
    for language in LANGUAGES:
        pdf = send / f"cv--{language}.pdf"
        if not pdf.is_file() or any(cv_dir.glob(f"cv--{language}--*.pdf")):
            continue
        cv_dir.mkdir(parents=True, exist_ok=True)
        shutil.move(str(pdf), cv_dir / f"cv--{language}--v1--{today}.pdf")
        moved.append(language)
    shutil.rmtree(vault / layout.upload_dir(slug), ignore_errors=True)
    (vault / layout.profile_request(slug)).unlink(missing_ok=True)
    return moved


def _read_input(where: str) -> dict[str, Any]:
    try:
        text = sys.stdin.read() if where == "-" else Path(where).read_text(encoding="utf-8")
        payload = json.loads(text)
    except (OSError, json.JSONDecodeError) as error:
        raise ToolError("E002", f"Could not read the Profile JSON: {error}", param="input",
                        hint="Pass a JSON file (or - for stdin) shaped as in the tool's help.")
    if not isinstance(payload, dict):
        raise ToolError("E002", "The Profile payload must be a JSON object.", param="input",
                        hint="Send an object shaped as in the tool's help.")
    return payload


def _with_source_files(payload: dict[str, Any], paths: list[str]
                       ) -> dict[str, Any]:
    """The original notes given as files join the payload's `source`, verbatim, each under
    its file name. The paths the deny rules keep from agents (layout.PRIVATE) are
    refused: copied into source.md they would become readable."""
    if not paths:
        return payload
    originals = payload.get("source")
    if originals is None:
        originals = []
    if not isinstance(originals, list):
        return payload  # refused with the rest of the payload's shape
    return {**payload, "source": [*originals, *(_source_file(path) for path in paths)]}


def _source_file(where: str) -> dict[str, str]:
    path = Path(where)
    if any(layout.is_private(seen.as_posix()) for seen in (path.absolute(), path.resolve())):
        raise ToolError("E002", f"{where} is a private note, not a research note.",
                        param="source", data={"field": "source"},
                        hint="Pass only the research notes to import. The identity note, "
                             "secrets, CV sources, CV PDFs and Send packs are never "
                             "copied. Nothing was written.")
    try:
        return {"name": path.name, "text": path.read_text(encoding="utf-8")}
    except (OSError, UnicodeDecodeError) as error:
        raise ToolError("E002", f"Could not read the original note {where}: {error}",
                        param="source", data={"field": "source"},
                        hint="Pass the research note's path (a UTF-8 Markdown file).")


def _refused(field: str, why: str, **data: Any) -> ToolError:
    return ToolError(
        "E002", f"The Profile payload's `{field}` is refused: {why}.",
        param=field, data={"field": field, **data},
        hint="Fix this field of the payload and send the whole payload again. Nothing "
             "was written.")


def _slug(payload: dict[str, Any]) -> str:
    slug = payload.get("slug")
    if not isinstance(slug, str) or not layout.is_profile_slug(slug):
        raise _refused("slug", "it must be lowercase, one word or hyphenated "
                               "(such as `hybrid` or `ia-btp`)")
    return slug


def _mapping(payload: dict[str, Any], field: str, required: bool = True) -> dict[str, Any]:
    value = payload.get(field)
    if value is None and not required:
        return {}
    if not isinstance(value, dict):
        raise _refused(field, "it must be an object" + ("" if required else " when given"))
    return value


def _notes(payload: dict[str, Any], slug: str, now: str) -> dict[str, Note]:
    search = {**_mapping(payload, "search"), "enabled": False,
              "queries": _mapping(payload, "queries", required=False)}
    if not search["queries"]:
        del search["queries"]
    notes: dict[str, Note] = {
        layout.search_note(slug): (search, _body("Search", "Imported by write_profile. "
                                   "Review it, then set `enabled: true`.")),
        layout.scoring_note(slug): (_mapping(payload, "scoring"),
                                    _body("Scoring", "Imported by write_profile.")),
        layout.jev_questions_note(slug): ({"questions": _questions(payload)},
                                          _body("This Profile's own Jev questions",
                                                "Imported as `flag` questions.")),
        layout.notes_note(slug): ({"imported_at": now}, _text(payload, "notes")),
        layout.wanted_sources_note(slug): (
            {"wanted_sources": _wanted_sources(payload)},
            _body("Wanted sources", "Platforms this Profile's research names that "
                                    "have no scraper yet.")),
        layout.source_note(slug): _source(payload, now),
    }
    for language, facts in _cv(payload).items():
        notes[layout.cv_facts_note(slug, language)] = (
            {"source": "write_profile", "imported_at": now,
             "facts": [fact.as_dict() for fact in facts]},
            facts_body(facts))
    return notes


def _body(title: str, text: str) -> str:
    return f"# {title}\n\n{text}\n"


def _text(payload: dict[str, Any], field: str) -> str:
    value = payload.get(field) or ""
    if not isinstance(value, str):
        raise _refused(field, "it must be Markdown text")
    return value if not value or value.endswith("\n") else value + "\n"


def _questions(payload: dict[str, Any]) -> list[dict[str, Any]]:
    raws = payload.get("questions") or []
    if not isinstance(raws, list):
        raise _refused("questions", "it must be a list of questions")
    questions = []
    for index, raw in enumerate(raws):
        if not isinstance(raw, dict):
            raise _refused(f"questions[{index}]", "each question must be an object",
                           problem="bad_id")
        use = raw.get("use", "flag")
        if use != "flag":
            raise _refused(f"questions[{index}]", "an imported question is a `flag` "
                           "question; it can act as a Gate or weight only once probed",
                           question=raw.get("id"), problem="bad_use")
        questions.append({**raw, "use": "flag", "version": raw.get("version", 1)})
    return questions


def _wanted_sources(payload: dict[str, Any]) -> list[str]:
    wanted = payload.get("wanted_sources") or []
    if not isinstance(wanted, list) or not all(
            isinstance(name, str) and name.strip() for name in wanted):
        raise _refused("wanted_sources", "it must be a list of platform names")
    return [name.strip() for name in wanted]


def _source(payload: dict[str, Any], now: str) -> Note:
    originals = payload.get("source")
    if not isinstance(originals, list) or not originals or not all(
            isinstance(item, dict) and isinstance(item.get("name"), str)
            and item["name"].strip() and isinstance(item.get("text"), str)
            and item["text"].strip() for item in originals):
        raise _refused("source", "it must list each original note as "
                                 '{"name": ..., "text": ...}')
    names = [item["name"].strip() for item in originals]
    sections = [f"## {name}\n\n{item['text'].rstrip()}\n"
                for name, item in zip(names, originals)]
    return {"imported_from": names, "imported_at": now}, "\n".join(sections)


def _cv(payload: dict[str, Any]) -> dict[str, list[CvFact]]:
    cv = _mapping(payload, "cv")
    if not cv:
        raise _refused("cv", "it needs the CV facts of at least one language "
                             f"({', '.join(LANGUAGES)})")
    written = {}
    for language, raws in cv.items():
        at = f"cv.{language}"
        if language not in LANGUAGES:
            raise _refused(at, f"a CV is named by its language, one of {', '.join(LANGUAGES)}")
        if not isinstance(raws, list) or not raws:
            raise _refused(at, "it must list the CV facts, each "
                               '{"section": ..., "text": ...}')
        facts: dict[str, CvFact] = {}
        for index, raw in enumerate(raws):
            fact = _fact(raw, f"{at}[{index}]")
            facts.setdefault(fact.id, fact)
        written[language] = list(facts.values())
    return written


def _fact(raw: Any, at: str) -> CvFact:
    section = raw.get("section", "") if isinstance(raw, dict) else None
    text = raw.get("text") if isinstance(raw, dict) else None
    if not isinstance(text, str) or not text.strip() or not isinstance(section, str):
        raise _refused(f"{at}.text", "each CV fact needs its `text` (and `section` as text)")
    leaks = leftover_details(f"{section}\n{text}")
    if leaks:
        raise _refused(f"{at}.text", "a CV fact holds a personal detail "
                       f"({', '.join(leaks)}); anonymise it with a placeholder such as "
                       "{{EMAIL}}")
    section, text = " ".join(section.split()), " ".join(text.split())
    return CvFact(fact_id(section, text), section, text)


def _check_free(vault: Path, slug: str, replace: bool) -> None:
    folder = layout.profile_dir(slug)
    if (vault / folder).exists() and not replace:
        raise ToolError(
            "E002", f"The Profile {slug} already exists ({folder}).", param="slug",
            data={"field": "slug"},
            hint="Pick another slug, or pass --replace to rewrite the imported notes "
                 "of this Profile (its CVs and other files are kept). Nothing was written.")


def _check_loads(notes: dict[str, Note], slug: str) -> None:
    """Write the notes to a scratch vault and load the Profile there, so the payload is
    checked by exactly the rules every later tool run applies."""
    with tempfile.TemporaryDirectory(prefix="write-profile-") as scratch:
        for path, (front, body) in notes.items():
            write_note(Path(scratch) / path, front, body)
        try:
            load_profile(Path(scratch), slug)
        except ToolError as error:
            raise _from_loading(error, slug) from None


def _from_loading(error: ToolError, slug: str) -> ToolError:
    data = dict(error.data or {})
    field = str(data.get("field") or "")
    if error.param == layout.scoring_note(slug):
        field = f"scoring.{field}"
    elif error.param == layout.search_note(slug) and not field.startswith("queries"):
        field = f"search.{field}"
    data.pop("profile", None)
    data.pop("field", None)
    return _refused(field, error.detail.removeprefix(f"Profile {slug}: ").rstrip("."), **data)


def _parser() -> argparse.ArgumentParser:
    parser = argument_parser("write_profile", __doc__)
    parser.add_argument("--input", default="-", help="JSON file with the Profile, or - for stdin")
    parser.add_argument("--source", action="append", default=[], metavar="NOTE",
                        help="an original research note, kept verbatim in source.md under "
                             "its file name (repeat for a language pair); joins the "
                             "payload's `source`")
    parser.add_argument("--replace", action="store_true",
                        help="rewrite the imported notes of a Profile that already exists")
    return parser


TOOL = Tool(name="write_profile", stage="agent", parser=_parser(), handler=write)


def main() -> None:
    sys.exit(TOOL.main())


if __name__ == "__main__":
    main()
