"""The Settings screen (`/settings`, spec §8).

- Run: the dry run switch, the schedule time (saving a new one offers Reinstall the
  schedule: the runner's `schedule` job, `jobpipe-schedule install`), the model each
  agent program runs (`models.<agent>`) and the caps, read-only, from run_limits.
- Scoring, per Profile (a Profile select; the Profile filter's by default): the
  numbers of its scoring note the Candidate tunes.
- Jev: `jev.enabled` (off: every Posting waits in Triage).

The values shown are the vault's, read leniently (a note the pipeline refuses still
shows; the header names the problem). Each change is one `jobpipe-settings set` call,
answered with its card drawn again from the vault and a notice: "Saved to <note>", or
the loader's detail and hint (the note is then untouched).
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse

from jobpipe import layout, settings
from jobpipe.harness import HARNESSES
from jobpipe.run_limits import Limits
from jobpipe.ui import data
from jobpipe.ui.commands import CommandResult, run_command
from jobpipe.ui.runner import JobRefused, JobState, for_app
from jobpipe.ui.shell import Page, page, render

router = APIRouter()

CARDS = ("run", "scoring", "jev")
SCHEDULE_JOB = "schedule"
POLL = "every 1s"


@dataclass(frozen=True)
class Field:
    key: str
    label: str
    help: str
    value: Any
    slider: bool  # a 0 to 1 value, shown as a slider
    unit: str = ""


@dataclass(frozen=True)
class AgentModel:
    """One agent program's row: the model it runs, as `models.<name>` sets it."""
    name: str
    title: str
    value: str  # "": the note sets none, so it runs `default`
    default: str
    in_use: bool  # `agent:` names it


@dataclass(frozen=True)
class Notice:
    ok: bool
    text: str
    hint: str = ""


@dataclass(frozen=True)
class Reinstall:
    """The schedule job's state, for the Run card."""
    running: bool
    ok: bool | None  # None: not run yet
    code: str | None
    detail: str


SCORING_FIELDS = (
    ("weights.must_cov", "Must-haves met", "How much meeting the ad's must-haves counts "
     "in the score.", True, ""),
    ("salary.weight", "Pay", "How much pay counts, next to the must-haves.", True, ""),
    ("salary.target_net_monthly", "Pay target", "Net a month that gets full marks.", False,
     "€ net/month"),
    ("thresholds.archive", "Archive below", "A score below this archives the Posting.",
     True, ""),
    ("thresholds.shortlist", "Shortlist at", "A priority at or above this shortlists it "
     "and writes a Draft.", True, ""),
    ("esn_penalty", "ESN penalty", "Taken off an ESN Posting's priority, never off its "
     "score.", True, ""),
)


# ---------- Pages and fragments ----------

@router.get("/settings", response_class=HTMLResponse)
def view(request: Request, scoring: str | None = None) -> HTMLResponse:
    shell = page(request, "settings")
    return render(request, "settings.html", shell,
                  **_context(request, shell, scoring_slug(shell, scoring)))


@router.get("/settings/scoring", response_class=HTMLResponse)
def scoring_fragment(request: Request, scoring: str | None = None) -> HTMLResponse:
    shell = page(request, "settings")
    return render(request, "settings_scoring.html", shell,
                  **_context(request, shell, scoring_slug(shell, scoring)))


@router.post("/settings/set", response_class=HTMLResponse)
def set_setting(request: Request, note: Annotated[str, Form()], key: Annotated[str, Form()],
                value: Annotated[str, Form()] = "", card: Annotated[str, Form()] = "run",
                scoring: Annotated[str | None, Form()] = None) -> HTMLResponse:
    vault: Path = request.app.state.vault
    result = run_command(vault, "jobpipe-settings", "set", note, key, value)
    shell = page(request, "settings")  # after the change: the header shows it
    context = _context(request, shell, scoring_slug(shell, scoring))
    context["notice"] = notice(result)
    context["offer_reinstall"] = bool(result.ok and (result.data or {}).get(
        "reinstall_schedule"))
    card = card if card in CARDS else "run"
    return render(request, "settings_saved.html", shell, card=card, **context)


