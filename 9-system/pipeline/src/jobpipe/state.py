"""The local database (9-system/data/state.sqlite): the guarantees notes cannot give.

It holds the URL behind every Posting (so a Posting is never created twice),
the alert emails already turned into Sightings, how many Sightings each
source gave per day (the usual count behind E104), every Posting that has
had an Application (so an Application is never created twice), the send
key of every Draft (so a Draft is never sent twice), every Application
that has had its Follow-up scheduled (so none ever gets a second), and when the
last run that read every search page of a source started (the publication
window of France Travail's next search).
"""

from __future__ import annotations

import sqlite3
import uuid
from datetime import date, timedelta
from pathlib import Path
from jobpipe import layout

DB_PATH = f"{layout.DATA}/state.sqlite"
# How long a command waits for another one's write to the database to end (the
# wrapper runs the source fetches at the same time; each write takes milliseconds).
BUSY_TIMEOUT_S = 30.0
USUAL_COUNT_DAYS = 7

_SCHEMA = """
CREATE TABLE IF NOT EXISTS seen_urls (
    url TEXT PRIMARY KEY,
    posting_id TEXT NOT NULL,
    first_seen TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS processed_emails (
    message_id TEXT PRIMARY KEY,
    source TEXT,
    processed_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS source_counts (
    day TEXT NOT NULL,
    source TEXT NOT NULL,
    sightings INTEGER NOT NULL,
    PRIMARY KEY (day, source)
);
CREATE TABLE IF NOT EXISTS applications (
    posting_id TEXT PRIMARY KEY,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS send_keys (
    posting_id TEXT NOT NULL,
    draft_kind TEXT NOT NULL,
    send_key TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL,
    PRIMARY KEY (posting_id, draft_kind)
);
CREATE TABLE IF NOT EXISTS follow_ups (
    posting_id TEXT PRIMARY KEY,
    scheduled_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS duplicate_checked (
    posting_id TEXT PRIMARY KEY,
    checked_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS complete_reads (
    source TEXT PRIMARY KEY,
    started_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS same_job (
    first_id TEXT NOT NULL,
    second_id TEXT NOT NULL,
    same INTEGER NOT NULL,
    decided_at TEXT NOT NULL,
    PRIMARY KEY (first_id, second_id)
);
"""


