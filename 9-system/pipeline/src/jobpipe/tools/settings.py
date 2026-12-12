"""Change one setting the Candidate could type in a settings note, as the web UI's
switches and fields do.

  jobpipe-settings set <note> <key> <value>

Only these, the note given by its vault path:

  3-settings/run.md               dry_run (true|false), schedule.time ("HH:MM"),
                                  agent (a supported Harness: claude, codex, gemini),
                                  agent_privacy (enforced|unenforced),
                                  models.<agent> (a model name, for claude, codex or
                                  gemini: the program's own --model value)
  3-settings/sources.md           sources.<source>.enabled (true|false), for a Source the
                                  note lists; sources.<board>.max_offers and
                                  sources.<board>.max_pages (whole numbers), for a job
                                  board (France Travail: max_offers only)
  3-settings/jev.md               jev.enabled (true|false)
  3-settings/ui.md                goal_sent (a whole number; the note is made if missing)
  2-profiles/<slug>/search.md     enabled (true|false: false pauses the Profile)
  2-profiles/<slug>/scoring.md    weights.must_cov, salary.weight,
                                  salary.target_net_monthly, thresholds.archive,
                                  thresholds.shortlist, esn_penalty (numbers; the two weights from 0 to 1),
                                  salary.enabled (true|false)

The value is typed from the key. The changed note is checked by the loader the pipeline
uses (jobpipe.settings) on a copy before it replaces the note, so a value the pipeline
would refuse is refused here (E003, the loader's own detail) and the note is untouched.

Only the setting's own line changes: the value is replaced in place, after it any
comment, and a key the note leaves out is added under its parent. The body, every other
property, their order, quoting and comments stay as written (a YAML dump would rewrite
them: unquote "07:30", unfold [M18], drop comments). A setting written in a form that
cannot be changed on its own line (a flow mapping such as `thresholds: {…}`) is refused
(E005): change it in Obsidian. Asking for the value the note already holds changes
nothing (`changed: false`). It does not reinstall the schedule after a new
schedule.time: `reinstall_schedule: true` says to run `jobpipe-schedule install`.

Settings notes are written by the Candidate in Obsidian and by this command only; the
`settings` lock keeps two of these commands from losing each other's change, and the
note is read and replaced at once (atomic), never across a wait.

E002 for any other note, key or a value of the wrong type; E003 for a value the
pipeline's loader refuses, or a missing settings note; E005 for a setting that cannot be
changed on its own line.
"""

from __future__ import annotations

import argparse
import copy
import math
import os
import re
import sys
import tempfile
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import Any, Callable, Iterable

import yaml

from jobpipe import layout, settings
from jobpipe.errors import ToolError
from jobpipe.harness import HARNESSES, PRIVACY_CHOICES
from jobpipe.locks import vault_lock
from jobpipe.notes import NoteFormatError, read_note
from jobpipe.tool import Success, Tool, argument_parser
from jobpipe.vault import vault_root

LOCK = "settings"
NOTHING_SAVED = "Nothing was saved."
_TIME = re.compile(r"^[0-9]{1,2}:[0-9]{2}$")
_INT = re.compile(r"^[+-]?[0-9]+$")
# A model name as the agent programs take it: sonnet, gpt-6.2-sol, gemini-2.5-flash.
_MODEL = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/@-]*$")
_NUMBER = re.compile(r"^[+-]?([0-9]+(\.[0-9]*)?|\.[0-9]+)$")
_SCALAR_LINE = r"^(?P<lead> *{key}:)(?P<value>[^#]*?)(?P<comment>\s+#.*)?$"
_UI_BODY = """
# Web UI

Settings of the web UI (`jobpipe-ui`), which runs beside Obsidian.

- `goal_sent`: how many good applications you aim to send. The Dashboard shows it
  in the ring beside the count of Applications sent. A whole number, 10 when unset.
"""

Kind = str  # "bool", "int", "number", "time", "model", or a choice: "one of a|b|c"
Checker = Callable[[Path], object]
CHOICE = "one of "


@dataclass(frozen=True)
class Target:
    """An allowed setting: its note, its key, its type and the loader that checks it."""

    note: str
    key: str
    kind: Kind
    check: Checker


SCORING_KEYS = ("weights.must_cov", "salary.weight", "salary.target_net_monthly",
                "thresholds.archive", "thresholds.shortlist", "esn_penalty")
# Scoring weights: shares from 0 to 1 (the thresholds are the loader's to check).
FRACTION_KEYS = ("weights.must_cov", "salary.weight")
# Sources whose limits the sources note sets; France Travail reads no listing pages.
_LIMITS = {source: ("max_offers",) if source == "france_travail"
           else ("max_offers", "max_pages") for source in settings.QUERY_SOURCES}


