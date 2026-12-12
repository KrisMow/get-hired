"""The Candidate approves the current Draft in the Applications Base and gets a
ready-to-send Send pack; once they have sent it by hand they set `sent`.

`process_approvals` acts on the statuses the Candidate set: `approved` records
an implicit `apply` Label, injects the real values from the identity note into
the Draft (edits included), links the current CV version and writes the Send
pack to the gitignored Send pack area; `sent` records sent_at.
"""

from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from conftest import IDENTITY
from test_triage_sweep import _label, _posting, _sweep
from test_write_draft import DIRECT_EMAIL_TEXT, SUBJECT, _app, _app_text, _application, _draft, _write

PROCESS = "jobpipe.tools.process_approvals"
CV_BYTES = b"%PDF-1.4 fictional CV\n"
CV_DIR = "2-profiles/menuisier/cv"
CV = f"{CV_DIR}/cv--fr--v1--2026-11-20.pdf"
LATER = "2026-11-30T09:30:00+00:00"


def _to_approve(vault) -> str:
    """An Application whose initial Draft passed QA, with the CV file on disk."""
    pid = _application(vault)
    run = _write(vault, pid, _draft(vault))
    assert run.exit_code == 0, run.stdout
    (vault.root / CV).write_bytes(CV_BYTES)
    return pid


def _set_status(vault, pid: str, status: str) -> None:
    vault.set_frontmatter(f"6-job-applications/{pid}.md", {"status": status})


def _process(vault, env: dict | None = None):
    run = vault.run(PROCESS, env=env)
    assert run.exit_code == 0, run.stdout + run.stderr
    return run


def _pack(vault, pid: str) -> Path:
    return vault.root / _app(vault, pid)["send_pack"]


def _message(vault, pid: str) -> str:
    return (_pack(vault, pid) / "message.md").read_text(encoding="utf-8")


def test_approving_builds_a_send_pack_with_real_values_and_a_link_to_the_cv(vault):
    pid = _to_approve(vault)
    _set_status(vault, pid, "approved")

    run = _process(vault)

    assert run.body["data"]["send_packs"]["built"] == [pid]
    message = _message(vault, pid)
    assert "Camille" in message
    assert SUBJECT in message
    assert DIRECT_EMAIL_TEXT.split("\n")[0] in message
    assert f"[[{CV}]]" in message
    assert "Camille-Durand-CV.pdf" in message  # the name to upload it under
    assert [path.name for path in _pack(vault, pid).iterdir()] == ["message.md"]  # no copy
    assert "{{" not in message and "}}" not in message


def _cv(vault, name: str) -> None:
    (vault.root / CV_DIR / name).write_bytes(CV_BYTES)


def _posting_language(vault, pid: str, language: str) -> None:
    vault.set_frontmatter(f"5-job-postings/{pid}.md", {"language": language})


def test_the_highest_cv_version_of_the_postings_language_is_the_one_linked(vault):
    pid = _to_approve(vault)
    for name in ("cv--fr--v2--2026-11-25.pdf", "cv--fr--v10--2026-11-28.pdf",
                 "cv--en--v11--2026-11-28.pdf"):
        _cv(vault, name)
    _set_status(vault, pid, "approved")

    _process(vault)

    assert f"[[{CV_DIR}/cv--fr--v10--2026-11-28.pdf]]" in _message(vault, pid)
    application = _app(vault, pid)
    assert application["cv_file"] == f"{CV_DIR}/cv--fr--v10--2026-11-28.pdf"
    assert application["cv_fallback"] is None


def test_an_english_posting_gets_the_english_cv(vault):
    pid = _to_approve(vault)
    _cv(vault, "cv--en--v1--2026-11-21.pdf")
    _cv(vault, "cv--en--v2--2026-11-25.pdf")
    (vault.root / CV_DIR / "cv_facts--en.md").write_text(
        "---\nfacts:\n- id: cvf-english\n  section: Experience\n  text: Built CRM integrations\n---\n",
        encoding="utf-8")
    _posting_language(vault, pid, "en")
    _set_status(vault, pid, "approved")

    run = _process(vault)

    assert _app(vault, pid)["cv_file"] == f"{CV_DIR}/cv--en--v2--2026-11-25.pdf"
    assert _app(vault, pid)["cv_fallback"] is None
    assert run.body["data"]["cv_fallbacks"] == {}


