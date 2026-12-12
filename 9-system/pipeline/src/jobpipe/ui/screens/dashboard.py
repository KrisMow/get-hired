"""The Dashboard (`/`): the tiles (spec §1).

- Good applications sent: Applications with a sent Draft, beside the goal ring
  (`goal_sent` of 3-settings/ui.md, 10 when unset).
- Today: Drafts to approve (status `to_approve`), Postings to label (`to_triage`,
  no Label yet) and Follow-ups waiting (the current Draft is the Follow-up, not
  sent yet), each with a button to its screen.
- Last run: when it ended, dry run or not, OK or its error code; and when the
  schedule starts the next one (`schedule.time` of 3-settings/run.md).
- The charts (ui/charts.py): Postings per day, routing outcome, funnel, agent cost
  per run, drawn by static/dashboard-charts.js from the figures inlined as JSON.

Under a Profile filter, only the Postings and Applications under that Profile count.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from jobpipe import clock
from jobpipe.errors import ToolError
from jobpipe.settings import load_run_settings
from jobpipe.ui import charts, data
from jobpipe.ui.shell import page, render

router = APIRouter()

FOLLOW_UP_WAITING = frozenset({"drafting", "to_approve", "approved"})


@dataclass(frozen=True)
class Tiles:
    sent: int
    goal: int
    to_approve: int
    to_label: int
    follow_ups: int
    last_run: data.LastRun | None
    next_run: datetime | None  # None: the run settings note has no valid time
    now: datetime

    @property
    def goal_share(self) -> float:
        """How much of the goal is reached, from 0 to 1, for the ring."""
        return min(self.sent / self.goal, 1.0)

    @property
    def next_run_in(self) -> str:
        if self.next_run is None:
            return ""
        minutes = int((self.next_run - self.now).total_seconds() // 60)
        hours, minutes = divmod(minutes, 60)
        return f"{hours}h {minutes:02d}m" if hours else f"{minutes}m"


def tiles(vault: Path, profile: str | None, now: datetime) -> Tiles:
    applications = [front for front in data.applications(vault).values()
                    if data.under_profile(front, profile)]
    postings = [front for front in data.postings(vault).values()
                if data.under_profile(front, profile)]
    try:
        next_run = data.next_run(load_run_settings(vault).schedule_time, now)
    except ToolError:
        next_run = None
    return Tiles(
        sent=sum(data.is_sent(front) for front in applications),
        goal=data.goal_sent(vault),
        to_approve=sum(front.get("status") == "to_approve" for front in applications),
        to_label=sum(front.get("status") == "to_triage" and not front.get("label")
                     for front in postings),
        follow_ups=sum(front.get("current_draft") == "follow_up"
                       and front.get("status") in FOLLOW_UP_WAITING
                       for front in applications),
        last_run=data.last_run(vault),
        next_run=next_run,
        now=now,
    )


@router.get("/", response_class=HTMLResponse)
def dashboard(request: Request) -> HTMLResponse:
    shell = page(request, "dashboard")
    now = clock.now()
    return render(request, "dashboard.html", shell, tiles=tiles(shell.vault, shell.profile, now),
                  charts=charts.dashboard(shell.vault, shell.profile, now))
