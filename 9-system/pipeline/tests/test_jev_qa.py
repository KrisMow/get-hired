"""A Draft that passes the code QA check is also checked by Jev (recorded answers):
claims backed by CV facts, a specific detail of the Posting, not sendable unchanged
to any company, no generic flattery. Failures feed the same rewrite loop."""

from __future__ import annotations

import json

import pytest

import jev_bodies as jev
from test_score_postings import JEV_ENV
from test_write_draft import BANNED, BRIEF, _app, _application, _draft, _write


def _good(claims: int = 1, **overrides: float) -> dict:
    """Jev's answers (P(yes)) for a Draft that passes every Jev check."""
    answers = {"claims_backed": 0.95, "posting_detail": 0.9, "sendable_anywhere": 0.1,
               "flattery": 0.05, **{f"claim_{n}": 0.95 for n in range(1, claims + 1)}}
    answers.update(overrides)
    return {qid: jev.noul(p) for qid, p in answers.items()}


def _jev(vault, pid: str, *attempts: dict | None, kind: str = "initial") -> dict[str, str]:
    """Record Jev's answers to each QA attempt of the Draft (None: no recording, so a
    call for that attempt crashes the tool); returns the env."""
    recordings = vault.scratch / f"recordings-{len(list(vault.scratch.iterdir()))}"
    (recordings / "jev").mkdir(parents=True)
    for attempt, answers in enumerate(attempts, start=1):
        if answers is not None:
            (recordings / "jev" / f"qa-{pid}-{kind}-{attempt}.json").write_text(
                json.dumps({"status": 200, "body": jev.body(answers)}), encoding="utf-8")
    vault.write_env(JEV_ENV)
    return {"JOBPIPE_RECORDINGS_DIR": str(recordings)}


def _jev_requests(vault) -> list[dict]:
    """Every QA request sent to Jev, from 9-system/data/raw."""
    return [json.loads(path.read_text(encoding="utf-8"))["request"]
            for path in sorted((vault.root / "9-system/data" / "raw").glob("*/jev/qa-*.json"))]


# ---------- Jev checks run only on Drafts that passed the code checks ----------

def test_a_draft_that_passes_the_code_checks_is_checked_by_jev_too(vault):
    pid = _application(vault)
    env = _jev(vault, pid, _good())

    run = _write(vault, pid, _draft(vault), env=env)

    assert run.exit_code == 0, run.stdout + run.stderr
    assert len(_jev_requests(vault)) == 1
    assert _app(vault, pid)["status"] == "to_approve"


def test_a_draft_that_fails_the_code_checks_is_not_sent_to_jev(vault):
    pid = _application(vault)
    env = _jev(vault, pid, None)  # a Jev call would find no recording

    run = _write(vault, pid, _draft(vault, text=BANNED), env=env)

    assert run.body["code"] == "E504", run.stdout + run.stderr
    assert _jev_requests(vault) == []
    [result] = _app(vault, pid)["drafts"][0]["qa"]
    assert result["jev"] == {"ran": False, "reason": "code_checks_failed"}


def test_without_jev_the_draft_passes_on_the_code_checks_and_says_so(vault):
    pid = _application(vault)  # no JEV_API_KEY in .env

    run = _write(vault, pid, _draft(vault))

    assert run.exit_code == 0, run.stdout
    assert "jev_qa_skipped" in run.body["checks"]
    [result] = _app(vault, pid)["drafts"][0]["qa"]
    assert result["jev"] == {"ran": False, "reason": "jev_unavailable"}


# ---------- Each failed Jev check returns a specific hint ----------

@pytest.mark.parametrize(("answers", "code", "rule", "words"), [
    (_good(claims_backed=0.2), "E505", "jev_unbacked_statement", "no CV fact supports"),
    (_good(posting_detail=0.1), "E506", "jev_no_posting_detail", "specific to this Posting"),
    (_good(sendable_anywhere=0.8), "E506", "jev_sendable_anywhere", "unchanged to any company"),
    (_good(flattery=0.7), "E504", "jev_flattery", "flatters the company"),
])
def test_each_failed_jev_check_returns_its_own_hint(vault, answers, code, rule, words):
    pid = _application(vault)

    run = _write(vault, pid, _draft(vault), env=_jev(vault, pid, answers))

    assert run.exit_code == 2, run.stdout + run.stderr
    assert run.body["code"] == code
    assert run.body["next_step"] == "fix_request"
    assert "2 rewrite(s) left" in run.body["hint"]
    [failure] = run.body["data"]["failures"]
    assert (failure["code"], failure["rule"]) == (code, rule)
    assert words in failure["hint"]
    assert _app(vault, pid)["status"] == "drafting"


