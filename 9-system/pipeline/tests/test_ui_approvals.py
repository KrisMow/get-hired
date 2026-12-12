"""The Approvals screen: the tiles, the Drafts waiting for Approval under the Profile
filter (oldest first, with their QA badge), the preview of the current Draft as it
stands in the note body with its last QA attempt as a checklist, the same-employer
warning and the CV fallback; Approve / Reject through jobpipe-decide; and Prepare Send
packs now through the runner, with its result read from the job's log."""

from __future__ import annotations

import builtins
from html import unescape
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path

from jobpipe import layout
from jobpipe.ui.commands import CommandResult
from jobpipe.ui.screens import approvals
from jobpipe.ui.runner import Job, Runner
from test_process_approvals import _app, _to_approve
from test_run_wrapper import wait_for

HTMX = {"HX-Request": "true", "Origin": "http://localhost:8080"}
RUNNING = 'data-state="RUNNING"'


def _pid(n: int) -> str:
    return f"p-{n:012x}"


def _attempt(n: int, ts: str, *, passed: bool = True, failures: list | None = None,
             warnings: list | None = None, jev: dict | None = None) -> dict:
    return {"attempt": n, "ts": ts, "passed": passed, "failures": failures or [],
            "warnings": warnings or [],
            "jev": jev if jev is not None else {"ran": False, "reason": "jev_unavailable"}}


JEV_PASS = {"ran": True, "passed": True, "unsure": [],
            "fail_p": {"claims_backed": 0.05, "posting_detail": 0.1,
                       "sendable_anywhere": 0.08, "flattery": 0.02}}


def _entry(attempts: list[dict], *, flagged: bool = False, unsure: list | None = None,
           **fields) -> dict:
    return {"kind": "initial", "format": "direct_email", "subject": "Menuisier poseur",
            "char_count": 120, "maxlength": None, "claims": [],
            "qa_attempts": len(attempts), "qa_flagged": flagged, "qa_unsure": unsure or [],
            "qa": attempts, "approved_at": None, "sent_at": None, "send_key": None,
            **fields}


def _body(text: str, subject: str | None = "Menuisier poseur") -> str:
    lines = ["# Application", "", "## Draft: initial", ""]
    if subject:
        lines += [f"**Subject:** {subject}", ""]
    return "\n".join([*lines, text, ""])


def _application(vault, pid: str, profile: str, status: str, *, title: str = "Menuisier",
                 company: str = "Atelier Bois", siren: str | None = None,
                 drafts: list | None = None, body: str = "# Application\n",
                 **fields) -> None:
    vault.write_note(f"5-job-postings/{pid}.md", {
        "id": pid, "title": title, "company_raw": company, "status": "shortlisted",
        "company_siren": siren})
    vault.write_note(f"6-job-applications/{pid}.md", {
        "posting": f"[[5-job-postings/{pid}]]", "posting_id": pid, "profile": profile,
        "channel": "form", "contact": None, "status": status, "outcome": None,
        "current_draft": "initial", "drafts": drafts if drafts is not None else [],
        "rejections": [], "rejection_reason": None, "warning": None, "send_pack": None,
        "cv_file": None, "cv_fallback": None,
        "events": [{"ts": "2026-11-18T07:30:00Z", "type": "created", "detail": "score"}],
        **fields}, body=body)