def test_a_posting_whose_language_has_no_cv_gets_the_other_language_and_is_flagged(vault):
    pid = _to_approve(vault)
    _posting_language(vault, pid, "en")
    _set_status(vault, pid, "approved")

    run = _process(vault)

    application = _app(vault, pid)
    assert application["cv_file"] == CV
    assert application["cv_fallback"].startswith(
        "Profile menuisier has no English CV, so this English Posting uses the French CV.")
    assert run.body["data"]["cv_fallbacks"] == {pid: application["cv_fallback"]}


def test_a_cv_pdf_not_named_by_language_and_version_is_ignored_with_the_expected_name(vault):
    pid = _to_approve(vault)
    for name in ("cv--v20--2026-11-25.pdf", "cv-old.pdf", "cv--de--v30--2026-11-25.pdf"):
        _cv(vault, name)
    _set_status(vault, pid, "approved")

    run = _process(vault)

    assert _app(vault, pid)["cv_file"] == CV
    errors = run.body["data"]["cv_errors"]
    assert sorted(errors) == [f"{CV_DIR}/cv--de--v30--2026-11-25.pdf",
                              f"{CV_DIR}/cv--v20--2026-11-25.pdf", f"{CV_DIR}/cv-old.pdf"]
    assert all("cv--<lang>--v<n>--<date>.pdf" in error for error in errors.values())
    assert "cv--fr--v1--2026-11-29.pdf" in errors[f"{CV_DIR}/cv-old.pdf"]


def test_a_new_cv_version_rebuilds_the_send_pack(vault):
    pid = _to_approve(vault)
    _set_status(vault, pid, "approved")
    _process(vault)
    _cv(vault, "cv--fr--v2--2026-11-30.pdf")

    again = _process(vault, env={"JOBPIPE_NOW": LATER})

    assert again.body["data"]["send_packs"]["built"] == [pid]
    assert f"[[{CV_DIR}/cv--fr--v2--2026-11-30.pdf]]" in _message(vault, pid)
    assert _app(vault, pid)["cv_file"] == f"{CV_DIR}/cv--fr--v2--2026-11-30.pdf"


def test_a_new_cv_version_in_the_other_language_leaves_the_send_pack_as_it_was(vault):
    pid = _to_approve(vault)
    _set_status(vault, pid, "approved")
    _process(vault)
    _cv(vault, "cv--en--v2--2026-11-30.pdf")

    again = _process(vault, env={"JOBPIPE_NOW": LATER})

    assert again.body["data"]["send_packs"]["unchanged"] == [pid]
    assert _app(vault, pid)["cv_file"] == CV


def _edit_draft(vault, pid: str, old: str, new: str) -> None:
    """Change the Draft text in the note body, as the Candidate would in Obsidian."""
    path = vault.root / "6-job-applications" / f"{pid}.md"
    text = path.read_text(encoding="utf-8")
    assert old in text
    path.write_text(text.replace(old, new), encoding="utf-8", newline="\n")


def test_the_candidates_edits_to_the_draft_text_are_what_the_send_pack_holds(vault):
    pid = _to_approve(vault)
    _edit_draft(vault, pid, "Bonjour Claire,", "Bonjour Claire, merci pour votre réponse rapide.")
    _set_status(vault, pid, "approved")

    _process(vault)

    assert "merci pour votre réponse rapide." in _message(vault, pid)


def test_the_application_holds_only_the_send_pack_path_and_no_real_value(vault):
    pid = _to_approve(vault)
    _set_status(vault, pid, "approved")

    _process(vault)

    application = _app(vault, pid)
    assert application["send_pack"] == f"4-outbox/{pid}/initial"
    assert application["cv_file"] == CV
    for note in (_app_text(vault, pid),
                 (vault.root / "5-job-postings" / f"{pid}.md").read_text(encoding="utf-8")):
        for value in ("Camille", "Durand", IDENTITY["email"], "12 34 56 78"):
            assert value not in note
    assert application["drafts"][0]["approved_at"] == "2026-11-29T07:00:00Z"