def test_a_claim_jev_finds_unbacked_is_named_with_its_cv_fact(vault):
    pid = _application(vault)
    draft = _draft(vault)
    [claim] = draft["claims"]

    run = _write(vault, pid, draft, env=_jev(vault, pid, _good(claim_1=0.15)))

    [failure] = run.body["data"]["failures"]
    assert (failure["code"], failure["rule"]) == ("E505", "jev_claim_not_backed")
    assert claim["claim"] in failure["hint"]
    assert claim["cv_fact_id"] in failure["hint"]


def test_the_brief_passes_jev_hints_back_as_qa_feedback(vault):
    pid = _application(vault)
    _write(vault, pid, _draft(vault), env=_jev(vault, pid, _good(flattery=0.9)))

    data = vault.run(BRIEF, "--posting-id", pid).body["data"]

    assert [item["rule"] for item in data["qa_feedback"]] == ["jev_flattery"]
    assert data["qa_attempts_left"] == 2


def test_jev_out_of_shape_is_a_wait_and_uses_no_attempt(vault):
    pid = _application(vault)
    before = _app(vault, pid)

    run = _write(vault, pid, _draft(vault), env=_jev(vault, pid, {"flattery": {"p": 0.1}}))

    assert run.body["code"] == "E401", run.stdout + run.stderr
    assert run.body["next_step"] == "wait"
    assert _app(vault, pid) == before


# ---------- The same rewrite cap ----------

def test_jev_failures_count_toward_the_rewrite_cap_and_the_third_gives_e507(vault):
    pid = _application(vault)
    # Attempt 1 fails the code checks (no Jev call), 2 and 3 fail Jev.
    env = _jev(vault, pid, None, _good(posting_detail=0.1), _good(sendable_anywhere=0.9))

    first = _write(vault, pid, _draft(vault, text=BANNED), env=env)
    second = _write(vault, pid, _draft(vault), env=env)
    third = _write(vault, pid, _draft(vault), env=env)

    assert (first.body["code"], second.body["code"]) == ("E504", "E506")
    assert "1 rewrite(s) left" in second.body["hint"]
    assert third.exit_code == 5
    assert third.body["code"] == "E507"
    assert third.body["next_step"] == "escalate"
    assert [f["rule"] for f in third.body["data"]["failures"]] == ["jev_sendable_anywhere"]
    application = _app(vault, pid)
    assert application["status"] == "to_approve"
    [entry] = application["drafts"]
    assert (entry["qa_attempts"], entry["qa_flagged"]) == (3, True)


def test_a_claim_jev_keeps_finding_unbacked_reaches_the_rewrite_cap(vault):
    pid = _application(vault)
    unbacked = _good(claim_1=0.1)
    env = _jev(vault, pid, unbacked, unbacked, unbacked)

    runs = [_write(vault, pid, _draft(vault), env=env) for _ in range(3)]

    assert [run.body["code"] for run in runs] == ["E505", "E505", "E507"]
    assert all(run.body["data"]["failures"][0]["rule"] == "jev_claim_not_backed"
               for run in runs)
    [entry] = _app(vault, pid)["drafts"]
    assert (entry["qa_attempts"], entry["qa_flagged"]) == (3, True)


def test_what_the_jev_check_cost_is_reported(vault):
    pid = _application(vault)
    env = _jev(vault, pid, _good())
    recording = next((vault.scratch.glob("recordings-*/jev/qa-*.json")))
    recording.write_text(json.dumps({"status": 200, "body": jev.body(
        _good(), input_tokens=10_000_000)}), encoding="utf-8")

    run = _write(vault, pid, _draft(vault), env=env)

    assert run.exit_code == 0, run.stdout + run.stderr
    assert run.body["cost_eur"] == pytest.approx(0.42 * 0.86)


