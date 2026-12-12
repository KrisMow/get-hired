"""Applications under a Profile (ADR 0004): `apply` creates the one Application a
Posting can ever have, under the Posting's `profile`, and its Drafts and Send pack
use that Profile's CV facts and CV."""

from __future__ import annotations

from test_process_approvals import CV, CV_BYTES, _message, _process, _set_status
from test_score_across_profiles import HYBRID_FACTS, _both
from test_score_postings import _answers, _jev, _score
from test_track_applications import (
    FRIDAY_AFTER, SENT_ON_FRIDAY, _follow_up_drafted, _follow_up_sent, _track,
)
from test_triage_across_profiles import _scored, _switch
from test_triage_sweep import _applications, _label, _posting, _sweep
from test_write_draft import BRIEF, VALID_CONTACT, _app, _application, _draft, _write


def test_apply_creates_the_application_under_the_postings_profile(vault):
    pid = _scored(vault, menuisier=0.55, hybrid=0.41)
    _switch(vault, pid, "hybrid")
    _label(vault, pid, "apply")

    _sweep(vault)

    assert _applications(vault)[pid]["profile"] == "hybrid"


def test_automatic_shortlisting_creates_the_application_under_the_best_scoring_profile(vault):
    pid = _both(vault)
    env = _jev(vault, {pid: _answers(fit={"menuisier": 0.2, "hybrid": 0.9})})

    _score(vault, env)

    assert _applications(vault)[pid]["profile"] == "hybrid"


def _applied(vault, profile: str = "menuisier") -> str:
    """A scored Posting labelled `apply` under `profile`, with its Application."""
    pid = _scored(vault, menuisier=0.55, hybrid=0.41)
    _switch(vault, pid, profile)
    _label(vault, pid, "apply")
    _sweep(vault)
    return pid


def test_switching_the_profile_of_a_posting_with_an_application_is_refused(vault):
    pid = _applied(vault, "menuisier")
    _switch(vault, pid, "hybrid")

    run = _sweep(vault)

    [problem] = run.body["data"]["problems"]
    assert (problem["code"], problem["posting_id"], problem["next_step"]) == (
        "E405", pid, "escalate")
    assert "menuisier" in problem["detail"] and "hybrid" in problem["detail"]
    posting = vault.postings()[pid]
    assert (posting["profile"], posting["label_profile"]) == ("menuisier", "menuisier")
    assert posting["score"] == 0.55  # still menuisier's
    assert {p: a["profile"] for p, a in _applications(vault).items()} == {pid: "menuisier"}

    again = _sweep(vault)
    assert again.body["data"]["problems"] == []


def test_apply_on_an_unscored_posting_found_by_one_profile_uses_that_profile(vault):
    pid = _posting(vault)
    vault.set_frontmatter(f"5-job-postings/{pid}.md", {"found_by": ["hybrid"]})
    _label(vault, pid, "apply")

    run = _sweep(vault)

    posting = vault.postings()[pid]
    assert (posting["status"], posting["profile"], posting["label_profile"]) == (
        "shortlisted", "hybrid", "hybrid")
    assert _applications(vault)[pid]["profile"] == "hybrid"
    assert run.body["data"]["problems"] == []


def test_apply_on_an_unscored_posting_found_by_several_profiles_waits_for_a_profile(vault):
    pid = _posting(vault)  # found by hybrid and menuisier, not scored: no `profile`
    _label(vault, pid, "apply")
    before = (vault.root / "5-job-postings" / f"{pid}.md").read_text(encoding="utf-8")

    run = _sweep(vault)

    [problem] = run.body["data"]["problems"]
    assert (problem["code"], problem["posting_id"], problem["next_step"]) == (
        "E406", pid, "escalate")
    assert "hybrid, menuisier" in problem["detail"]
    assert run.body["data"]["labels"]["apply"] == []
    assert (vault.root / "5-job-postings" / f"{pid}.md").read_text(encoding="utf-8") == before
    assert _applications(vault) == {}

    _switch(vault, pid, "menuisier")  # the Candidate chooses
    again = _sweep(vault)
    assert again.body["data"]["problems"] == []
    assert _applications(vault)[pid]["profile"] == "menuisier"