def test_approving_records_an_implicit_apply_label_when_the_posting_had_none(vault):
    pid = _to_approve(vault)
    vault.set_frontmatter(f"5-job-postings/{pid}.md", {"label": None, "label_source": None})
    _set_status(vault, pid, "approved")

    run = _process(vault)

    posting = vault.postings()[pid]
    assert (posting["label"], posting["label_source"]) == ("apply", "implicit")
    assert run.body["data"]["labels"]["implicit"] == [pid]


def test_approving_keeps_the_label_the_posting_already_has(vault):
    pid = _to_approve(vault)  # labelled apply in Triage
    _set_status(vault, pid, "approved")

    run = _process(vault)

    posting = vault.postings()[pid]
    assert (posting["label"], posting["label_source"]) == ("apply", "triage")
    assert run.body["data"]["labels"]["implicit"] == []


def _send_keys(vault) -> list[tuple]:
    """The send keys in the local database: the guarantee behind never sending twice."""
    with closing(sqlite3.connect(vault.root / "9-system/data" / "state.sqlite")) as db:
        return db.execute("SELECT posting_id, draft_kind, send_key FROM send_keys").fetchall()


def test_a_send_key_is_recorded_once_for_the_draft_however_often_it_is_approved(vault):
    pid = _to_approve(vault)
    _set_status(vault, pid, "approved")
    _process(vault)
    [(_, kind, key)] = _send_keys(vault)

    _set_status(vault, pid, "to_approve")
    _edit_draft(vault, pid, "Bonjour Claire,", "Bonjour Claire et bonjour l'équipe,")
    _set_status(vault, pid, "approved")
    again = _process(vault, env={"JOBPIPE_NOW": LATER})

    assert _send_keys(vault) == [(pid, "initial", key)]
    assert kind == "initial"
    assert _app(vault, pid)["drafts"][0]["send_key"] == key
    assert again.body["data"]["send_packs"]["built"] == [pid]
    assert "bonjour l'équipe" in _message(vault, pid)


def test_processing_an_unchanged_approval_again_leaves_the_send_pack_as_it_was(vault):
    pid = _to_approve(vault)
    _set_status(vault, pid, "approved")
    _process(vault)
    before = _app_text(vault, pid)

    again = _process(vault, env={"JOBPIPE_NOW": LATER})

    assert again.body["data"]["send_packs"] == {"built": [], "unchanged": [pid],
                                                "skipped_dry_run": []}
    assert _app_text(vault, pid) == before


def test_setting_sent_records_sent_at_on_the_current_draft(vault):
    pid = _to_approve(vault)
    _set_status(vault, pid, "approved")
    _process(vault)
    _set_status(vault, pid, "sent")

    run = _process(vault, env={"JOBPIPE_NOW": LATER})

    [entry] = _app(vault, pid)["drafts"]
    assert entry["sent_at"] == "2026-11-30T09:30:00Z"
    assert entry["approved_at"] == "2026-11-29T07:00:00Z"
    assert run.body["data"]["sent"] == [pid]
    assert _process(vault).body["data"]["sent"] == []  # recorded once


def test_a_dry_run_builds_no_send_pack(vault):
    pid = _to_approve(vault)
    _set_status(vault, pid, "approved")

    run = _process(vault, env={"JOBPIPE_DRY_RUN": "1"})

    assert run.body["data"]["dry_run"] is True
    assert run.body["data"]["send_packs"]["skipped_dry_run"] == [pid]
    assert not (vault.root / "4-outbox").exists()
    assert _send_keys(vault) == []
    assert _app(vault, pid)["send_pack"] is None
    assert _app(vault, pid)["status"] == "approved"  # built on the next live run


def test_send_packs_are_written_only_inside_the_send_pack_area(vault):
    pid = _to_approve(vault)
    _set_status(vault, pid, "approved")
    before = {path for path in vault.root.rglob("*") if path.is_file()}

    _process(vault)

    new = {path for path in vault.root.rglob("*") if path.is_file()} - before
    outputs = vault.root / "4-outbox"
    assert {path for path in new if outputs not in path.parents} <= {
        vault.root / "9-system/data" / "state.sqlite"} | {
        path for path in new if path.parent == vault.root / "9-system/logs"}
    assert {path.relative_to(outputs).as_posix() for path in new if outputs in path.parents} == {
        f"{pid}/initial/message.md"}


