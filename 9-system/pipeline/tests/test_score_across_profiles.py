"""A Posting is scored by every enabled Profile that found it (recorded Jev answers),
each with its own scoring note and search note, in one bundled Jev call; its route is
the best over those Profiles."""

from __future__ import annotations

import pytest

import jev_bodies as jev
from test_score_postings import (
    _answers, _company, _jev, _looked_up, _posting, _record, _score, _sent,
)
from test_triage_sweep import _applications

HYBRID_FACTS = ["Rédaction de guides utilisateurs pour un outil interne d'IA.",
                "Formation de 20 collègues à l'usage d'assistants IA."]


def _both(vault, **overrides: str) -> str:
    """A Posting found by menuisier and hybrid, with hybrid's CV facts on file."""
    vault.write_cv_facts("hybrid", "fr", HYBRID_FACTS)
    pid = _posting(vault, **overrides)
    vault.set_frontmatter(f"5-job-postings/{pid}.md", {"found_by": ["hybrid", "menuisier"]})
    return pid


def test_a_posting_shortlisted_by_one_profile_and_archived_by_another_is_shortlisted(vault):
    pid = _both(vault)
    env = _jev(vault, {pid: _answers(fit={"menuisier": 0.2, "hybrid": 0.9})})

    run = _score(vault, env)

    posting = vault.postings()[pid]
    assert (posting["route"], posting["status"]) == ("draft", "shortlisted")
    assert posting["profile"] == "hybrid"
    assert posting["score"] == 0.9
    assert posting["other_profiles"] == "menuisier 0.20"
    assert posting["profiles"]["hybrid"]["route"] == "draft"
    menuisier = posting["profiles"]["menuisier"]
    assert (menuisier["route"], menuisier["archive_reason"], menuisier["score"]) == (
        "archive", "low_score", 0.2)
    assert run.body["data"]["shortlisted"] == [pid]
    assert list(_applications(vault)) == [pid]


def test_a_paused_profile_in_found_by_does_not_score_the_posting(vault):
    pid = _both(vault)
    vault.set_frontmatter("2-profiles/hybrid/search.md", {"enabled": False})
    env = _jev(vault, {pid: _answers(fit=0.9)})

    run = _score(vault, env)

    posting = vault.postings()[pid]
    assert list(posting["profiles"]) == ["menuisier"]
    assert (posting["profile"], posting["other_profiles"]) == ("menuisier", None)
    assert run.body["data"]["profiles"] == {pid: {"menuisier": "draft"}}
    sent = _sent(vault, pid)
    assert not [qid for qid in sent["questions"] if qid.startswith("hybrid")]
    assert list(sent["state"]["candidate"]) == ["menuisier"]


def test_each_profile_routes_with_its_own_scoring_note(vault):
    pid = _both(vault)
    env = _jev(vault, {pid: _answers(fit={"menuisier": 0.6, "hybrid": 0.6})})
    vault.set_frontmatter("2-profiles/hybrid/scoring.md", {"thresholds": {"shortlist": 0.55}})

    _score(vault, env)

    posting = vault.postings()[pid]
    assert {slug: entry["route"] for slug, entry in posting["profiles"].items()} == {
        "hybrid": "draft", "menuisier": "triage"}
    assert (posting["profile"], posting["status"]) == ("hybrid", "shortlisted")


def test_each_profile_judges_the_years_against_its_own_search_note(vault):
    pid = _both(vault, text="Vous justifiez de 8 ans d'expérience minimum en intégration.")
    env = _jev(vault, {pid: _answers(years_stated=0.95, fit={"menuisier": 0.9, "hybrid": 0.9})})
    vault.set_frontmatter("2-profiles/menuisier/search.md", {"max_years_required": 5})
    vault.set_frontmatter("2-profiles/hybrid/search.md", {"max_years_required": 10})

    _score(vault, env)

    posting = vault.postings()[pid]
    assert posting["profiles"]["menuisier"]["archive_reason"] == "too_senior"
    assert posting["profiles"]["hybrid"]["route"] == "draft"
    assert (posting["profile"], posting["route"]) == ("hybrid", "draft")