def _seed(vault) -> None:
    # 1: passed QA on the first attempt (Jev ran), the newest of the three.
    _application(vault, _pid(1), "menuisier", "to_approve", title="Menuisier atelier bois",
                 company="Atelier des Chênes", siren="111222333",
                 drafts=[_entry([_attempt(1, "2026-11-28T08:00:00Z", jev=JEV_PASS)])],
                 body=_body("Bonjour {{FIRST_NAME}},\n\nVotre atelier de chêne massif "
                            "m'intéresse.\n\nMa ligne ajoutée à la main."))
    # 2: flagged after two rewrites (three attempts), the oldest.
    _application(vault, _pid(2), "menuisier", "to_approve", title="Menuisier pose",
                 company="BatiPro",
                 drafts=[_entry([
                     _attempt(1, "2026-11-26T08:00:00Z", passed=False),
                     _attempt(2, "2026-11-26T08:05:00Z", passed=False),
                     _attempt(3, "2026-11-26T08:10:00Z", passed=False, failures=[
                         {"code": "E504", "rule": "banned_phrase",
                          "hint": "Drop « n'hésitez pas »."}],
                         warnings=[{"rule": "fill_ratio", "hint": "A little short."}]),
                 ], flagged=True)],
                 body=_body("Bonjour,\n\nN'hésitez pas à me contacter."))
    # 3: under the other Profile, Jev unsure about one check: flagged without a rewrite.
    _application(vault, _pid(3), "hybrid", "to_approve", title="Menuisier agence",
                 company="Maison Durable", cv_fallback="Profile hybrid has no English CV.",
                 drafts=[_entry([_attempt(1, "2026-11-27T08:00:00Z", jev={
                     "ran": True, "passed": True, "unsure": ["posting_detail"],
                     "fail_p": {"claims_backed": 0.05, "posting_detail": 0.5,
                                "sendable_anywhere": 0.1, "flattery": 0.02}})],
                     flagged=True, unsure=["specific to this job"])],
                 body=_body("Hello,\n\nI build furniture.", subject=None))
    # 4: approved, its Send pack built; 5: still being written; 6: approved, no pack yet.
    _application(vault, _pid(4), "menuisier", "approved", title="Ébéniste",
                 drafts=[_entry([_attempt(1, "2026-11-20T08:00:00Z")],
                                approved_at="2026-11-21T08:00:00Z")],
                 send_pack="4-outbox/p-000000000004/initial")
    _application(vault, _pid(5), "menuisier", "drafting")
    _application(vault, _pid(6), "hybrid", "approved", title="Agenceur")


def _tiles(page: str) -> list[str]:
    found = []
    for key in ("tile-waiting", "tile-flagged", "tile-ready"):
        match = re.search(rf'data-testid="{key}"[^>]*>([^<]*)<', page)
        assert match, key
        found.append(match.group(1).strip())
    return found


def _items(page: str) -> dict[str, str]:
    """Each Draft in the list's text, by Posting id, in the list's order."""
    found = {}
    for pid, html in re.findall(r'<li id="draft-(p-[0-9a-f]+)"[^>]*>(.*?)</li>', page, re.S):
        found[pid] = _text(html)
    return found


def _preview(page: str) -> str:
    start = page.index('id="draft-preview"')
    return page[start:page.index("<!-- /preview -->", start)]


def _text(html: str) -> str:
    return unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html)).strip())


# ---------- Reading ----------

def test_an_empty_vault_shows_zeros_and_says_no_draft_is_waiting(ui):
    page = ui.get("/approvals").text
    assert _tiles(page) == ["0", "0", "0"]
    assert "No Draft is waiting for Approval" in page
    assert "Prepare Send packs now" in page


def test_the_tiles_and_list_follow_the_profile_filter_oldest_first(ui, vault):
    _seed(vault)
    page = ui.get("/approvals").text
    assert _tiles(page) == ["3", "2", "1"]
    items = _items(page)
    assert list(items) == [_pid(2), _pid(3), _pid(1)]  # by when each reached Approval
    assert "Menuisier pose" in items[_pid(2)] and "BatiPro" in items[_pid(2)]
    assert "menuisier" in items[_pid(2)]
    assert "flagged after 2 rewrites" in items[_pid(2)]
    assert "QA: pass" in items[_pid(1)]
    assert "QA: flagged" in items[_pid(3)] and "rewrite" not in items[_pid(3)]

    menuisier = ui.get("/approvals", params={"profile": "menuisier"}).text
    assert _tiles(menuisier) == ["2", "1", "1"]
    assert list(_items(menuisier)) == [_pid(2), _pid(1)]
    assert f'href="/approvals?profile=menuisier&amp;row={_pid(1)}"' in menuisier


def test_the_preview_shows_the_draft_as_it_stands_in_the_note_and_its_qa_checklist(ui, vault):
    _seed(vault)
    preview = _preview(ui.get("/approvals", params={"row": _pid(1)}).text)
    text = _text(preview)
    assert "Menuisier poseur" in text  # the subject
    assert "Votre atelier de chêne massif m'intéresse." in text
    assert "Ma ligne ajoutée à la main." in text  # the Candidate's own edit
    assert "{{FIRST_NAME}}" in text  # placeholders stay: the Send pack fills them
    assert "Attempt 1 of 3" in text
    assert re.search(r"Claims backed by the CV facts:\s*Yes", text)
    assert re.search(r"Specific to this job:\s*Yes", text)
    assert re.search(r"Not generic:\s*Yes", text)
    assert re.search(r"No generic flattery:\s*Yes", text)
    assert re.search(r"Wording, length and language:\s*Yes", text)
    assert f'href="obsidian://open?vault=vault&amp;file=6-job-applications%2F{_pid(1)}.md"' \
        in preview
    assert "Edit in Obsidian" in preview