def test_a_shortlisted_posting_without_a_profile_gets_no_application_until_it_has_one(vault):
    pid = _posting(vault)
    vault.set_frontmatter(f"5-job-postings/{pid}.md", {"status": "shortlisted"})

    run = _sweep(vault)

    assert _applications(vault) == {}
    assert [(p["code"], p["posting_id"]) for p in run.body["data"]["problems"]] == [
        ("E406", pid)]

    vault.set_frontmatter(f"5-job-postings/{pid}.md", {"profile": "hybrid"})
    _sweep(vault)
    assert _applications(vault)[pid]["profile"] == "hybrid"


HYBRID_CV = "2-profiles/hybrid/cv"


def _facts(vault, profile: str, language: str = "fr") -> list[str]:
    note = vault.root / "2-profiles" / profile / "cv" / f"cv_facts--{language}.md"
    return [fact["id"] for fact in vault.note(note)["facts"]]


def _hybrid_application(vault) -> str:
    """A shortlisted Posting with its Application in drafting under hybrid; both
    menuisier and hybrid have CV facts in French."""
    vault.write_cv_facts("menuisier", "fr", ["Pose de cuisines sur mesure en atelier."])
    vault.write_cv_facts("hybrid", "fr", HYBRID_FACTS)
    pid = _posting(vault)
    _label(vault, pid, "apply", "hybrid")
    _sweep(vault)
    vault.set_frontmatter(f"6-job-applications/{pid}.md", {"contact": VALID_CONTACT})
    return pid


def test_the_brief_gives_the_cv_facts_of_the_applications_profile(vault):
    pid = _hybrid_application(vault)

    data = vault.run(BRIEF, "--posting-id", pid).body["data"]

    assert [fact["id"] for fact in data["cv_facts"]] == _facts(vault, "hybrid")
    assert [fact["text"] for fact in data["cv_facts"]] == HYBRID_FACTS


def test_a_draft_may_cite_only_the_cv_facts_of_the_applications_profile(vault):
    pid = _hybrid_application(vault)
    [menuisier] = _facts(vault, "menuisier")
    hybrid = _facts(vault, "hybrid")[0]

    refused = _write(vault, pid, _draft(vault, claims=[
        {"claim": "pose de cuisines", "cv_fact_id": menuisier}]))
    written = _write(vault, pid, _draft(vault, claims=[
        {"claim": "guides utilisateurs", "cv_fact_id": hybrid}]))

    assert (refused.exit_code, refused.body["code"]) == (2, "E505")
    assert written.exit_code == 0, written.stdout


def test_the_send_pack_links_the_cv_of_the_applications_profile_in_the_postings_language(
        vault):
    pid = _hybrid_application(vault)
    assert _write(vault, pid, _draft(vault, claims=[
        {"claim": "guides utilisateurs", "cv_fact_id": _facts(vault, "hybrid")[0]}])
    ).exit_code == 0
    (vault.root / "2-profiles/menuisier/cv/cv--fr--v3--2026-11-20.pdf").write_bytes(CV_BYTES)
    (vault.root / HYBRID_CV / "cv--fr--v1--2026-11-20.pdf").write_bytes(CV_BYTES)
    (vault.root / HYBRID_CV / "cv--en--v2--2026-11-21.pdf").write_bytes(CV_BYTES)
    _set_status(vault, pid, "approved")

    _process(vault)

    assert _app(vault, pid)["cv_file"] == f"{HYBRID_CV}/cv--fr--v1--2026-11-20.pdf"
    assert f"[[{HYBRID_CV}/cv--fr--v1--2026-11-20.pdf]]" in _message(vault, pid)


def test_an_implicit_apply_label_at_approval_counts_for_the_applications_profile(vault):
    pid = _hybrid_application(vault)
    # Shortlisted by its score: no Label yet.
    vault.set_frontmatter(f"5-job-postings/{pid}.md", {"label": None, "label_profile": None})
    assert _write(vault, pid, _draft(vault, claims=[
        {"claim": "guides utilisateurs", "cv_fact_id": _facts(vault, "hybrid")[0]}])
    ).exit_code == 0
    (vault.root / HYBRID_CV / "cv--fr--v1--2026-11-20.pdf").write_bytes(CV_BYTES)
    _set_status(vault, pid, "approved")

    run = _process(vault)

    assert run.body["data"]["labels"]["implicit"] == [pid]
    posting = vault.postings()[pid]
    assert (posting["label"], posting["label_profile"]) == ("apply", "hybrid")


