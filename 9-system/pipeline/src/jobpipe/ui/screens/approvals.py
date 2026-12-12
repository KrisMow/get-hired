"""The Approvals screen (`/approvals`, spec §4): the Drafts waiting for the Candidate.

- Tiles: Drafts waiting (status `to_approve`), flagged by QA (their current Draft's
  `qa_flagged`), approved with the Send pack ready (status `approved` with a
  `send_pack`).
- The list of `to_approve` Applications, oldest first (by when the current Draft's
  last QA attempt put it there), with its QA badge: pass, or flagged (after N
  rewrites when it took more than one attempt).
- The preview of the selected one: the current Draft as it stands in the note body,
  the Candidate's edits included, read as jobpipe-process-approvals reads it
  (`send_pack.read_draft`); its last QA attempt as a checklist (the code checks, then
  each Jev check: Yes, No or Unsure); the same-employer warning, worked out now with
  jobpipe.same_employer over every Application, as process_approvals will set it; the
  CV fallback note; and any rejection waiting to be acted on.
- Approve, Reject: bad draft, Reject: bad fit (`jobpipe-decide application`), and
  Edit in Obsidian.
- Prepare Send packs now: the runner's `approvals` job (jobpipe-process-approvals),
  polled while it runs; its result is the JSON body at the end of the job's log.

Under a Profile filter, only the Applications under that Profile show. A Send pack is
named and linked for Obsidian, never read (it holds the Candidate's details).
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse

from jobpipe import jev_qa, layout, same_employer, send_pack
from jobpipe.drafting import MAX_QA_ATTEMPTS, current_kind, draft_entry
from jobpipe.ui import data
from jobpipe.ui.commands import run_command
from jobpipe.ui.runner import JobRefused, JobState, Runner, for_app
from jobpipe.ui.shell import Page, page, render

router = APIRouter()

JOB = "approvals"  # the runner's Prepare Send packs now
FAST_POLL = "every 2s"
_POSTING_ID = re.compile(r"p-[0-9a-f]{12}")

# jobpipe-decide application actions offered here -> button text
ACTIONS = {"approve": "Approve", "reject-bad-draft": "Reject: bad draft",
           "reject-bad-fit": "Reject: bad fit"}
UNDO = "undo-reject"
# Applications the preview opens: waiting, or just approved from it.
AT_APPROVAL = ("to_approve", "approved")
REJECTIONS = {"bad_draft": "bad draft", "bad_fit": "bad fit"}
CODE_CHECKS = "Wording, length and language"
JEV_NOT_RUN = {"jev_unavailable": "Jev is off or has no key, so the code checks decided alone.",
               "code_checks_failed": "the code checks failed first."}


@dataclass(frozen=True)
class Item:
    pid: str
    note: str  # vault-relative path of the Application note
    job: str
    company: str
    profile: str
    status: str
    flagged: bool
    attempts: int
    passed: bool | None  # its last QA attempt; None: no QA attempt recorded
    waiting_since: str  # when it reached Approval, for the order
    rejection: str | None  # a rejection set and not acted on yet
    url: str = ""  # the original ad of the Posting

    @property
    def badge(self) -> tuple[str, str]:
        """(text, colour) of the QA badge."""
        if self.flagged:
            rewrites = self.attempts - 1
            if rewrites > 0:
                return (f"flagged after {rewrites} rewrite{'s' if rewrites > 1 else ''}",
                        "amber")
            return "QA: flagged", "amber"
        if self.passed:
            return "QA: pass", "cyan"
        return "no QA yet", "grey"


@dataclass(frozen=True)
class Check:
    name: str
    answer: str  # Yes, No, Unsure
    detail: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class Overlap:
    pid: str
    note: str
    job: str
    profile: str


@dataclass(frozen=True)
class Preview:
    item: Item
    subject: str | None
    text: str | None
    problem: str | None  # why the Draft cannot be read from the body
    attempt: int | None
    checks: list[Check]
    jev_note: str | None  # why Jev did not check it
    hints: list[str]  # warnings of the code checks
    unsure: list[str]
    siren: str | None
    overlaps: list[Overlap]
    cv_fallback: str | None
    send_pack: str | None  # the Send pack's message, vault-relative (never read)
    actions: list[tuple[str, str]]
    max_attempts: int = MAX_QA_ATTEMPTS


@dataclass(frozen=True)
class Tiles:
    waiting: int
    flagged: int
    ready: int


@dataclass(frozen=True)
class Screen:
    tiles: Tiles
    items: list[Item]
    fronts: dict[str, dict[str, Any]]  # every Application at Approval under the filter


# ---------- Reading ----------

def screen(vault: Path, profile: str | None) -> Screen:
    fronts = {pid: front for pid, front in data.applications(vault).items()
              if data.under_profile(front, profile)
              and front.get("status") in AT_APPROVAL}
    items = [_item(vault, pid, front) for pid, front in fronts.items()]
    waiting = sorted((item for item in items if item.status == "to_approve"),
                     key=lambda item: (item.waiting_since, item.pid))
    tiles = Tiles(
        waiting=len(waiting), flagged=sum(item.flagged for item in waiting),
        ready=sum(1 for pid, front in fronts.items()
                  if front.get("status") == "approved" and front.get("send_pack")))
    return Screen(tiles, waiting, fronts)


def _current(front: dict[str, Any]) -> tuple[str, dict[str, Any] | None]:
    kind = current_kind(front)
    return kind, draft_entry(front, kind)


def _attempts(entry: dict[str, Any] | None) -> list[dict[str, Any]]:
    return [attempt for attempt in (entry or {}).get("qa") or [] if isinstance(attempt, dict)]


def _item(vault: Path, pid: str, front: dict[str, Any]) -> Item:
    posting = data.front(vault, f"{layout.POSTINGS}/{pid}.md") or {}
    _, entry = _current(front)
    attempts = _attempts(entry)
    last = attempts[-1] if attempts else None
    events = [str(event.get("ts") or "") for event in front.get("events") or []
              if isinstance(event, dict)]
    reason = front.get("rejection_reason")
    return Item(
        pid=pid, note=f"{layout.APPLICATIONS}/{pid}.md",
        job=str(posting.get("title") or pid), company=str(posting.get("company_raw") or ""),
        profile=str(front.get("profile") or ""), status=str(front.get("status") or ""),
        flagged=bool((entry or {}).get("qa_flagged")),
        attempts=int((entry or {}).get("qa_attempts") or len(attempts)),
        passed=bool(last.get("passed")) if last is not None else None,
        waiting_since=str(last.get("ts") or "") if last else max(events, default=""),
        rejection=REJECTIONS.get(str(reason), str(reason)) if reason else None,
        url=str(posting.get("url") or ""),
    )


def preview(vault: Path, item: Item, front: dict[str, Any]) -> Preview:
    kind, entry = _current(front)
    subject = text = problem = None
    found = data.note(vault, item.note)
    if found is None:
        problem = "the note cannot be read right now; reload in a moment"
    else:
        try:
            draft = send_pack.read_draft(found[1], kind)
            subject, text = draft.subject, draft.text
        except send_pack.PackError as error:
            problem = str(error)
    attempts = _attempts(entry)
    last = attempts[-1] if attempts else None
    checks, jev_note, hints = _checklist(last)
    siren, overlaps = _overlaps(vault, item)
    pack = front.get("send_pack")
    return Preview(
        item=item, subject=subject, text=text, problem=problem,
        attempt=int(last.get("attempt") or len(attempts)) if last else None,
        checks=checks, jev_note=jev_note, hints=hints,
        unsure=[str(name) for name in (entry or {}).get("qa_unsure") or []],
        siren=siren, overlaps=overlaps,
        cv_fallback=str(front["cv_fallback"]) if front.get("cv_fallback") else None,
        send_pack=f"{pack}/{send_pack.MESSAGE}" if pack else None,
        actions=_actions(item),
    )


def _actions(item: Item) -> list[tuple[str, str]]:
    if item.rejection:  # acted on at the next Send pack pass; until then it can be undone
        return [(UNDO, "Undo rejection")]
    if item.status != "to_approve":
        return []
    return list(ACTIONS.items())


def _checklist(attempt: dict[str, Any] | None) -> tuple[list[Check], str | None, list[str]]:
    """The last QA attempt: the code checks, then each Jev check; why Jev did not check
    it; and the code checks' warnings."""
    if attempt is None:
        return [], None, []
    jev = _dict(attempt.get("jev"))
    failures = [failure for failure in attempt.get("failures") or []
                if isinstance(failure, dict)]
    code_failures = [failure for failure in failures
                     if not str(failure.get("rule") or "").startswith("jev_")]
    checks = [Check(CODE_CHECKS, "No" if code_failures else "Yes",
                    [_finding(failure) for failure in code_failures])]
    jev_failures = [failure for failure in failures if failure not in code_failures]
    jev_note = None
    if jev.get("ran"):
        for qid, chance in _dict(jev.get("fail_p")).items():
            if not isinstance(chance, (int, float)):
                continue
            answer = ("No" if chance >= jev_qa.FAIL_AT else
                      "Unsure" if 1 - chance < jev_qa.PASS_AT else "Yes")
            rule = jev_qa.CHECK_FINDINGS.get(str(qid), ("", "", ""))[1]
            detail = [_finding(failure) for failure in jev_failures
                      if answer == "No" and failure.get("rule") == rule]
            checks.append(Check(_check_name(str(qid)), answer, detail))
    else:
        reason = str(jev.get("reason") or "")
        jev_note = JEV_NOT_RUN.get(reason, reason.replace("_", " ") or "no reason recorded.")
    shown = {line for check in checks for line in check.detail}
    hints = [_finding(failure) for failure in jev_failures
             if _finding(failure) not in shown]
    hints += [str(warning.get("hint") or warning.get("rule") or "")
              for warning in attempt.get("warnings") or [] if isinstance(warning, dict)]
    return checks, jev_note, [hint for hint in hints if hint]


