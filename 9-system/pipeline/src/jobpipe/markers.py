"""Markers: a process says "I am doing this" while it does it, so another process
(the web UI) can see it. The run wrapper holds the `run` marker for a whole run; the
UI's runner holds one per job it started.

A marker is a lock file under 9-system/data/locks/ (flock on Linux and macOS,
msvcrt.locking on Windows: the system releases it when the process ends, even
killed) plus a JSON record under 9-system/data/markers/ saying who holds it (PID,
start time in real UTC time, whatever the holder adds). The record stays after the holder ends,
with how it ended when the holder could write it; only the lock says whether it is
still held. A holder may keep its records in another folder (`folder`).

    with markers.hold(vault, "run", {"run_id": ...}) as held:
        if held is None: ...  # another process holds it
        held.update(attempt=2)
    markers.current(vault, "run")   # the record while held, else None
    markers.record(vault, "run")    # the last record, held or not
"""

from __future__ import annotations

import json
import os
import sys
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import IO, Any, Iterator

from jobpipe import layout
from jobpipe.locks import LOCKS_DIR

RECORDS_DIR = f"{layout.DATA}/markers"
# How long `hold` keeps trying when the lock is busy: a reader checking it holds it
# for an instant.
HOLD_WAIT_SECONDS = 2.0
_POLL = 0.05


def now_iso() -> str:
    """The real time now, as the trace writes it: what happened when, not the
    pipeline's (overridable) clock."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def lock_path(vault: Path, name: str) -> Path:
    return vault / LOCKS_DIR / f"{name}.marker.lock"


def record_path(vault: Path, name: str, folder: str = RECORDS_DIR) -> Path:
    return vault / folder / f"{name}.json"


class Held:
    """A marker this process holds: its record can be added to while it runs."""

    def __init__(self, path: Path, values: dict[str, Any]) -> None:
        self.path = path
        self.values = values

    def update(self, **values: Any) -> None:
        self.values.update(values)
        write_record(self.path, self.values)


@contextmanager
def hold(vault: Path, name: str, values: dict[str, Any], wait: float = HOLD_WAIT_SECONDS,
         folder: str = RECORDS_DIR) -> Iterator[Held | None]:
    """Hold the marker `name` for the block, its record `values` plus `pid` and
    `started`. Yields None (and holds nothing) when another process holds it."""
    path = lock_path(vault, name)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+b") as handle:
        deadline = time.monotonic() + wait
        while not _try_lock(handle):
            if time.monotonic() >= deadline:
                yield None
                return
            time.sleep(_POLL)
        try:
            held = Held(record_path(vault, name, folder), {**values, "pid": os.getpid(),
                                      "started": now_iso(), "ended": None})
            held.update()
            yield held
        finally:
            _unlock(handle)


def is_held(vault: Path, name: str) -> bool:
    """Whether a process holds the marker now."""
    path = lock_path(vault, name)
    if not path.is_file():
        return False
    with path.open("a+b") as handle:
        if _try_lock(handle):
            _unlock(handle)
            return False
        return True


def record(vault: Path, name: str, folder: str = RECORDS_DIR) -> dict[str, Any] | None:
    """The marker's last record, held or not; None when there is none or it cannot be
    read right now."""
    try:
        found = json.loads(record_path(vault, name, folder).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None
    return found if isinstance(found, dict) else None


def current(vault: Path, name: str, folder: str = RECORDS_DIR) -> dict[str, Any] | None:
    """The record of the process holding the marker now, or None when none does."""
    if not is_held(vault, name):
        return None
    return record(vault, name, folder) or {}


def write_record(path: Path, values: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    temporary.write_text(json.dumps(values, ensure_ascii=False, indent=2) + "\n",
                         encoding="utf-8", newline="\n")
    os.replace(temporary, path)


if sys.platform == "win32":
    import msvcrt

    def _try_lock(handle: IO[bytes]) -> bool:
        handle.seek(0)
        try:
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            return False
        return True

    def _unlock(handle: IO[bytes]) -> None:
        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)

else:
    import fcntl

    def _try_lock(handle: IO[bytes]) -> bool:
        try:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return False
        return True

    def _unlock(handle: IO[bytes]) -> None:
        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