def test_a_flagged_draft_shows_its_failures_and_jevs_doubts(ui, vault):
    _seed(vault)
    flagged = _text(_preview(ui.get("/approvals", params={"row": _pid(2)}).text))
    assert "Attempt 3 of 3" in flagged
    assert re.search(r"Wording, length and language:\s*No", flagged)
    assert "E504" in flagged and "Drop « n'hésitez pas »." in flagged
    assert "A little short." in flagged
    assert "Jev did not check it" in flagged
    assert "flagged after 2 rewrites" in flagged

    unsure = _text(_preview(ui.get("/approvals", params={"row": _pid(3)}).text))
    assert re.search(r"Specific to this job:\s*Unsure", unsure)
    assert "Read it closely" in unsure
    assert "Profile hybrid has no English CV." in unsure  # the CV fallback note


def test_the_same_employer_warning_names_the_other_open_application(ui, vault):
    _seed(vault)
    _application(vault, _pid(7), "hybrid", "sent", title="Menuisier bois atelier",
                 company="Atelier des Chênes", siren="111222333")
    preview = _preview(ui.get("/approvals", params={"row": _pid(1)}).text)
    assert "You already have an open Application with this employer" in preview
    assert "SIREN 111222333" in _text(preview)
    assert "Menuisier bois atelier" in preview and "hybrid" in preview
    assert f"file=6-job-applications%2F{_pid(7)}.md" in preview
    # The other Draft at another employer gets no warning.
    assert "open Application with this employer" not in _preview(
        ui.get("/approvals", params={"row": _pid(2)}).text)


def test_a_draft_missing_from_the_body_says_so(ui, vault):
    _application(vault, _pid(1), "menuisier", "to_approve",
                 drafts=[_entry([_attempt(1, "2026-11-28T08:00:00Z")])])
    preview = _text(_preview(ui.get("/approvals").text))
    assert "the note body has no `## Draft: initial` section" in preview


def test_the_preview_panel_comes_alone_for_htmx_and_follows_the_filter(ui, vault):
    _seed(vault)
    panel = ui.get(f"/approvals/{_pid(1)}/panel")
    assert panel.status_code == 200
    assert "<html" not in panel.text and 'id="draft-preview"' in panel.text
    assert ui.get(f"/approvals/{_pid(3)}/panel",
                  params={"profile": "menuisier"}).status_code == 404
    assert ui.get(f"/approvals/{_pid(5)}/panel").status_code == 404  # drafting
    assert ui.get("/approvals/nope/panel").status_code == 404


def test_nothing_private_is_read_and_the_send_pack_is_only_linked(ui, vault, monkeypatch):
    _seed(vault)
    vault.write_identity()
    pack = vault.root / "4-outbox/p-000000000004/initial"
    pack.mkdir(parents=True)
    (pack / "message.md").write_text("Camille Durand, secret", encoding="utf-8")
    real_open, real_read_text = builtins.open, Path.read_text
    seen: list[str] = []

    def spy_open(file, *args, **kwargs):
        seen.append(str(file))
        return real_open(file, *args, **kwargs)

    def spy_read_text(self, *args, **kwargs):
        seen.append(str(self))
        return real_read_text(self, *args, **kwargs)

    monkeypatch.setattr(builtins, "open", spy_open)
    monkeypatch.setattr(Path, "read_text", spy_read_text)
    page = ui.get("/approvals").text
    panel = ui.get(f"/approvals/{_pid(1)}/panel").text
    monkeypatch.undo()

    assert "Camille" not in page + panel and "secret" not in page + panel
    inside = [Path(name).resolve().relative_to(vault.root.resolve()).as_posix()
              for name in seen if Path(name).resolve().is_relative_to(vault.root.resolve())]
    assert inside and not [name for name in inside if layout.is_private(name)]