def test_a_placeholder_the_identity_note_cannot_fill_leaves_the_application_for_the_candidate(vault):
    pid = _to_approve(vault)
    _edit_draft(vault, pid, "Bonjour Claire,", "Bonjour Claire, voir {{PORTFOLIO_URL}}.")
    _set_status(vault, pid, "approved")

    run = _process(vault)

    assert "{{PORTFOLIO_URL}}" in run.body["data"]["needs_candidate"][pid]
    assert not (vault.root / "4-outbox").exists()
    assert _app(vault, pid)["send_pack"] is None


def test_a_real_value_typed_into_the_draft_is_not_built_and_not_repeated(vault):
    pid = _to_approve(vault)
    _edit_draft(vault, pid, "Bonjour Claire,", "Bonjour Claire, ici Camille Durand.")
    _set_status(vault, pid, "approved")

    run = _process(vault)

    reason = run.body["data"]["needs_candidate"][pid]
    assert "first_name" in reason and "Camille" not in run.stdout
    assert not (vault.root / "4-outbox").exists()


def test_an_approval_without_a_versioned_cv_file_is_escalated(vault):
    pid = _to_approve(vault)
    (vault.root / CV).unlink()
    _cv(vault, "cv.pdf")  # not named by language and version
    _set_status(vault, pid, "approved")

    run = vault.run(PROCESS)

    assert run.body["code"] == "E509"
    assert run.body["next_step"] == "escalate"
    assert "cv--fr--v1--" in run.body["hint"]
    assert not (vault.root / "4-outbox").exists()


@pytest.mark.parametrize("leftover", ["{{LINE2}}", "{{ first_name }}", "{{"])
def test_template_text_left_in_an_edited_draft_is_for_the_candidate_not_a_crash(vault, leftover):
    pid = _to_approve(vault)
    _edit_draft(vault, pid, "Bonjour Claire,", f"Bonjour Claire, {leftover}")
    _set_status(vault, pid, "approved")

    run = _process(vault)

    assert pid in run.body["data"]["needs_candidate"]
    assert not (vault.root / "4-outbox").exists()


def test_a_dry_run_leaves_the_posting_label_for_the_live_run(vault):
    pid = _to_approve(vault)
    vault.set_frontmatter(f"5-job-postings/{pid}.md", {"label": None, "label_source": None})
    _set_status(vault, pid, "approved")

    _process(vault, env={"JOBPIPE_DRY_RUN": "1"})

    assert vault.postings()[pid]["label"] is None


def test_nothing_is_built_while_the_kill_switch_is_on(vault):
    pid = _to_approve(vault)
    _set_status(vault, pid, "approved")
    (vault.root / "9-system/data").mkdir(exist_ok=True)
    (vault.root / "9-system/data" / "kill-switch").touch()

    run = vault.run(PROCESS)

    assert run.body["code"] == "E606"
    assert not (vault.root / "4-outbox").exists()


def test_re_approving_an_edited_draft_moves_approved_at_to_the_new_approval(vault):
    pid = _to_approve(vault)
    _set_status(vault, pid, "approved")
    _process(vault)
    _edit_draft(vault, pid, "Bonjour Claire,", "Bonjour Claire et toute l'équipe,")

    _process(vault, env={"JOBPIPE_NOW": LATER})

    assert _app(vault, pid)["drafts"][0]["approved_at"] == "2026-11-30T09:30:00Z"


def _reject(vault, pid: str, reason: str) -> None:
    """Reject the current Draft in the Applications Base, as the Candidate would."""
    vault.set_frontmatter(f"6-job-applications/{pid}.md", {"rejection_reason": reason})


def test_a_bad_draft_rejection_sends_the_application_back_to_drafting_without_a_label(vault):
    pid = _to_approve(vault)
    vault.set_frontmatter(f"5-job-postings/{pid}.md", {"label": None, "label_source": None})
    _reject(vault, pid, "bad_draft")

    run = _process(vault)

    application = _app(vault, pid)
    assert application["status"] == "drafting"
    assert application["rejections"] == [
        {"ts": "2026-11-29T07:00:00Z", "draft": "initial", "reason": "bad_draft"}]
    assert application["rejection_reason"] is None  # ready for the next Draft
    assert vault.postings()[pid]["label"] is None
    assert run.body["data"]["rejections"] == {"bad_draft": [pid], "bad_fit": []}
    assert not (vault.root / "4-outbox").exists()