def _check_name(qid: str) -> str:
    """A Jev check as the Candidate reads it, capitalised (its id when unknown)."""
    try:
        name = jev_qa.check_name(qid)
    except (KeyError, ValueError):
        name = qid.replace("_", " ")
    return name[:1].upper() + name[1:]


def _finding(failure: dict[str, Any]) -> str:
    code = str(failure.get("code") or "")
    hint = str(failure.get("hint") or failure.get("rule") or "")
    return f"{code}: {hint}" if code else hint


def _overlaps(vault: Path, item: Item) -> tuple[str | None, list[Overlap]]:
    """Other open Applications at the same Employer for a similar title, under any
    Profile (jobpipe.same_employer), as process_approvals will warn."""
    applications = data.applications(vault)
    postings = {pid: data.front(vault, f"{layout.POSTINGS}/{pid}.md") or {}
                for pid in applications}
    candidacies = [same_employer.Candidacy(
        posting_id=pid, status=str(front.get("status") or ""),
        siren=str(postings[pid]["company_siren"]) if postings[pid].get("company_siren")
        else None,
        title=str(postings[pid].get("title") or ""),
        profile=str(front["profile"]) if front.get("profile") else None)
        for pid, front in applications.items()]
    mine = next((c for c in candidacies if c.posting_id == item.pid), None)
    if mine is None:
        return None, []
    found = same_employer.overlapping(mine, candidacies)
    return mine.siren, [Overlap(pid, f"{layout.APPLICATIONS}/{pid}.md",
                                str(postings[pid].get("title") or pid),
                                str(applications[pid].get("profile") or "no Profile"))
                        for pid in found]