class State:
    def __init__(self, vault: Path) -> None:
        path = vault / DB_PATH
        path.parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(path, timeout=BUSY_TIMEOUT_S)
        self._db.executescript(_SCHEMA)

    def close(self) -> None:
        self._db.close()

    def __enter__(self) -> State:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    # Seen URLs
    def posting_for(self, url: str) -> str | None:
        row = self._db.execute(
            "SELECT posting_id FROM seen_urls WHERE url = ?", (url,)
        ).fetchone()
        return row[0] if row else None

    def remember_url(self, url: str, posting_id: str, first_seen: str) -> None:
        with self._db:
            self._db.execute(
                "INSERT OR IGNORE INTO seen_urls VALUES (?, ?, ?)", (url, posting_id, first_seen)
            )

    # Alert emails
    def is_processed(self, message_id: str) -> bool:
        return self._db.execute(
            "SELECT 1 FROM processed_emails WHERE message_id = ?", (message_id,)
        ).fetchone() is not None

    def mark_processed(self, message_id: str, source: str | None, at: str) -> None:
        with self._db:
            self._db.execute(
                "INSERT OR REPLACE INTO processed_emails VALUES (?, ?, ?)",
                (message_id, source, at),
            )

    # Usual counts per source
    def add_sightings(self, day: date, source: str, sightings: int) -> int:
        """Add to the source's count for the day (re-runs add up) and return the total."""
        with self._db:
            self._db.execute(
                "INSERT INTO source_counts VALUES (?, ?, ?) "
                "ON CONFLICT (day, source) DO UPDATE SET sightings = sightings + ?",
                (day.isoformat(), source, sightings, sightings),
            )
        row = self._db.execute(
            "SELECT sightings FROM source_counts WHERE day = ? AND source = ?",
            (day.isoformat(), source),
        ).fetchone()
        return int(row[0])

    def usual_count(self, source: str, day: date) -> float | None:
        """Rolling average over the source's recorded days in the 7 days before this
        one; None without history."""
        rows = self._db.execute(
            "SELECT sightings FROM source_counts WHERE source = ? AND day >= ? AND day < ?",
            (source, (day - timedelta(days=USUAL_COUNT_DAYS)).isoformat(), day.isoformat()),
        ).fetchall()
        if not rows:
            return None
        return sum(int(row[0]) for row in rows) / len(rows)

    # The last run that read every search page, per source
    def last_complete_read(self, source: str) -> str | None:
        """When the source's last run that read every search page started (ISO)."""
        row = self._db.execute(
            "SELECT started_at FROM complete_reads WHERE source = ?", (source,)
        ).fetchone()
        return row[0] if row else None

    def remember_complete_read(self, source: str, started_at: str) -> None:
        with self._db:
            self._db.execute(
                "INSERT OR REPLACE INTO complete_reads VALUES (?, ?)", (source, started_at)
            )

    # Applications (one per Posting)
    def has_application(self, posting_id: str) -> bool:
        return self._db.execute(
            "SELECT 1 FROM applications WHERE posting_id = ?", (posting_id,)
        ).fetchone() is not None

    def remember_application(self, posting_id: str, created_at: str) -> None:
        with self._db:
            self._db.execute(
                "INSERT OR IGNORE INTO applications VALUES (?, ?)", (posting_id, created_at)
            )

    # Send keys (one per Draft, recorded before anything is sent)
    def send_key(self, posting_id: str, draft_kind: str, now: str) -> str:
        """The Draft's send key, created the first time it is asked for."""
        with self._db:
            self._db.execute(
                "INSERT OR IGNORE INTO send_keys VALUES (?, ?, ?, ?)",
                (posting_id, draft_kind, uuid.uuid4().hex, now),
            )
        row = self._db.execute(
            "SELECT send_key FROM send_keys WHERE posting_id = ? AND draft_kind = ?",
            (posting_id, draft_kind),
        ).fetchone()
        return str(row[0])

    # Follow-ups (at most one per Application)
    def has_follow_up(self, posting_id: str) -> bool:
        return self._db.execute(
            "SELECT 1 FROM follow_ups WHERE posting_id = ?", (posting_id,)
        ).fetchone() is not None

    def remember_follow_up(self, posting_id: str, scheduled_at: str) -> None:
        with self._db:
            self._db.execute(
                "INSERT OR IGNORE INTO follow_ups VALUES (?, ?)", (posting_id, scheduled_at)
            )

    # Near-duplicates
    def merge_postings(self, absorbed: str, kept: str) -> None:
        """Every URL behind `absorbed` now leads to `kept`, so a later Sighting of
        it adds its source to the kept Posting."""
        with self._db:
            self._db.execute(
                "UPDATE seen_urls SET posting_id = ? WHERE posting_id = ?", (kept, absorbed)
            )

    def is_duplicate_checked(self, posting_id: str) -> bool:
        return self._db.execute(
            "SELECT 1 FROM duplicate_checked WHERE posting_id = ?", (posting_id,)
        ).fetchone() is not None

    def remember_duplicate_check(self, posting_id: str, at: str) -> None:
        with self._db:
            self._db.execute(
                "INSERT OR IGNORE INTO duplicate_checked VALUES (?, ?)", (posting_id, at)
            )

    def same_job(self, one: str, other: str) -> bool | None:
        """Jev's recorded "same job?" decision on a pair, None when never decided."""
        row = self._db.execute(
            "SELECT same FROM same_job WHERE first_id = ? AND second_id = ?",
            tuple(sorted((one, other))),
        ).fetchone()
        return bool(row[0]) if row else None

    def remember_same_job(self, one: str, other: str, same: bool, at: str) -> None:
        with self._db:
            self._db.execute(
                "INSERT OR REPLACE INTO same_job VALUES (?, ?, ?, ?)",
                (*sorted((one, other)), int(same), at),
            )
