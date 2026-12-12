"""Triage across Profiles (ADR 0004): each Posting is triaged once, under its `profile`.
The Candidate can switch `profile` in the Base before setting the Label; the sweep
then shows that Profile's score and records the Label against it (`label_profile`)."""

from __future__ import annotations

from test_triage_sweep import _label, _posting, _sweep


def _entry(score: float | None, route: str = "triage") -> dict:
    return {"score": score, "priority": score, "confidence": 0.9, "route": route,
            "archive_reason": None if route != "archive" else "low_score",
            "gates": {"vivier": 0.97}, "unsure_gates": [],
            "score_answers": {"must_cov": score}, "must_cov": score, "hard_miss": 0,
            "nice_cov": None, "flags": {}}


def _scored(vault, url: str = "https://jobboard-hebdo.example/jobs/1", **scores) -> str:
    """A Posting in Triage scored by both enabled Profiles, under menuisier (the best),
    the way score_postings leaves it."""
    scores = scores or {"menuisier": 0.55, "hybrid": 0.41}
    pid = _posting(vault, url=url)
    best = max(scores, key=lambda slug: scores[slug])
    others = " · ".join(f"{slug} {scores[slug]:.2f}"
                        for slug in sorted(scores, key=lambda s: -scores[s]) if slug != best)
    vault.set_frontmatter(f"5-job-postings/{pid}.md", {
        **{key: value for key, value in _entry(scores[best]).items()
           if key in ("score", "priority", "confidence", "gates", "score_answers",
                      "must_cov", "hard_miss", "nice_cov")},
        "profile": best, "other_profiles": others,
        "profiles": {slug: _entry(score) for slug, score in sorted(scores.items())},
    })
    return pid


def _switch(vault, pid: str, profile: str) -> None:
    vault.set_frontmatter(f"5-job-postings/{pid}.md", {"profile": profile})


def test_a_label_counts_for_the_profile_the_posting_is_under(vault):
    pid = _scored(vault)
    _label(vault, pid, "no")

    _sweep(vault)

    posting = vault.postings()[pid]
    assert (posting["label"], posting["label_profile"]) == ("no", "menuisier")


def test_a_label_set_after_switching_profile_counts_for_the_chosen_profile(vault):
    pid = _scored(vault)
    _switch(vault, pid, "hybrid")
    _label(vault, pid, "apply")

    _sweep(vault)

    posting = vault.postings()[pid]
    assert (posting["label"], posting["label_profile"]) == ("apply", "hybrid")
    assert posting["profile"] == "hybrid"


def test_switching_profile_shows_that_profiles_score_with_the_others_beside_it(vault):
    pid = _scored(vault, menuisier=0.55, hybrid=0.41)
    _switch(vault, pid, "hybrid")

    run = _sweep(vault)

    posting = vault.postings()[pid]
    assert (posting["profile"], posting["score"], posting["priority"]) == ("hybrid", 0.41, 0.41)
    assert posting["must_cov"] == 0.41
    assert posting["other_profiles"] == "menuisier 0.55"
    assert (posting["status"], posting["label"]) == ("to_triage", None)
    assert run.body["data"]["profiles_switched"] == {pid: "hybrid"}
    assert [e["detail"] for e in posting["events"] if e["type"] == "profile_switched"] \
        == ["menuisier -> hybrid"]

    again = _sweep(vault)
    assert again.body["data"]["profiles_switched"] == {}
    assert vault.postings()[pid] == posting


def test_switching_to_a_profile_that_did_not_score_the_posting_shows_no_score(vault):
    pid = _scored(vault, menuisier=0.55, hybrid=0.41)
    _switch(vault, pid, "creative")  # paused, so it never judged this Posting
    _label(vault, pid, "maybe")

    _sweep(vault)

    posting = vault.postings()[pid]
    assert (posting["profile"], posting["label_profile"]) == ("creative", "creative")
    assert (posting["score"], posting["priority"], posting["must_cov"]) == (None, None, None)
    assert posting["other_profiles"] == "menuisier 0.55 · hybrid 0.41"


def test_maybe_goes_stale_after_seven_days_whatever_the_profile(vault):
    pid = _scored(vault)
    _switch(vault, pid, "hybrid")
    _label(vault, pid, "maybe")
    _sweep(vault)  # 2026-11-29 07:00: the sweep first sees the Label

    _sweep(vault, at="2026-12-06T06:59:00+00:00")
    assert vault.postings()[pid]["status"] == "to_triage"
    run = _sweep(vault, at="2026-12-06T07:00:00+00:00")

    posting = vault.postings()[pid]
    assert (posting["status"], posting["archive_reason"]) == ("archived", "stale")
    assert (posting["label"], posting["label_profile"]) == ("maybe", "hybrid")
    assert run.body["data"]["archived"]["stale"] == [pid]


def test_a_new_posting_has_no_label_profile_yet(vault):
    pid = _posting(vault)
    assert vault.postings()[pid]["label_profile"] is None


def test_an_unscored_posting_is_labelled_under_the_profile_the_candidate_gives_it(vault):
    pid = _posting(vault)  # found by hybrid and menuisier, not scored: no `profile`
    _label(vault, pid, "no")
    _sweep(vault)
    assert vault.postings()[pid]["label_profile"] is None

    other = _posting(vault, url="https://jobboard-hebdo.example/jobs/2")
    _switch(vault, other, "hybrid")
    _label(vault, other, "no")
    run = _sweep(vault)
    assert vault.postings()[other]["label_profile"] == "hybrid"
    assert run.body["data"]["profiles_switched"] == {}


def test_a_profile_that_is_not_in_the_vault_is_left_for_the_candidate_to_fix(vault):
    pid = _scored(vault)
    _switch(vault, pid, "menuisierr")
    _label(vault, pid, "apply")
    before = (vault.root / "5-job-postings" / f"{pid}.md").read_text(encoding="utf-8")

    run = _sweep(vault)

    assert run.body["data"]["invalid_profiles"] == {pid: "menuisierr"}
    assert run.body["data"]["labels"]["apply"] == []
    assert (vault.root / "5-job-postings" / f"{pid}.md").read_text(encoding="utf-8") == before
    assert run.body["data"]["applications"]["created"] == []