# ---------- Prepare Send packs now ----------

@dataclass(frozen=True)
class Named:
    pid: str
    job: str
    text: str = ""
    link: str | None = None  # vault-relative, for Obsidian only


@dataclass(frozen=True)
class Outcome:
    """What the last Prepare Send packs now said (its JSON body)."""
    ok: bool
    code: str | None = None
    detail: str = ""
    hint: str = ""
    dry_run: bool = False
    built: list[Named] = field(default_factory=list)
    unchanged: int = 0
    skipped: list[Named] = field(default_factory=list)
    sent: list[Named] = field(default_factory=list)
    bad_draft: list[Named] = field(default_factory=list)
    bad_fit: list[Named] = field(default_factory=list)
    needs: list[Named] = field(default_factory=list)
    fallbacks: list[Named] = field(default_factory=list)
    warnings: list[Named] = field(default_factory=list)
    cv_errors: list[tuple[str, str]] = field(default_factory=list)
    unreadable: list[str] = field(default_factory=list)


def outcome(vault: Path, lines: list[str]) -> Outcome | None:
    """The job's result from its log: the last JSON object in it."""
    body = None
    for line in reversed(lines):
        if line.startswith("{"):
            try:
                value = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(value, dict):
                body = value
                break
    if body is None:
        return None
    if body.get("ok") is not True:
        return Outcome(ok=False, code=_str(body.get("code")), detail=str(body.get("detail")
                                                                        or ""),
                       hint=str(body.get("hint") or ""))
    found = _dict(body.get("data"))
    titles: dict[str, str] = {}

    def named(pid: Any, text: Any = "", link: str | None = None) -> Named:
        key = str(pid)
        if key not in titles:
            posting = (data.front(vault, f"{layout.POSTINGS}/{key}.md")
                       if _POSTING_ID.fullmatch(key) else None) or {}
            titles[key] = str(posting.get("title") or key)
        return Named(key, titles[key], str(text or ""), link)

    def packed(pid: Any) -> Named:
        front = data.front(vault, f"{layout.APPLICATIONS}/{pid}.md") or {}
        folder = front.get("send_pack")
        return named(pid, link=f"{folder}/{send_pack.MESSAGE}" if folder else None)

    packs = _dict(found.get("send_packs"))
    rejections = _dict(found.get("rejections"))
    return Outcome(
        ok=True, dry_run=bool(found.get("dry_run")),
        built=[packed(pid) for pid in _list(packs.get("built"))],
        unchanged=len(_list(packs.get("unchanged"))),
        skipped=[named(pid) for pid in _list(packs.get("skipped_dry_run"))],
        sent=[named(pid) for pid in _list(found.get("sent"))],
        bad_draft=[named(pid) for pid in _list(rejections.get("bad_draft"))],
        bad_fit=[named(pid) for pid in _list(rejections.get("bad_fit"))],
        needs=[named(pid, why) for pid, why in _dict(found.get("needs_candidate")).items()],
        fallbacks=[named(pid, text) for pid, text in _dict(found.get("cv_fallbacks")).items()],
        warnings=[named(pid, ", ".join(named(other).job for other in _list(others)))
                  for pid, others in _dict(found.get("warnings")).items()],
        cv_errors=[(str(path), str(text)) for path, text in _dict(found.get("cv_errors")).items()],
        unreadable=[str(name) for name in _list(found.get("unreadable"))],
    )