def test_a_bad_fit_rejection_counts_for_the_applications_profile(vault):
    pid = _hybrid_application(vault)
    assert _write(vault, pid, _draft(vault, claims=[
        {"claim": "guides utilisateurs", "cv_fact_id": _facts(vault, "hybrid")[0]}])
    ).exit_code == 0
    vault.set_frontmatter(f"6-job-applications/{pid}.md", {"rejection_reason": "bad_fit"})

    _process(vault)

    posting = vault.postings()[pid]
    assert (posting["label"], posting["label_profile"]) == ("no", "hybrid")


SIREN = "552100554"


def test_the_same_employer_warning_looks_at_open_applications_under_every_profile(vault):
    menuisier = _application(vault)  # "Intégrateur Make", under menuisier
    vault.set_frontmatter(f"5-job-postings/{menuisier}.md", {"company_siren": SIREN})
    hybrid = _posting(vault, title="Intégrateur Make / n8n (H/F)",
                      url="https://jobboard-hebdo.example/jobs/hybrid-make")
    vault.set_frontmatter(f"5-job-postings/{hybrid}.md", {"company_siren": SIREN})
    _label(vault, hybrid, "apply", "hybrid")
    _sweep(vault)
    vault.set_frontmatter(f"6-job-applications/{hybrid}.md", {"contact": VALID_CONTACT})
    vault.write_cv_facts("hybrid", "fr", HYBRID_FACTS)
    assert _write(vault, hybrid, _draft(vault, claims=[
        {"claim": "guides utilisateurs", "cv_fact_id": _facts(vault, "hybrid")[0]}])
    ).exit_code == 0  # hybrid's Application waits for Approval

    run = _process(vault)

    assert run.body["data"]["warnings"] == {hybrid: [menuisier]}
    warning = _app(vault, hybrid)["warning"]
    assert f"[[6-job-applications/{menuisier}]] (menuisier)" in warning
    assert SIREN in warning


def _pause(vault, profile: str) -> None:
    vault.set_frontmatter(f"2-profiles/{profile}/search.md", {"enabled": False})


def test_a_paused_profiles_open_application_is_drafted_approved_sent_and_followed_up(vault):
    pid = _application(vault)  # under menuisier
    _pause(vault, "menuisier")

    assert _write(vault, pid, _draft(vault)).exit_code == 0
    (vault.root / CV).write_bytes(CV_BYTES)
    _set_status(vault, pid, "approved")
    _process(vault, env={"JOBPIPE_NOW": SENT_ON_FRIDAY})
    assert _app(vault, pid)["send_pack"]
    _set_status(vault, pid, "sent")
    _process(vault, env={"JOBPIPE_NOW": SENT_ON_FRIDAY})
    run = _track(vault, FRIDAY_AFTER)
    assert run.body["data"]["follow_ups"]["due"] == [pid]
    _follow_up_drafted(vault, pid)
    _follow_up_sent(vault, pid)

    assert _app(vault, pid)["status"] == "followed_up"


def test_a_reply_to_a_paused_profiles_application_is_tracked(vault):
    pid = _application(vault)
    _pause(vault, "menuisier")
    _sent_by_hand(vault, pid)

    _track(vault, "2026-11-30T18:00:00+00:00", "reply-claire")

    assert _app(vault, pid)["status"] == "replied"


def _sent_by_hand(vault, pid: str) -> None:
    assert _write(vault, pid, _draft(vault)).exit_code == 0
    (vault.root / CV).write_bytes(CV_BYTES)
    for status in ("approved", "sent"):
        _set_status(vault, pid, status)
        _process(vault, env={"JOBPIPE_NOW": SENT_ON_FRIDAY})


def test_a_second_application_is_never_created_whatever_the_profile(vault):
    pid = _applied(vault, "menuisier")
    (vault.root / "6-job-applications" / f"{pid}.md").unlink()
    vault.set_frontmatter(f"5-job-postings/{pid}.md", {"status": "to_triage", "profile": "hybrid"})

    run = _sweep(vault)

    assert _applications(vault) == {}
    assert run.body["data"]["applications"]["created"] == []