def run(args: argparse.Namespace) -> Success:
    vault = vault_root()
    target = _target(vault, args.note, args.key)
    value = _typed(target, args.value)
    path = vault / target.note
    with vault_lock(vault, LOCK):
        text = _read(vault, target)
        front = _front(text, target)
        old = _get(front, target.key)
        changed = not _same(old, value)
        if changed:
            new_text = _edited(text, front, target, value)
            _check(target, new_text, text)
            _replace(path, new_text)
            _check_written(path, front, target, value)
    return Success(
        data={"note": target.note, "key": target.key, "old": old, "new": value,
              "changed": changed,
              "reinstall_schedule": changed and target.key == "schedule.time"},
        checks=["value_typed_from_key", "checked_by_pipeline_loader",
                "only_the_setting_changed"],
    )


# ---------- What may be set ----------

def _target(vault: Path, note: str, key: str) -> Target:
    allowed = _allowed(vault)
    if note not in allowed:
        raise ToolError(
            "E002", f"{note} is not a settings note jobpipe-settings can change.",
            param="note",
            hint=_unknown_note_hint(vault, note) + " " + NOTHING_SAVED)
    keys = allowed[note]
    if key not in keys:
        raise ToolError(
            "E002", f"{key} cannot be set in {note} by jobpipe-settings.", param="key",
            data={"allowed": sorted(keys)},
            hint=f"Set one of {', '.join(sorted(keys))}; change anything else in "
                 f"Obsidian. {NOTHING_SAVED}")
    return keys[key]


def _allowed(vault: Path) -> dict[str, dict[str, Target]]:
    def targets(note: str, kinds: dict[str, Kind], check: Checker) -> dict[str, Target]:
        return {key: Target(note, key, kind, check) for key, kind in kinds.items()}

    allowed = {
        settings.RUN_NOTE: targets(settings.RUN_NOTE, {
            "dry_run": "bool", "schedule.time": "time",
            "agent": _choice(HARNESSES), "agent_privacy": _choice(PRIVACY_CHOICES),
            **{f"models.{name}": "model" for name in HARNESSES}},
            settings.load_run_settings),
        settings.JEV_NOTE: targets(settings.JEV_NOTE, {"jev.enabled": "bool"},
                                   settings.load_jev_settings),
        settings.UI_NOTE: targets(settings.UI_NOTE, {"goal_sent": "int"},
                                  settings.load_ui_settings),
        settings.SOURCES_NOTE: targets(settings.SOURCES_NOTE, _source_keys(vault),
                                       _check_sources),
    }
    for slug in layout.profile_slugs(vault):
        allowed[layout.search_note(slug)] = targets(
            layout.search_note(slug), {"enabled": "bool"},
            partial(settings.load_search, profile=slug))
        allowed[layout.scoring_note(slug)] = targets(
            layout.scoring_note(slug),
            {**dict.fromkeys(SCORING_KEYS, "number"), "salary.enabled": "bool"},
            partial(settings.load_scoring, profile=slug))
    return allowed


def _source_keys(vault: Path) -> dict[str, Kind]:
    """The keys of each Source the sources note lists (read leniently: the loader
    checks the note once it is changed)."""
    path = vault / settings.SOURCES_NOTE
    try:
        front, _ = read_note(path) if path.is_file() else ({}, "")
    except NoteFormatError:
        front = {}
    sources = front.get("sources")
    keys: dict[str, Kind] = {}
    for name in sources if isinstance(sources, dict) else {}:
        if not isinstance(name, str):
            continue
        keys[f"sources.{name}.enabled"] = "bool"
        for limit in _LIMITS.get(name, ()):
            keys[f"sources.{name}.{limit}"] = "int"
    return keys


def _check_sources(vault: Path) -> None:
    """The sources note as the run reads it, every job board's limits included."""
    sources = settings.load_sources(vault)
    for name in sources.config:
        if name == "france_travail":
            settings.france_travail_max_offers(sources)
        elif name in _LIMITS:
            settings.board_limits(sources, name)


def _unknown_note_hint(vault: Path, note: str) -> str:
    parts = note.split("/")
    if (len(parts) == 3 and parts[0] == layout.PROFILES
            and parts[2] in ("search.md", "scoring.md")
            and not layout.is_profile(vault, parts[1])):
        known = ", ".join(layout.profile_slugs(vault)) or "none"
        return f"There is no Profile {parts[1]} (Profiles: {known})."
    return (f"Pass one of {settings.RUN_NOTE}, {settings.SOURCES_NOTE}, "
            f"{settings.JEV_NOTE}, {settings.UI_NOTE}, or a Profile's "
            f"{layout.PROFILES}/<slug>/search.md or scoring.md.")


def _choice(values: Iterable[str]) -> Kind:
    return CHOICE + "|".join(values)


