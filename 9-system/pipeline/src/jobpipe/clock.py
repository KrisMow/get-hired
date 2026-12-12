"""The current time, overridable with JOBPIPE_NOW (an ISO datetime) for tests and replays."""

from __future__ import annotations

import os
from datetime import datetime, timezone


def now() -> datetime:
    override = os.environ.get("JOBPIPE_NOW")
    if override:
        moment = datetime.fromisoformat(override)
        return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)
    return datetime.now(timezone.utc)


def iso(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