# ---------- Deciding ----------

def test_approve_runs_jobpipe_decide_and_the_draft_leaves_the_list(ui, vault):
    _seed(vault)
    answer = ui.post(f"/approvals/{_pid(1)}/decide", data={"action": "approve"}, headers=HTMX)
    assert answer.status_code == 200
    assert _app(vault, _pid(1))["status"] == "approved"
    text = _text(answer.text)
    assert "Approved." in text and "Prepare Send packs now" in text
    # The list and tiles are swapped in again: one Draft fewer waiting.
    assert re.search(r'<section[^>]*id="draft-list"[^>]*hx-swap-oob="true"', answer.text)
    assert _pid(1) not in _items(answer.text)
    assert _tiles(answer.text) == ["2", "2", "1"]
    # The panel stays on the approved Application, with nothing left to press but Obsidian.
    assert 'value="approve"' not in _preview(answer.text)


def test_the_rejections_set_the_reason_for_the_next_send_pack_pass(ui, vault):
    _seed(vault)
    bad_draft = ui.post(f"/approvals/{_pid(1)}/decide", data={"action": "reject-bad-draft"},
                        headers=HTMX)
    assert _app(vault, _pid(1))["rejection_reason"] == "bad_draft"
    assert "Rejected as a bad draft" in _text(bad_draft.text)
    assert 'value="approve"' not in _preview(bad_draft.text)
    assert "rejected: bad draft" in _items(bad_draft.text)[_pid(1)]

    bad_fit = ui.post(f"/approvals/{_pid(2)}/decide", data={"action": "reject-bad-fit"},
                      headers=HTMX)
    assert _app(vault, _pid(2))["rejection_reason"] == "bad_fit"
    assert "Rejected as a bad fit" in _text(bad_fit.text)


def test_approving_twice_changes_nothing_and_says_so(ui, vault):
    _seed(vault)
    ui.post(f"/approvals/{_pid(1)}/decide", data={"action": "approve"}, headers=HTMX)
    again = ui.post(f"/approvals/{_pid(1)}/decide", data={"action": "approve"}, headers=HTMX)
    assert again.status_code == 200
    assert "Nothing to change" in _text(again.text)


def test_a_refused_decision_shows_the_commands_detail_and_hint(ui, vault, monkeypatch):
    _seed(vault)
    refused = CommandResult(2, {"ok": False, "code": "E005",
                                "detail": "The Application is not waiting for Approval.",
                                "hint": "Reload the page: it moved on."})
    monkeypatch.setattr(approvals, "run_command", lambda *args: refused)
    answer = ui.post(f"/approvals/{_pid(1)}/decide", data={"action": "approve"},
                     headers=HTMX)
    assert answer.status_code == 200
    assert 'class="notice error' in answer.text
    assert "The Application is not waiting for Approval." in _text(answer.text)
    assert "Reload the page: it moved on." in _text(answer.text)


def test_a_decision_needs_htmx_a_known_application_and_a_known_action(ui, vault):
    _seed(vault)
    assert ui.post(f"/approvals/{_pid(1)}/decide", data={"action": "approve"}).status_code \
        == 403
    assert ui.post(f"/approvals/{_pid(1)}/decide", data={"action": "sent"},
                   headers=HTMX).status_code == 400
    assert ui.post(f"/approvals/{_pid(9)}/decide", data={"action": "approve"},
                   headers=HTMX).status_code == 404
    assert _app(vault, _pid(1))["status"] == "to_approve"


# ---------- Prepare Send packs now ----------

@dataclass(frozen=True)
class BodyJob(Job):
    """A job that prints a fixed JSON body, as jobpipe-process-approvals would."""
    body: str = "{}"
    exit_code: int = 0

    def argv(self) -> list[str]:
        return [sys.executable, "-c",
                f"import sys; print({self.body!r}); sys.exit({self.exit_code})"]


def _body_job(vault, ui, body: dict, exit_code: int = 0) -> None:
    job = BodyJob(key="approvals", title="Prepare Send packs now",
                  command="jobpipe-process-approvals", body=json.dumps(body),
                  exit_code=exit_code)
    ui.app.state.runner = Runner(vault.root, jobs=[job])