@router.post("/settings/reinstall", response_class=HTMLResponse)
def reinstall(request: Request) -> HTMLResponse:
    shell = page(request, "settings")
    refused = None
    try:
        for_app(request.app).start(SCHEDULE_JOB)
    except JobRefused as error:
        refused = Notice(False, error.detail, error.hint)
    return render(request, "settings_reinstall.html", shell,
                  reinstall=reinstall_state(request), refused=refused, poll=POLL)


@router.get("/settings/reinstall", response_class=HTMLResponse)
def reinstall_status(request: Request) -> HTMLResponse:
    return render(request, "settings_reinstall.html", page(request, "settings"),
                  reinstall=reinstall_state(request), refused=None, poll=POLL)


# ---------- Readers ----------

def _context(request: Request, shell: Page, slug: str | None) -> dict[str, Any]:
    vault = shell.vault
    run = data.front(vault, settings.RUN_NOTE) or {}
    jev = (data.front(vault, settings.JEV_NOTE) or {}).get("jev")
    return {
        "run_note": settings.RUN_NOTE, "jev_note": settings.JEV_NOTE,
        "dry_run": run.get("dry_run") is True,
        "schedule_time": str(_value(run, "schedule.time") or ""),
        "models": agent_models(run),
        "caps": caps(),
        "jev_enabled": isinstance(jev, dict) and jev.get("enabled") is True,
        "scoring_slug": slug,
        "scoring_note": layout.scoring_note(slug) if slug else None,
        "fields": scoring_fields(vault, slug) if slug else [],
        "salary_on": salary_on(vault, slug) if slug else False,
        "notice": None, "offer_reinstall": False, "reinstall": None,
    }


def agent_models(run: dict[str, Any]) -> list[AgentModel]:
    return [AgentModel(name, adapter.title, str(_value(run, f"models.{name}") or ""),
                       adapter.default_model, run.get("agent") == name)
            for name, adapter in HARNESSES.items()]


def scoring_slug(shell: Page, asked: str | None) -> str | None:
    """The Profile whose scoring shows: the one asked for, the Profile filter's, or the
    first."""
    slugs = [profile.slug for profile in shell.profiles]
    for wanted in (asked, shell.profile):
        if wanted in slugs:
            return wanted
    return slugs[0] if slugs else None


def scoring_fields(vault: Path, slug: str) -> list[Field]:
    front = data.front(vault, layout.scoring_note(slug)) or {}
    return [Field(key, label, help_text, _value(front, key), slider, unit)
            for key, label, help_text, slider, unit in SCORING_FIELDS]


def salary_on(vault: Path, slug: str) -> bool:
    salary = (data.front(vault, layout.scoring_note(slug)) or {}).get("salary")
    return isinstance(salary, dict) and salary.get("enabled") is True


def caps() -> list[tuple[str, str, str]]:
    """The run limits the wrapper enforces: (name, limit, what it applies to)."""
    limits = Limits()
    return [
        ("Cost cap", f"€{limits.max_cost_eur:.2f}", "run attempt (paid tools)"),
        ("Calls cap", str(limits.max_calls), "Posting"),
        ("Tokens cap", f"{limits.max_tokens:,}", "Posting"),
        ("Time cap", f"{limits.posting_seconds / 60:g} min", "Posting"),
    ]


def notice(result: CommandResult) -> Notice:
    if result.ok:
        note = (result.data or {}).get("note", "")
        changed = (result.data or {}).get("changed", True)
        return Notice(True, f"Saved to {note}" if changed else f"Already so in {note}")
    return Notice(False, result.detail, result.hint)


def reinstall_state(request: Request) -> Reinstall | None:
    try:
        state = for_app(request.app).status(SCHEDULE_JOB)
    except JobRefused:
        return None
    if state.running:
        return Reinstall(True, None, None, "")
    return Reinstall(False, state.ok, state.code, _last_detail(request, state))


def _last_detail(request: Request, state: JobState) -> str:
    """The detail of the command's JSON body, the last one in its log."""
    if state.ok is not False:
        return ""
    for line in reversed(for_app(request.app).log_tail(SCHEDULE_JOB, lines=20)):
        try:
            body = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(body, dict):
            return " ".join(str(body.get(key) or "") for key in ("detail", "hint")).strip()
    return ""


def _value(front: dict[str, Any], key: str) -> Any:
    value: Any = front
    for part in key.split("."):
        value = value.get(part) if isinstance(value, dict) else None
    return value