def _dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _str(value: Any) -> str | None:
    return str(value) if value not in (None, "") else None


def _prepare_context(vault: Path, runner: Runner) -> dict[str, Any]:
    state: JobState = runner.status(JOB)
    return {"job": state,
            "outcome": None if state.running else outcome(vault, runner.log_tail(JOB)),
            "poll": FAST_POLL if state.running else None}


# ---------- Routes ----------

def _find(shown: Screen, pid: str | None) -> Item | None:
    return next((item for item in shown.items if item.pid == pid), None)


@router.get("/approvals", response_class=HTMLResponse)
def view(request: Request) -> HTMLResponse:
    shell = page(request, "approvals")
    shown = screen(shell.vault, shell.profile)
    wanted = request.query_params.get("row")
    item = _shown_item(shell, shown, wanted) if wanted in shown.fronts else (
        shown.items[0] if shown.items else None)
    return render(request, "approvals.html", shell, screen=shown,
                  preview=preview(shell.vault, item, shown.fronts[item.pid]) if item else None,
                  result=None, **_prepare_context(shell.vault, for_app(request.app)))


@router.get("/approvals/prepare", response_class=HTMLResponse)
def prepare_view(request: Request, was: str | None = None) -> HTMLResponse:
    shell = page(request, "approvals")
    context = _prepare_context(shell.vault, for_app(request.app))
    answer = render(request, "approvals_prepare.html", shell, **context)
    if was == "running" and not context["job"].running:
        answer.headers["HX-Refresh"] = "true"  # the list and tiles follow what it did
    return answer