def test_each_profile_weighs_the_salary_against_its_own_target(vault):
    pid = _both(vault, salary="2 000 € net / mois")
    env = _jev(vault, {pid: _answers(fit={"menuisier": 0.5, "hybrid": 0.5})})
    for slug, target in (("menuisier", 2000), ("hybrid", 3000)):
        vault.set_frontmatter(f"2-profiles/{slug}/scoring.md", {"salary": {
            "enabled": True, "target_net_monthly": target, "weight": 1}})

    _score(vault, env)

    profiles = vault.postings()[pid]["profiles"]
    assert profiles["menuisier"]["score_answers"] == {"must_cov": 0.5, "salary": 1.0}
    assert profiles["hybrid"]["score_answers"] == {"must_cov": 0.5, "salary": 0.0}
    assert (profiles["menuisier"]["score"], profiles["hybrid"]["score"]) == (0.75, 0.25)


def test_a_posting_archived_by_every_profile_lists_each_profiles_reason(vault):
    pid = _both(vault, text="Vous justifiez de 8 ans d'expérience minimum en intégration.")
    env = _jev(vault, {pid: _answers(years_stated=0.95, fit={"menuisier": 0.9, "hybrid": 0.1})})
    vault.set_frontmatter("2-profiles/menuisier/search.md", {"max_years_required": 5})
    vault.set_frontmatter("2-profiles/hybrid/search.md", {"max_years_required": 10})

    run = _score(vault, env)

    posting = vault.postings()[pid]
    assert posting["status"] == "archived"
    assert {slug: entry["archive_reason"] for slug, entry in posting["profiles"].items()} == {
        "hybrid": "low_score", "menuisier": "too_senior"}
    assert run.body["data"]["profiles"] == {pid: {"hybrid": "low_score",
                                                  "menuisier": "too_senior"}}
    assert (posting["profile"], posting["archive_reason"]) == ("hybrid", "low_score")
    assert posting["other_profiles"] == "menuisier –"


def test_the_profiles_map_keeps_each_profiles_gates_fit_and_flags(vault):
    pid = _both(vault)
    env = _jev(vault, {pid: _answers(vivier=0.4, fit={"menuisier": 0.7, "hybrid": 0.1})})

    _score(vault, env)

    posting = vault.postings()[pid]
    hybrid = posting["profiles"]["hybrid"]
    assert hybrid["gates"] == {"training_funnel": 0.98, "vivier": 0.6,
                               "too_senior": 0.97, "lead_role": 0.97}
    assert hybrid["unsure_gates"] == ["vivier"]
    assert (hybrid["must_cov"], hybrid["hard_miss"], hybrid["score"]) == (0.1, 1, 0.1)
    assert hybrid["flags"] == {}
    # menuisier is the better Profile: the flat fields hold its values
    assert posting["profile"] == "menuisier"
    assert (posting["must_cov"], posting["hard_miss"], posting["score"]) == (0.7, 0, 0.7)
    assert posting["other_profiles"] == "hybrid 0.10"


def test_other_profiles_lists_the_other_scores_best_first(vault):
    vault.write_cv_facts("creative", "fr", ["Illustration de supports pour un festival."])
    vault.set_frontmatter("2-profiles/creative/search.md", {"enabled": True})
    pid = _both(vault)
    vault.set_frontmatter(f"5-job-postings/{pid}.md",
                          {"found_by": ["creative", "hybrid", "menuisier"]})
    env = _jev(vault, {pid: _answers(fit={"menuisier": 0.41, "hybrid": 0.62, "creative": 0.9})})

    _score(vault, env)

    posting = vault.postings()[pid]
    assert (posting["profile"], posting["score"]) == ("creative", 0.9)
    assert posting["other_profiles"] == "hybrid 0.62 · menuisier 0.41"


def test_a_posting_found_only_by_paused_profiles_is_not_scored(vault):
    pid = _posting(vault)
    vault.set_frontmatter(f"5-job-postings/{pid}.md", {"found_by": ["creative"]})

    run = _score(vault, _jev(vault, {}))

    assert run.body["data"]["not_scored"] == {pid: "no_enabled_profile"}
    posting = vault.postings()[pid]
    assert (posting["status"], posting["score"], posting["profiles"]) == ("to_triage", None, {})


def _calls(vault, pid: str) -> int:
    return len(list((vault.root / "9-system/data" / "raw").glob(f"*/jev/score-{pid}-*.json")))