def _typed(target: Target, given: str) -> Any:
    text = given.strip()
    if target.kind.startswith(CHOICE):
        choices = target.kind[len(CHOICE):].split("|")
        if text not in choices:
            raise _bad_value(target, given, " or ".join(choices))
        return text
    if target.kind == "bool":
        if text not in ("true", "false"):
            raise _bad_value(target, given, "true or false")
        return text == "true"
    if target.kind == "int":
        if not _INT.match(text):
            raise _bad_value(target, given, "a whole number")
        return int(text)
    if target.kind == "number":
        if not _NUMBER.match(text) or not math.isfinite(float(text)):
            raise _bad_value(target, given, "a number such as 0.35 or 2000")
        number = int(text) if _INT.match(text) else float(text)
        if target.key in FRACTION_KEYS and not 0 <= number <= 1:
            raise _bad_value(target, given, "a number from 0 to 1")
        return number
    if target.kind == "model":
        if not _MODEL.match(text):
            raise _bad_value(target, given, "a model name such as sonnet or gpt-6.2-sol")
        return text
    if not _TIME.match(text):
        raise _bad_value(target, given, 'a time as "HH:MM", such as 07:30')
    return text


def _bad_value(target: Target, given: str, wanted: str) -> ToolError:
    return ToolError("E002", f"{target.key} must be {wanted}, not {given!r}.",
                     param="value", hint=f"Pass {wanted}. {NOTHING_SAVED}")


# ---------- Reading and editing the note ----------

def _read(vault: Path, target: Target) -> str:
    """The note's text; "" for the UI note, made when missing. Any other missing note
    is the loader's E003."""
    path = vault / target.note
    if not path.is_file():
        if target.note == settings.UI_NOTE:
            return ""
        target.check(vault)
        raise ToolError("E003", f"Settings note {target.note} is missing.",
                        param=target.note)
    return path.read_text(encoding="utf-8")


def _front(text: str, target: Target) -> dict[str, Any]:
    if not text.startswith("---\n"):
        return {}
    end = text.find("\n---", 3)
    try:
        front = yaml.safe_load(text[4:end]) if end != -1 else None
    except yaml.YAMLError:
        front = None
    if not isinstance(front, dict):
        raise ToolError(
            "E003", f"Settings note {target.note} has properties that cannot be read.",
            param=target.note,
            hint=f"Fix the properties of {target.note} in Obsidian, then try again. "
                 f"{NOTHING_SAVED}")
    return front


def _get(front: dict[str, Any], key: str) -> Any:
    value: Any = front
    for part in key.split("."):
        if not isinstance(value, dict):
            return None
        value = value.get(part)
    return value


def _same(old: Any, new: Any) -> bool:
    return isinstance(old, bool) == isinstance(new, bool) and old == new


def _edited(text: str, front: dict[str, Any], target: Target, value: Any) -> str:
    """The note with only the setting's line changed (or added), checked to parse to
    the old properties with that one value changed."""
    rendered = _render(value)
    if not text.startswith("---\n"):
        body = text or _UI_BODY
        new_text = "---\n" + "\n".join(_new_lines(target.key.split("."), 0, rendered)) \
            + "\n---\n" + body
    else:
        end = text.find("\n---", 3)
        lines = text[4:end].split("\n")
        new_lines = _set_line(lines, target.key.split("."), rendered, target)
        new_text = "---\n" + "\n".join(new_lines) + text[end:]
    expected = copy.deepcopy(front)
    _put(expected, target.key, value)
    if _front_of(new_text) != expected:
        raise _not_line_by_line(target)
    return new_text