def test_the_questions_go_with_the_pinned_model(vault):
    pid = _application(vault)
    vault.set_frontmatter("3-settings/jev.md", {"jev": {"model": "jev-1.13.0"}})

    _write(vault, pid, _draft(vault), env=_jev(vault, pid, _good()))

    [request] = _jev_requests(vault)
    assert request["model"] == "jev-1.13.0"
    assert {q["type"] for q in request["questions"].values()} == {"noul"}


def test_a_rewrite_that_passes_jev_goes_to_approval(vault):
    pid = _application(vault)
    env = _jev(vault, pid, _good(flattery=0.9), _good())
    _write(vault, pid, _draft(vault), env=env)

    run = _write(vault, pid, _draft(vault), env=env)

    assert run.exit_code == 0, run.stdout
    assert "jev_qa_passed" in run.body["checks"]
    assert _app(vault, pid)["status"] == "to_approve"


# ---------- Recorded per Draft alongside the code QA results ----------

def test_jev_results_are_recorded_per_draft_beside_the_code_results(vault):
    pid = _application(vault)
    env = _jev(vault, pid, None, _good(flattery=0.9), _good())
    _write(vault, pid, _draft(vault, text=BANNED), env=env)
    _write(vault, pid, _draft(vault), env=env)
    _write(vault, pid, _draft(vault), env=env)

    [entry] = _app(vault, pid)["drafts"]

    code_failed, jev_failed, passed = entry["qa"]
    assert code_failed["jev"] == {"ran": False, "reason": "code_checks_failed"}
    assert [f["rule"] for f in code_failed["failures"]] == ["banned_phrase"]
    assert jev_failed["passed"] is False
    assert jev_failed["jev"]["ran"] is True and jev_failed["jev"]["passed"] is False
    assert jev_failed["jev"]["fail_p"]["flattery"] == 0.9
    assert [(f["code"], f["rule"]) for f in jev_failed["failures"]] == [("E504", "jev_flattery")]
    assert passed["passed"] is True
    assert passed["jev"]["passed"] is True
    assert set(passed["jev"]["fail_p"]) == {"claims_backed", "posting_detail",
                                            "sendable_anywhere", "flattery", "claim_1"}


# ---------- Only the anonymised Draft, the CV facts and the Posting go to Jev ----------

def test_nothing_sent_to_jev_holds_a_value_from_the_identity_note(vault):
    pid = _application(vault)
    # The Posting's text quotes the Candidate (an alert addressed to them, say).
    vault.set_frontmatter(f"5-job-postings/{pid}.md", {
        "text": "Bonjour Camille Durand, répondez à camille.durand@example.org ou au "
                "06 12 34 56 78. Nous automatisons les relances clients dans HubSpot."})

    run = _write(vault, pid, _draft(vault), env=_jev(vault, pid, _good()))

    assert run.exit_code == 0, run.stdout + run.stderr
    [request] = _jev_requests(vault)
    sent = json.dumps(request, ensure_ascii=False)
    for value in ("Camille", "Durand", "camille.durand", "12 34 56 78"):
        assert value not in sent
    assert set(request["state"]) == {"draft", "claims", "cv_facts", "posting"}
    assert "{{FIRST_NAME}}" in request["state"]["draft"]["text"]
    assert "HubSpot" in request["state"]["posting"]["text"]


# ---------- Each claim is checked against the text of its own CV fact ----------

def test_each_claim_goes_to_jev_beside_the_text_of_the_cv_fact_it_cites(vault):
    pid = _application(vault)
    draft = _draft(vault)
    [claim] = draft["claims"]
    fact_text = _fact_texts(vault)[claim["cv_fact_id"]]

    run = _write(vault, pid, draft, env=_jev(vault, pid, _good()))

    assert run.exit_code == 0, run.stdout + run.stderr
    [request] = _jev_requests(vault)
    assert request["state"]["claims"]["claim_1"] == {"claim": claim["claim"],
                                                     "cv_fact": fact_text}
    assert "claims.claim_1" in request["questions"]["claim_1"]["instructions"]
    sent = json.dumps(request, ensure_ascii=False)
    assert "cv_fact_id" not in sent and claim["cv_fact_id"] not in sent