def test_a_draft_rejected_as_bad_draft_is_rewritten_with_its_own_qa_attempts(vault):
    pid = _to_approve(vault)
    _reject(vault, pid, "bad_draft")
    _process(vault)

    rewrite = _write(vault, pid, _draft(vault), env={"JOBPIPE_NOW": LATER})

    assert rewrite.exit_code == 0, rewrite.stdout
    [entry] = _app(vault, pid)["drafts"]
    assert entry["qa_attempts"] == 1
    assert _app(vault, pid)["status"] == "to_approve"
    assert len(_app(vault, pid)["rejections"]) == 1


def test_a_bad_fit_rejection_closes_the_application_and_labels_the_posting_no(vault):
    pid = _to_approve(vault)  # labelled apply in Triage
    _reject(vault, pid, "bad_fit")

    run = _process(vault)

    application = _app(vault, pid)
    assert (application["status"], application["outcome"]) == ("closed", "withdrawn")
    assert application["rejections"] == [
        {"ts": "2026-11-29T07:00:00Z", "draft": "initial", "reason": "bad_fit"}]
    assert application["rejection_reason"] is None
    posting = vault.postings()[pid]
    assert posting["label"] == "no"
    assert run.body["data"]["rejections"] == {"bad_draft": [], "bad_fit": [pid]}
    assert not (vault.root / "4-outbox").exists()


def test_a_rejection_is_recorded_once_however_often_the_run_repeats(vault):
    pid = _to_approve(vault)
    _reject(vault, pid, "bad_fit")
    _process(vault)

    again = _process(vault, env={"JOBPIPE_NOW": LATER})

    assert len(_app(vault, pid)["rejections"]) == 1
    assert again.body["data"]["rejections"] == {"bad_draft": [], "bad_fit": []}


def test_an_unknown_rejection_reason_is_left_for_the_candidate(vault):
    pid = _to_approve(vault)
    _reject(vault, pid, "too_long")

    run = _process(vault)

    assert "too_long" in run.body["data"]["needs_candidate"][pid]
    assert _app(vault, pid)["status"] == "to_approve"
    assert _app(vault, pid)["rejections"] == []


SIREN = "552100554"


def _other_application(vault, title: str, siren: str, status: str = "drafting") -> str:
    """A second Application, for another Posting with this title and SIREN."""
    other = _posting(vault, title=title,
                     url=f"https://jobboard-hebdo.example/jobs/{title.encode().hex()[:16]}")
    _label(vault, other, "apply", "menuisier")
    _sweep(vault)
    vault.set_frontmatter(f"5-job-postings/{other}.md", {"company_siren": siren})
    _set_status(vault, other, status)
    return other


def _waiting_for_approval(vault, siren: str = SIREN) -> str:
    pid = _to_approve(vault)  # "Intégrateur Make"
    vault.set_frontmatter(f"5-job-postings/{pid}.md", {"company_siren": siren})
    return pid


def test_an_open_application_at_the_same_employer_for_a_similar_title_is_warned_at_approval(vault):
    pid = _waiting_for_approval(vault)
    other = _other_application(vault, "Intégrateur Make / n8n (H/F)", SIREN)

    run = _process(vault)

    warning = _app(vault, pid)["warning"]
    assert other in warning and SIREN in warning
    assert run.body["data"]["warnings"] == {pid: [other]}


@pytest.mark.parametrize("title, siren, status", [
    ("Intégrateur Make / n8n (H/F)", "732829320", "drafting"),  # another Employer
    ("Intégrateur Make / n8n (H/F)", SIREN, "closed"),           # no longer open
    ("Comptable fournisseurs", SIREN, "to_approve"),             # another job
])
def test_no_warning_without_an_open_application_at_the_same_employer_for_a_similar_title(
        vault, title, siren, status):
    pid = _waiting_for_approval(vault)
    _other_application(vault, title, siren, status)

    run = _process(vault)

    assert _app(vault, pid).get("warning") is None
    assert run.body["data"]["warnings"] == {}


def test_the_warning_goes_once_the_other_application_is_closed(vault):
    pid = _waiting_for_approval(vault)
    other = _other_application(vault, "Intégrateur Make", SIREN)
    _process(vault)
    _set_status(vault, other, "closed")

    _process(vault, env={"JOBPIPE_NOW": LATER})

    assert _app(vault, pid)["warning"] is None
