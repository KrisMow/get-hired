"""Locks every pipeline process shares, so commands running at the same time (the
wrapper runs the source fetches in parallel) never write one file over another.

A lock is a file under 9-system/data/locks/, held with flock on Linux and macOS and
msvcrt.locking on Windows. Both are released by the system when the process ends,
so a killed fetch never leaves a lock behind.

Notes: every read-modify-write of a Posting note holds `postings`, and of an
Application note `applications`, for that one note only (read, change, write: never
across a network call or a whole batch). A writer that needs both takes them in
ORDER, postings before applications, so two writers can never wait on each other.

Not reentrant: a process that holds a lock must not ask for it again (flock would
wait for itself forever). Asking again, or taking `postings` while holding
`applications`, raises RuntimeError at once instead of hanging.
"""

from __future__ import annotations

import sys
import threading
from contextlib import AbstractContextManager, contextmanager
from pathlib import Path
from typing import IO, Iterator

from jobpipe import layout

LOCKS_DIR = f"{layout.DATA}/locks"
POSTINGS = "postings"
APPLICATIONS = "applications"
ORDER = (POSTINGS, APPLICATIONS)  # a writer holding both took them in this order

_held = threading.local()  # the locks this thread holds, in the order taken


def postings_lock(vault: Path) -> AbstractContextManager[None]:
    """Held for each read-modify-write of a Posting note."""
    return vault_lock(vault, POSTINGS)


def applications_lock(vault: Path) -> AbstractContextManager[None]:
    """Held for each read-modify-write of an Application note."""
    return vault_lock(vault, APPLICATIONS)


@contextmanager
def vault_lock(vault: Path, name: str) -> Iterator[None]:
    """Hold the vault's lock `name` (waiting for it) for the block."""
    held: list[str] = _held.__dict__.setdefault("names", [])
    _check_order(held, name)
    path = vault / LOCKS_DIR / f"{name}.lock"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+b") as handle:
        _acquire(handle)
        held.append(name)
        try:
            yield
        finally:
            held.remove(name)
            _release(handle)


def _check_order(held: list[str], name: str) -> None:
    if name in held:
        raise RuntimeError(f"the {name} lock is already held here and is not reentrant")
    if name in ORDER and any(other in ORDER and ORDER.index(other) > ORDER.index(name)
                             for other in held):
        raise RuntimeError(f"the {name} lock was asked for while holding {held}: take "
                           "postings before applications")


if sys.platform == "win32":
    import msvcrt

    def _acquire(handle: IO[bytes]) -> None:
        handle.seek(0)
        while True:
            try:  # LK_LOCK tries for 10 seconds, then raises
                msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)
                return
            except OSError:
                continue

    def _release(handle: IO[bytes]) -> None:
        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)

else:
    import fcntl

    def _acquire(handle: IO[bytes]) -> None:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)

    def _release(handle: IO[bytes]) -> None:
        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