def _prepare_and_wait(ui) -> str:
    started = ui.post("/approvals/prepare", headers=HTMX)
    assert started.status_code == 200
    wait_for(lambda: RUNNING not in ui.get("/approvals/prepare").text, timeout=60)
    return ui.get("/approvals/prepare").text


def test_approve_then_prepare_send_packs_now_builds_the_pack(ui, vault, monkeypatch):
    pid = _to_approve(vault)  # identity, CV facts and the CV written at runtime
    ui.post(f"/approvals/{pid}/decide", data={"action": "approve"}, headers=HTMX)

    real_open = builtins.open
    seen: list[str] = []

    def spy_open(file, *args, **kwargs):
        seen.append(str(file))
        return real_open(file, *args, **kwargs)

    started = ui.post("/approvals/prepare", headers=HTMX)
    assert RUNNING in started.text and "every 2s" in started.text
    wait_for(lambda: RUNNING not in ui.get("/approvals/prepare").text, timeout=60)
    monkeypatch.setattr(builtins, "open", spy_open)
    result = ui.get("/approvals/prepare", params={"was": "running"})
    page = ui.get("/approvals").text
    monkeypatch.undo()

    application = _app(vault, pid)
    assert application["send_pack"] == f"4-outbox/{pid}/initial"
    assert (vault.root / application["send_pack"] / "message.md").is_file()
    text = _text(result.text)
    assert "1 Send pack built" in text
    assert f"file=4-outbox%2F{pid}%2Finitial%2Fmessage.md" in result.text  # linked only
    assert result.headers.get("HX-Refresh") == "true"  # the list and tiles follow
    assert "1 Send pack built" in _text(page)
    assert _tiles(page) == ["0", "0", "1"]
    assert not [name for name in seen if "4-outbox" in name]


def test_the_result_lists_what_needs_the_candidate_cv_problems_and_rejections(ui, vault):
    _seed(vault)
    _body_job(vault, ui, {"ok": True, "data": {
        "dry_run": False,
        "send_packs": {"built": [], "unchanged": [_pid(4)], "skipped_dry_run": []},
        "labels": {"implicit": []}, "sent": [],
        "rejections": {"bad_draft": [_pid(1)], "bad_fit": [_pid(2)]},
        "warnings": {_pid(3): [_pid(1)]},
        "needs_candidate": {_pid(6): "the identity note has no value for {{PHONE}}"},
        "cv_fallbacks": {_pid(4): "Profile menuisier has no English CV."},
        "cv_errors": {"2-profiles/menuisier/cv/cv-old.pdf": "Rename it cv--fr--v1--2026-11-29.pdf"},
        "unreadable": []}})
    text = _text(_prepare_and_wait(ui))
    assert "No new Send pack" in text and "1 unchanged" in text
    assert "Agenceur" in text and "the identity note has no value for {{PHONE}}" in text
    assert "Menuisier atelier bois" in text and "back to be rewritten" in text
    assert "Menuisier pose" in text and "closed" in text
    assert "Profile menuisier has no English CV." in text
    assert "cv-old.pdf" in text and "Rename it cv--fr--v1--2026-11-29.pdf" in text
    assert "same employer" in text.lower()


def test_a_failed_pass_shows_the_error_and_its_hint(ui, vault):
    _body_job(vault, ui, {"ok": False, "code": "E509",
                          "detail": "There is no CV file to attach.",
                          "hint": "Ask the Candidate to put their CV PDF in 2-profiles/x/cv/."},
              exit_code=5)
    text = _text(_prepare_and_wait(ui))
    assert "E509" in text and "There is no CV file to attach." in text
    assert "Ask the Candidate to put their CV PDF" in text


@dataclass(frozen=True)
class _Sleeper(Job):
    def argv(self) -> list[str]:
        return [sys.executable, "-c", "import time; time.sleep(30)"]


def test_prepare_needs_htmx_and_refuses_a_second_start(ui, vault):
    assert ui.post("/approvals/prepare").status_code == 403
    ui.app.state.runner = Runner(vault.root, jobs=[_Sleeper(
        key="approvals", title="Prepare Send packs now", command="jobpipe-process-approvals")])
    first = ui.post("/approvals/prepare", headers=HTMX)
    try:
        assert RUNNING in first.text
        again = ui.post("/approvals/prepare", headers=HTMX)
        assert "already running" in again.text
    finally:
        ui.app.state.runner.stop("approvals", grace=2.0)
