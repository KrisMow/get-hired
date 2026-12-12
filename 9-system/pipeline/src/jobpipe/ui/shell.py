"""The page shell every screen renders into (templates/base.html).

A screen's route builds its Page with `page(request, "<screen key>")` and answers
`render(request, "<screen>.html", that_page, **context)`. The template extends
base.html and fills `content`; it gets `page` (the Page below) and its own context.
The Page carries the Profile filter: `page.profile` is the chosen slug or None (All),
and `page.href(path)` keeps it on every link.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlencode

from fastapi import Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from jobpipe.ui import data

TEMPLATES = Jinja2Templates(directory=Path(__file__).parent / "templates")


def local_time(moment: datetime, style: str = "day") -> str:
    """A moment in local time: `day` "Sun 29 Nov, 07:30", `time` "07:30"."""
    local = moment.astimezone()
    return f"{local:%H:%M}" if style == "time" else f"{local:%a %d %b, %H:%M}"


TEMPLATES.env.filters["local_time"] = local_time


@dataclass(frozen=True)
class Screen:
    key: str
    title: str
    path: str
    icon: str  # an icon name of templates/icons.html


# The sidebar, in order.
SCREENS = (
    Screen("dashboard", "Dashboard", "/", "grid"),
    Screen("runs", "Runs", "/runs", "play"),
    Screen("shortlist", "Shortlist", "/shortlist", "star"),
    Screen("triage", "Manual Triage", "/triage", "pulse"),
    Screen("approvals", "Approvals", "/approvals", "check"),
    Screen("applications", "Applications", "/applications", "case"),
    Screen("sources", "Sources", "/sources", "db"),
    Screen("profiles", "Profiles", "/profiles", "person"),
    Screen("settings", "Settings", "/settings", "gear"),
)
SCREEN_BY_KEY = {screen.key: screen for screen in SCREENS}


@dataclass(frozen=True)
class Page:
    """What base.html needs, and the helpers every screen's template uses."""

    vault: Path
    screen: Screen
    path: str  # the request's path, for the filter form
    profile: str | None  # the Profile filter; None: All
    profiles: list[data.ProfileItem]
    sources: list[data.SourceItem]
    status: data.Status

    @property
    def screens(self) -> tuple[Screen, ...]:
        return SCREENS

    def href(self, path: str, **params: str | int | None) -> str:
        """A link to a UI path that keeps the Profile filter (and adds `params`)."""
        query = {"profile": self.profile, **params}
        kept = {key: value for key, value in query.items() if value not in (None, "")}
        return f"{path}?{urlencode(kept)}" if kept else path

    def obsidian(self, note: str) -> str:
        """An obsidian://open link to a vault-relative note (.md may be left out)."""
        return obsidian_url(self.vault, note)


def obsidian_url(vault: Path, note: str) -> str:
    """obsidian://open?vault=<vault folder name>&file=<path>. A link only: private
    files may be linked, never read."""
    return (f"obsidian://open?vault={quote(vault.name, safe='')}"
            f"&file={quote(note, safe='')}")


def profile_filter(request: Request, profiles: list[data.ProfileItem]) -> str | None:
    """`?profile=<slug>` when it names a Profile of the vault; All otherwise."""
    chosen = request.query_params.get("profile")
    return chosen if chosen in {item.slug for item in profiles} else None


def page(request: Request, screen: str) -> Page:
    vault: Path = request.app.state.vault
    profiles, profile_problem = data.profiles(vault)
    sources, source_problem = data.sources(vault)
    status = data.status(vault)
    problems = [problem for problem in (profile_problem, source_problem) if problem]
    if problems:
        status = data.Status(status.dry_run, status.kill_switch,
                             (*status.problems, *problems))
    return Page(vault=vault, screen=SCREEN_BY_KEY[screen], path=request.url.path,
                profile=profile_filter(request, profiles), profiles=profiles,
                sources=sources, status=status)


def render(request: Request, template: str, shell: Page, **context: Any) -> HTMLResponse:
    """The template with `page` and `context`: a full page when it extends base.html,
    an HTMX fragment when it does not."""
    return TEMPLATES.TemplateResponse(request, template, {"page": shell, **context})