def _render(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        shown = repr(value)
        if "e" in shown or "." not in shown:  # YAML reads 1e-05 as text
            shown = f"{value:.12f}".rstrip("0")
            shown = shown + "0" if shown.endswith(".") else shown
        return shown
    return f'"{value}"'


def _set_line(lines: list[str], path: list[str], rendered: str,
              target: Target) -> list[str]:
    """Find each part of the dotted key among the children of the one before; replace
    the value on the last one's line, or add the missing parts under the deepest one
    found."""
    start, stop, parent_indent = 0, len(lines), -1
    for depth, part in enumerate(path):
        found = _child(lines, start, stop, parent_indent, part)
        if found is None:
            indent = _child_indent(lines, start, stop, parent_indent)
            at = _block_end(lines, start, stop)
            return lines[:at] + _new_lines(path[depth:], indent, rendered) + lines[at:]
        line, indent = found
        if depth == len(path) - 1:
            match = re.match(_SCALAR_LINE.format(key=re.escape(part)), lines[line])
            if match is None or not match.group("value").strip():
                raise _not_line_by_line(target)
            comment = match.group("comment") or ""
            return [*lines[:line], f"{match.group('lead')} {rendered}{comment}",
                    *lines[line + 1:]]
        start, stop, parent_indent = line + 1, _end_of(lines, line, indent, stop), indent
    raise _not_line_by_line(target)


def _content(line: str) -> bool:
    stripped = line.strip()
    return bool(stripped) and not stripped.startswith("#")


def _indent(line: str) -> int:
    return len(line) - len(line.lstrip(" "))


def _child(lines: list[str], start: int, stop: int, parent_indent: int,
           key: str) -> tuple[int, int] | None:
    """The line of `key` among the direct children of a mapping (start..stop)."""
    indent = _child_indent(lines, start, stop, parent_indent)
    pattern = re.compile(rf"^ {{{indent}}}{re.escape(key)}:(\s|$)")
    for index in range(start, stop):
        if pattern.match(lines[index]):
            return index, indent
    return None


def _child_indent(lines: list[str], start: int, stop: int, parent_indent: int) -> int:
    for index in range(start, stop):
        if _content(lines[index]) and not lines[index].lstrip().startswith("- "):
            return _indent(lines[index])
    return parent_indent + 2 if parent_indent >= 0 else 0


def _end_of(lines: list[str], line: int, indent: int, stop: int) -> int:
    """Where the block of the key on `line` ends: the next line as little indented
    that is not an item of its list."""
    for index in range(line + 1, stop):
        text = lines[index]
        if _content(text) and (_indent(text) < indent or (
                _indent(text) == indent and not text.lstrip().startswith("-"))):
            return index
    return stop


def _block_end(lines: list[str], start: int, stop: int) -> int:
    """After the last content line of a block (trailing blank lines stay after)."""
    last = start
    for index in range(start, stop):
        if _content(lines[index]):
            last = index + 1
    return last


def _new_lines(path: list[str], indent: int, rendered: str) -> list[str]:
    *parents, last = path
    lines = [" " * (indent + 2 * depth) + f"{part}:" for depth, part in enumerate(parents)]
    return [*lines, " " * (indent + 2 * len(parents)) + f"{last}: {rendered}"]


def _put(front: dict[str, Any], key: str, value: Any) -> None:
    *parents, last = key.split(".")
    target = front
    for part in parents:
        if not isinstance(target.get(part), dict):
            target[part] = {}
        target = target[part]
    target[last] = value


def _front_of(text: str) -> Any:
    end = text.find("\n---", 3)
    try:
        return yaml.safe_load(text[4:end]) or {}
    except yaml.YAMLError:
        return None


def _not_line_by_line(target: Target) -> ToolError:
    return ToolError(
        "E005", f"{target.key} in {target.note} is written in a form jobpipe-settings "
                "cannot change on its own line.",
        param="key",
        hint=f"Change {target.key} in Obsidian. {NOTHING_SAVED}")


# ---------- Checking and saving ----------

def _check(target: Target, new_text: str, old_text: str) -> None:
    """The pipeline's own loader on a copy of the changed note: E003 in its words."""
    try:
        _load_copy(target, new_text)
    except ToolError as refused:
        already = old_text and _refuses(target, old_text)
        raise ToolError(
            "E003", refused.detail, param=target.key, data=refused.data,
            hint=(f"{target.note} was already refused before this change: fix it in "
                  f"Obsidian first. {NOTHING_SAVED}" if already else
                  f"Pick a value the detail allows. {NOTHING_SAVED}")) from refused


def _refuses(target: Target, text: str) -> bool:
    try:
        _load_copy(target, text)
    except ToolError:
        return True
    return False


def _load_copy(target: Target, text: str) -> None:
    with tempfile.TemporaryDirectory(prefix="jobpipe-settings-") as folder:
        copy_path = Path(folder) / target.note
        copy_path.parent.mkdir(parents=True, exist_ok=True)
        copy_path.write_text(text, encoding="utf-8", newline="\n")
        target.check(Path(folder))


def _replace(path: Path, text: str) -> None:
    """Atomic: the note is the old one or the new one, never half written."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(text, encoding="utf-8", newline="\n")
    os.replace(temporary, path)


def _check_written(path: Path, before: dict[str, Any], target: Target, value: Any) -> None:
    """Output check: the note on disk holds the old properties with only this one
    changed."""
    front, _ = read_note(path)
    expected = copy.deepcopy(before)
    _put(expected, target.key, value)
    if front != expected:
        raise RuntimeError(f"{target.note}: more than {target.key} changed")


def _parser() -> argparse.ArgumentParser:
    parser = argument_parser("settings", __doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    set_one = actions.add_parser("set", help="change one allowed setting")
    set_one.add_argument("note", help="the settings note, e.g. 3-settings/run.md")
    set_one.add_argument("key", help="the dotted key, e.g. schedule.time")
    set_one.add_argument("value")
    return parser


TOOL = Tool(name="settings", stage="agent", parser=_parser(), handler=run)


def main() -> None:
    sys.exit(TOOL.main())


if __name__ == "__main__":
    main()