@router.post("/approvals/prepare", response_class=HTMLResponse)
def prepare(request: Request) -> HTMLResponse:
    shell = page(request, "approvals")
    runner = for_app(request.app)
    notice = hint = None
    try:
        runner.start(JOB)
    except JobRefused as refused:
        notice, hint = refused.detail, refused.hint
    return render(request, "approvals_prepare.html", shell, notice=notice, hint=hint,
                  **_prepare_context(shell.vault, runner))


@router.get("/approvals/{pid}/panel", response_class=HTMLResponse)
def panel_view(request: Request, pid: str) -> HTMLResponse:
    shell = page(request, "approvals")
    shown = screen(shell.vault, shell.profile)
    item = _shown_item(shell, shown, pid)
    return render(request, "approvals_preview.html", shell,
                  preview=preview(shell.vault, item, shown.fronts[pid]), result=None)


@dataclass(frozen=True)
class Result:
    ok: bool
    text: str
    hint: str = ""


@router.post("/approvals/{pid}/decide", response_class=HTMLResponse)
async def decide(request: Request, pid: str) -> HTMLResponse:
    """Run `jobpipe-decide application <action> --posting-id <pid>`, then answer the
    preview with its result, and the list and tiles swapped in."""
    shell = page(request, "approvals")
    _shown_item(shell, screen(shell.vault, shell.profile), pid)
    form = await request.form()
    action = str(form.get("action") or "")
    if action not in ACTIONS and action != UNDO:
        raise HTTPException(400, f"Unknown step: {action!r}")
    answer = run_command(shell.vault, "jobpipe-decide", "application", action,
                         "--posting-id", pid)
    if answer.ok:
        result = Result(True, _done_text(action, bool((answer.data or {}).get("changed"))))
    else:
        result = Result(False, answer.detail, answer.hint)
    shown = screen(shell.vault, shell.profile)
    item = _shown_item(shell, shown, pid)
    return render(request, "approvals_decided.html", shell, screen=shown,
                  preview=preview(shell.vault, item, shown.fronts[pid]), result=result)


def _done_text(action: str, changed: bool) -> str:
    if not changed:
        return "Nothing to change: the Application already says so."
    if action == "approve":
        return ("Approved. Press Prepare Send packs now to build its Send pack, or the "
                "next run builds it.")
    if action == UNDO:
        return "Rejection undone: the Draft is back waiting for your Approval."
    if action == "reject-bad-draft":
        return ("Rejected as a bad draft. Prepare Send packs now, or the next run, sends it "
                "back to be rewritten.")
    return ("Rejected as a bad fit. Prepare Send packs now, or the next run, closes the "
            "Application and labels the Posting no.")


def _shown_item(shell: Page, shown: Screen, pid: str | None) -> Item:
    """The Application's item when it is at Approval under the filter; 404 otherwise."""
    if not pid or not _POSTING_ID.fullmatch(pid) or pid not in shown.fronts:
        raise HTTPException(404, "No such Application waiting for Approval.")
    return _find(shown, pid) or _item(shell.vault, pid, shown.fronts[pid])
