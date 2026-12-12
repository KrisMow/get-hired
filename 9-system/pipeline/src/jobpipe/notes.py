"""Read and write Markdown notes with YAML frontmatter (UTF-8, LF, atomic replace)."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Callable, Iterable

import yaml

# libyaml's C parser reads the same YAML about 12x faster; fall back where it is not built.
_SafeLoader = getattr(yaml, "CSafeLoader", yaml.SafeLoader)


class NoteFormatError(ValueError):
    pass


def read_note(path: Path) -> tuple[dict[str, Any], str]:
    """Return (frontmatter, body). A note without frontmatter has an empty one."""
    text = path.read_text(encoding="utf-8")
    if not text.startswith("---\n"):
        return {}, text
    end = text.find("\n---", 3)
    if end == -1:
        raise NoteFormatError(f"{path.name}: frontmatter is not closed")
    try:
        front = yaml.load(text[4:end], Loader=_SafeLoader) or {}
    except yaml.YAMLError as error:
        raise NoteFormatError(f"{path.name}: frontmatter is not valid YAML ({error})") from error
    if not isinstance(front, dict):
        raise NoteFormatError(f"{path.name}: frontmatter is not a mapping")
    body = text[end + 4:]
    return front, body[1:] if body.startswith("\n") else body


def write_note(path: Path, front: dict[str, Any], body: str) -> None:
    dumped = yaml.safe_dump(front, allow_unicode=True, sort_keys=False, width=1000)
    text = f"---\n{dumped}---\n{body}"
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(text, encoding="utf-8", newline="\n")
    os.replace(temporary, path)


def rebase(
    path: Path, read: tuple[dict[str, Any], str], changed: tuple[dict[str, Any], str],
) -> tuple[dict[str, Any], str]:
    """The note as it is on disk now, with the changes a writer made since it `read` it:
    the properties it set or removed, the events it appended and its body when it
    rewrote it. Every other property keeps the value on disk, so a change another
    process made in between (a decision from the UI) is kept. Called under the note's
    lock (jobpipe.locks) by a writer that read the note long before (a network call,
    a whole batch) and must not hold the lock all that time."""
    (before, body_before), (after, body) = read, changed
    current, current_body = read_note(path)
    merged = dict(current)
    for key, value in after.items():
        if key != "events" and (key not in before or before[key] != value):
            merged[key] = value
    for key in before:
        if key not in after:
            merged.pop(key, None)
    old_events = list(before.get("events") or [])
    new_events = list(after.get("events") or [])
    if new_events[:len(old_events)] == old_events:
        added = new_events[len(old_events):]
        if added:
            merged["events"] = [*(current.get("events") or []), *added]
    elif "events" in after:
        merged["events"] = new_events
    return merged, body if body != body_before else current_body


def check_note(
    path: Path, fields: Iterable[str], kind: str, found_in: Callable[[str], list[str]],
) -> dict[str, Any]:
    """Output check for a note a tool wrote: it has every field of its schema and
    holds no personal detail (`found_in` names the ones it finds). Returns its
    frontmatter for the caller's own checks."""
    text = path.read_text(encoding="utf-8")
    front, _ = read_note(path)
    missing = [key for key in fields if key not in front]
    if missing:
        raise RuntimeError(f"{path.name} breaks the {kind} schema: missing {missing}")
    leaked = found_in(text)
    if leaked:
        raise RuntimeError(f"{path.name} contains personal details: {leaked}")
    return front


def event(ts: str, kind: str, detail: str) -> dict[str, str]:
    """One entry of a note's `events` list."""
    return {"ts": ts, "type": kind, "detail": detail}


def append_event(front: dict[str, Any], ts: str, kind: str, detail: str) -> None:
    """Add an event to the end of a note's `events` list (created if missing)."""
    front["events"] = [*(front.get("events") or []), event(ts, kind, detail)]