def test_the_profiles_share_one_jev_call_with_prefixed_questions_and_their_own_evidence(vault):
    pid = _both(vault)

    _score(vault, _jev(vault, {pid: _answers(fit={"menuisier": 0.9, "hybrid": 0.9})}))

    assert _calls(vault, pid) == 1
    sent = _sent(vault, pid)
    questions = set(sent["questions"])
    assert {"req_1_kind", "hybrid__req_1_met", "menuisier__req_1_met"} <= questions
    assert not [qid for qid in questions if qid.startswith("req_") and qid != "req_1_kind"]
    for gate in ("training_funnel", "vivier", "years_stated", "lead_role"):
        assert gate in questions  # asked once, shared by both Profiles
    evidence = {slug: candidate["evidence"] for slug, candidate in sent["state"]["candidate"].items()}
    assert set(evidence) == {"hybrid", "menuisier"}
    assert evidence["hybrid"] == [f"Experience: {fact}" for fact in HYBRID_FACTS]
    assert evidence["menuisier"] != evidence["hybrid"]
    met = sent["questions"]["hybrid__req_1_met"]["instructions"]
    assert "`candidate.hybrid.evidence`" in met


def test_each_profile_reads_its_cv_facts_in_the_postings_language(vault):
    pid = _both(vault)
    vault.write_cv_facts("hybrid", "en", ["Wrote user guides for an in-house AI tool."])
    vault.set_frontmatter(f"5-job-postings/{pid}.md", {"language": "en"})

    _score(vault, _jev(vault, {pid: _answers(fit={"menuisier": 0.9, "hybrid": 0.9})}))

    evidence = _sent(vault, pid)["state"]["candidate"]
    assert evidence["hybrid"]["evidence"] == ["Experience: Wrote user guides for an in-house AI tool."]
    assert evidence["menuisier"]["evidence"]  # no English CV facts: its French ones


def test_a_profile_without_cv_facts_is_judged_without_fit_and_left_unscored(vault):
    pid = _posting(vault)  # only menuisier has CV facts (written by _jev below)
    vault.set_frontmatter(f"5-job-postings/{pid}.md", {"found_by": ["hybrid", "menuisier"]})

    _score(vault, _jev(vault, {pid: _answers(fit=0.9)}))

    posting = vault.postings()[pid]
    assert not [qid for qid in _sent(vault, pid)["questions"] if qid.startswith("hybrid")]
    hybrid = posting["profiles"]["hybrid"]
    assert (hybrid["score"], hybrid["must_cov"], hybrid["route"]) == (None, None, "triage")
    assert (posting["profile"], posting["route"]) == ("menuisier", "draft")


def test_the_company_is_looked_up_once_whatever_the_number_of_profiles(vault):
    pid = _both(vault, company="Conseil Numerique")
    env = _jev(vault, {pid: _answers(fit={"menuisier": 0.8, "hybrid": 0.8})},
               register={"Conseil Numerique": (200, [_company("Conseil Numerique",
                                                              "222222222", "62.02A")])})

    _score(vault, env)

    assert _looked_up(vault) == ["Conseil Numerique"]
    posting = vault.postings()[pid]
    assert posting["poster_type"] == "esn"
    # the register's ESN rule settles both Profiles: neither shortlists any more
    assert {slug: (entry["priority"], entry["route"])
            for slug, entry in posting["profiles"].items()} == {
        "hybrid": (0.65, "triage"), "menuisier": (0.65, "triage")}
    assert _applications(vault) == {}


def test_the_company_is_looked_up_when_any_profile_is_about_to_shortlist(vault):
    pid = _both(vault, company="Atelier Bois")
    env = _jev(vault, {pid: _answers(fit={"menuisier": 0.2, "hybrid": 0.8})},
               register={"Atelier Bois": (200, [_company("Atelier Bois", "111111111",
                                                         "16.23Z")])})

    _score(vault, env)

    assert _looked_up(vault) == ["Atelier Bois"]
    posting = vault.postings()[pid]
    assert posting["profiles"]["menuisier"]["archive_reason"] == "low_score"
    assert (posting["profile"], posting["status"]) == ("hybrid", "shortlisted")


