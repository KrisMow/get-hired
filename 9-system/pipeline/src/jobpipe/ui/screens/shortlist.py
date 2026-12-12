"""The Shortlist screen (`/shortlist`): the Postings the scorer shortlisted on its own,
with no Manual Triage.

- Tiles: Postings shortlisted directly, those shortlisted in the last 7 days, and
  those still without a Draft to approve (no Application yet, or one being written).
- The table: every Posting with status `shortlisted` that did not come through Triage
  (the Triage sweep records a `shortlisted` event from `triage`; the scorer does not),
  under the Profile filter, newest shortlisted first. Each row shows its fit, priority
  and where its Application stands, linked to the screen that acts on it.
- The side panel of the selected row: the Triage panel (the ad, the Gates, the
  must-haves, the flags, the original ad and Obsidian).

Read-only: the Candidate reviews here, and rejects a bad fit at Approval.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse

from jobpipe import clock, layout
from jobpipe.ui import data
from jobpipe.ui.screens.applications import STATUS_BADGES
from jobpipe.ui.screens.triage import WEEK, Row, _checked, _events, _moment, row
from jobpipe.ui.shell import page, render

router = APIRouter()

SHORTLISTED = "shortlisted"
# Application status -> the screen that acts on it.
ACTED_ON = {"to_approve": "/approvals", "approved": "/applications"}
NO_DRAFT_YET = frozenset({None, "drafting"})


def is_direct(front: dict[str, Any]) -> bool:
    """Shortlisted by its score: status `shortlisted` and no `shortlisted` event from
    the Triage sweep (an `apply` Label)."""
    return front.get("status") == SHORTLISTED and not any(
        event.get("type") == SHORTLISTED and event.get("detail") == "triage"
        for event in _events(front))


def shortlisted_at(front: dict[str, Any]) -> datetime | None:
    """When the scorer shortlisted it: its latest `scored` event that routed it to
    `draft`."""
    moments = [_moment(event.get("ts")) for event in _events(front)
               if event.get("type") == "scored" and event.get("detail") == "draft"]
    found = [moment for moment in moments if moment is not None]
    return max(found) if found else None


@dataclass
class Item:
    posting: Row
    at: datetime | None
    application: str | None  # the Application's status; None: no Application yet
    application_note: str | None

    @property
    def pid(self) -> str:
        return self.posting.pid

    @property
    def badge(self) -> tuple[str, str]:
        if self.application is None:
            return ("no Application yet", "grey")
        return STATUS_BADGES.get(self.application, (self.application, "grey"))

    @property
    def acted_on(self) -> str:
        return ACTED_ON.get(self.application or "", "/applications")


@dataclass(frozen=True)
class Tiles:
    shortlisted: int
    this_week: int
    no_draft_yet: int


def items(vault: Path, profile: str | None) -> list[Item]:
    applications = data.applications(vault)
    found = []
    for stem, front in data.postings(vault).items():
        if not is_direct(front) or not data.under_profile(front, profile):
            continue
        pid = str(front.get("id") or stem)
        application = applications.get(pid)
        found.append(Item(
            posting=row(vault, pid, front), at=shortlisted_at(front),
            application=str(application.get("status") or "") if application else None,
            application_note=f"{layout.APPLICATIONS}/{pid}.md" if application else None,
        ))
    found.sort(key=lambda item: item.posting.first_seen, reverse=True)
    found.sort(key=lambda item: item.at.timestamp() if item.at else 0.0, reverse=True)
    return found


def tiles(found: list[Item], now: datetime) -> Tiles:
    return Tiles(
        shortlisted=len(found),
        this_week=sum(item.at is not None and now - item.at <= WEEK for item in found),
        no_draft_yet=sum(item.application in NO_DRAFT_YET for item in found),
    )


@router.get("/shortlist", response_class=HTMLResponse)
def shortlist(request: Request) -> HTMLResponse:
    shell = page(request, "shortlist")
    found = items(shell.vault, shell.profile)
    wanted = request.query_params.get("row")
    selected = next((item for item in found if item.pid == wanted),
                    found[0] if found else None)
    return render(request, "shortlist.html", shell, rows=found,
                  selected=selected.posting if selected else None,
                  tiles=tiles(found, clock.now()))


@router.get("/shortlist/{pid}/panel", response_class=HTMLResponse)
def panel(request: Request, pid: str) -> HTMLResponse:
    shell = page(request, "shortlist")
    front = data.front(shell.vault, f"{layout.POSTINGS}/{_checked(pid)}.md")
    if front is None:
        raise HTTPException(404, "No such Posting.")
    return render(request, "triage_panel.html", shell, selected=row(shell.vault, pid, front))