def test_draft_qa_never_sends_a_fact_about_the_candidates_own_age_or_health(vault):
    pid = _application(vault)
    vault.set_frontmatter("2-profiles/menuisier/cv/cv_facts--fr.md", {"facts": [
        {"id": "cvf-insurer", "section": "Expérience",
         "text": "Built a claims-tracking tool for a health insurer"},
        {"id": "cvf-born", "section": "Divers", "text": "Née en 1985"},
    ]})
    draft = _draft(vault, claims=[
        {"claim": "built a claims tool for a health insurer", "cv_fact_id": "cvf-insurer"},
        {"claim": "born in the eighties", "cv_fact_id": "cvf-born"}])

    run = _write(vault, pid, draft, env=_jev(vault, pid, _good(claims=2)))

    assert run.exit_code == 0, run.stdout + run.stderr
    [request] = _jev_requests(vault)
    state = request["state"]
    assert state["cv_facts"] == ["Built a claims-tracking tool for a health insurer"]
    assert state["claims"]["claim_1"]["cv_fact"] == (
        "Built a claims-tracking tool for a health insurer")
    assert state["claims"]["claim_2"]["cv_fact"] == ""
    assert "1985" not in json.dumps(request, ensure_ascii=False)


def test_every_check_is_one_question_with_true_and_false_criteria(vault):
    pid = _application(vault)

    _write(vault, pid, _draft(vault), env=_jev(vault, pid, _good()))

    [request] = _jev_requests(vault)
    for qid in ("posting_detail", "sendable_anywhere", "claims_backed", "flattery", "claim_1"):
        question = request["questions"][qid]
        assert set(question["criteria"]) == {"true", "false"}, qid
        assert all(question["criteria"].values()), qid
        assert " or " not in question["instructions"], qid
        assert "answer no" not in question["instructions"].lower(), qid


# ---------- An unsure check flags the Draft instead of forcing a rewrite ----------

def test_an_unsure_check_sends_the_draft_to_approval_flagged_without_a_rewrite(vault):
    pid = _application(vault)

    run = _write(vault, pid, _draft(vault), env=_jev(vault, pid, _good(posting_detail=0.5)))

    assert run.exit_code == 0, run.stdout + run.stderr
    assert run.body["data"]["qa_flagged"] is True
    assert run.body["data"]["failures"] == []
    assert [u["check"] for u in run.body["data"]["unsure"]] == ["posting_detail"]
    assert "jev_qa_unsure" in run.body["checks"]
    application = _app(vault, pid)
    assert application["status"] == "to_approve"
    [entry] = application["drafts"]
    assert (entry["qa_attempts"], entry["qa_flagged"]) == (1, True)
    assert entry["qa_unsure"] == ["specific to this job"]
    assert entry["qa"][0]["jev"]["unsure"] == ["posting_detail"]


def test_a_clear_failure_beside_an_unsure_check_still_asks_for_a_rewrite(vault):
    pid = _application(vault)

    run = _write(vault, pid, _draft(vault),
                 env=_jev(vault, pid, _good(posting_detail=0.5, flattery=0.9)))

    assert run.body["code"] == "E504", run.stdout + run.stderr
    assert "2 rewrite(s) left" in run.body["hint"]
    [entry] = _app(vault, pid)["drafts"]
    assert entry["qa_flagged"] is False
    assert _app(vault, pid)["status"] == "drafting"


def test_a_draft_jev_is_sure_about_is_not_flagged(vault):
    pid = _application(vault)

    run = _write(vault, pid, _draft(vault), env=_jev(vault, pid, _good()))

    assert run.body["data"]["qa_flagged"] is False
    assert run.body["data"]["unsure"] == []
    [entry] = _app(vault, pid)["drafts"]
    assert (entry["qa_flagged"], entry["qa_unsure"]) == (False, [])


def _fact_texts(vault) -> dict[str, str]:
    facts = vault.note(vault.root / "2-profiles" / "menuisier" / "cv" / "cv_facts--fr.md")["facts"]
    return {fact["id"]: fact["text"] for fact in facts}