def test_the_cost_of_the_one_bundled_call_counts_once_for_all_profiles(vault):
    pid = _both(vault)
    answers = _answers(fit={"menuisier": 0.9, "hybrid": 0.9})
    env = _jev(vault, {pid: answers})
    _record(env, pid, {"status": 200, "body": jev.body(answers, input_tokens=50_000_000)})

    run = _score(vault, env)

    assert run.body["cost_eur"] == pytest.approx(2.10 * 0.86)


def test_the_one_call_for_every_profile_uses_the_shared_pinned_model(vault):
    pid = _both(vault)
    env = _jev(vault, {pid: _answers(fit={"menuisier": 0.9, "hybrid": 0.9})})
    vault.set_frontmatter("3-settings/jev.md", {"jev": {"model": "jev-1.13.0"}})

    _score(vault, env)

    assert _sent(vault, pid)["model"] == "jev-1.13.0"
    assert set(vault.postings()[pid]["profiles"]) == {"hybrid", "menuisier"}


def _found_later_by_hybrid(vault, pid: str) -> None:
    """hybrid finds the Posting after menuisier's judgement (postings.found_again, or a
    merge of duplicates: either only adds to `found_by`)."""
    vault.write_cv_facts("hybrid", "fr", HYBRID_FACTS)
    vault.set_frontmatter(f"5-job-postings/{pid}.md", {"found_by": ["hybrid", "menuisier"]})


def test_a_profile_that_finds_a_scored_posting_later_judges_it_on_the_next_run(vault):
    pid = _posting(vault)
    _score(vault, _jev(vault, {pid: _answers(fit=0.6)}))
    assert vault.postings()[pid]["route"] == "triage"
    _found_later_by_hybrid(vault, pid)

    run = _score(vault, _jev(vault, {pid: _answers(fit={"hybrid": 0.9})}))

    posting = vault.postings()[pid]
    assert (posting["profile"], posting["route"], posting["status"]) == (
        "hybrid", "draft", "shortlisted")
    assert posting["profiles"]["menuisier"]["score"] == 0.6
    assert posting["profiles"]["hybrid"]["score"] == 0.9
    assert posting["other_profiles"] == "menuisier 0.60"
    assert run.body["data"]["profiles"] == {pid: {"hybrid": "draft", "menuisier": "triage"}}
    assert list(_applications(vault)) == [pid]
    second = _sent(vault, pid)  # the day's saved request is the latest one
    # only hybrid is asked the second time: menuisier's judgement is kept, not redone
    assert not [qid for qid in second["questions"] if qid.startswith("menuisier__")]
    assert list(second["state"]["candidate"]) == ["hybrid"]


def test_a_posting_archived_by_its_score_is_judged_by_a_profile_that_finds_it_later(vault):
    pid = _posting(vault)
    _score(vault, _jev(vault, {pid: _answers(fit=0.1)}))
    assert vault.postings()[pid]["archive_reason"] == "low_score"
    _found_later_by_hybrid(vault, pid)

    _score(vault, _jev(vault, {pid: _answers(fit={"hybrid": 0.6})}))

    posting = vault.postings()[pid]
    assert (posting["profile"], posting["route"], posting["status"]) == (
        "hybrid", "triage", "to_triage")
    assert posting["archive_reason"] is None
    assert posting["profiles"]["menuisier"]["archive_reason"] == "low_score"


def test_a_posting_every_finding_profile_has_judged_is_not_sent_to_jev_again(vault):
    pid = _both(vault)
    _score(vault, _jev(vault, {pid: _answers(fit={"menuisier": 0.6, "hybrid": 0.6})}))

    run = _score(vault, _jev(vault, {}))  # no recording: asking Jev would crash

    assert run.body["data"]["profiles"] == {}


def test_a_labelled_posting_is_not_judged_again_by_a_profile_that_finds_it_later(vault):
    pid = _posting(vault)
    _score(vault, _jev(vault, {pid: _answers(fit=0.6)}))
    _found_later_by_hybrid(vault, pid)
    vault.set_frontmatter(f"5-job-postings/{pid}.md", {"label": "maybe"})

    _score(vault, _jev(vault, {}))  # no recording: asking Jev would crash

    assert list(vault.postings()[pid]["profiles"]) == ["menuisier"]
