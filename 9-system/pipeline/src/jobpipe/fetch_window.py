"""How many days back a fetch looks, when the Candidate asks for a number.

Each fetch has its own window when none is asked: France Travail the days since its
last complete read, rounded up to the site's 1, 3, 7 or 14 (14 at first);
jobpipe-fetch-alerts the sources note's `alerts.lookback_days` (14); the job boards
none (they page until a listing shows only known jobs). `--days N` on a fetch, or on
jobpipe-run (which hands it to its fetches as JOBPIPE_FETCH_DAYS), replaces that:

- France Travail asks for the site's smallest window of at least N days (14 at most);
- the alert fetch reads the emails of the last N days;
- a job board skips a job published more than N days ago (a job with no publication
  date is kept).

    parser = argument_parser("fetch_x", __doc__)
    add_days_argument(parser)
    ...
    days = asked_days(args)   # None: the fetch's own window
"""

from __future__ import annotations

import argparse
import os
from datetime import date, timedelta
from typing import Any

FETCH_DAYS_ENV = "JOBPIPE_FETCH_DAYS"
MAX_DAYS = 90
# The choices the web UI offers (blank: the fetch's own window).
DAY_CHOICES = (1, 3, 7, 14, 30)


def days_value(text: str) -> int:
    """A number of days, 1 to MAX_DAYS (argparse type)."""
    try:
        days = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"not a whole number of days: {text!r}") from None
    if not 1 <= days <= MAX_DAYS:
        raise argparse.ArgumentTypeError(f"days must be from 1 to {MAX_DAYS}, not {days}")
    return days


def add_days_argument(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--days", type=days_value, default=None,
        help=f"look this many days back (1 to {MAX_DAYS}) instead of the fetch's own "
             f"window; also read from {FETCH_DAYS_ENV}")


def asked_days(args: argparse.Namespace) -> int | None:
    """The days asked by --days, else by JOBPIPE_FETCH_DAYS; None when neither asks.
    A JOBPIPE_FETCH_DAYS that is not a valid number of days is ignored."""
    given = getattr(args, "days", None)
    if given is not None:
        return int(given)
    text = os.environ.get(FETCH_DAYS_ENV, "").strip()
    if not text:
        return None
    try:
        return days_value(text)
    except argparse.ArgumentTypeError:
        return None


def too_old(published: Any, today: date, days: int | None) -> str | None:
    """Why a job published on `published` (ISO date text) falls before the window, or
    None when it is inside, the window is not asked, or the date is unknown."""
    if days is None:
        return None
    try:
        when = date.fromisoformat(str(published or "")[:10])
    except ValueError:
        return None
    if when < today - timedelta(days=days):
        return f"published {when.isoformat()}, before the {days}-day window"
    return None
