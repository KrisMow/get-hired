"""The Candidate sets one Label per Posting in the Postings Base; the Triage sweep acts on it."""

from __future__ import annotations

import json

ADD = "jobpipe.tools.add_sightings"
SWEEP = "jobpipe.tools.triage_sweep"

SIGHTING = {
    "title": "Intégrateur Make", "company": "Violette Conseil", "location": "Toulouse",
    "url": "https://jobboard-hebdo.example/jobs/9912", "source": "jobboard_hebdo_alert",
    "text": "Automatiser les flux entre CRM et facturation.",
}


def _posting(vault, **overrides: str) -> str:
    """A Posting waiting in Triage, created the way the alert fetcher creates it."""
    path = vault.scratch / f"sightings-{len(list(vault.scratch.iterdir()))}.json"
    payload = {"message_id": None, "sightings": [{**SIGHTING, **overrides}]}
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    run = vault.run(ADD, "--input", str(path))
    assert run.exit_code == 0, run.stdout
    [pid] = run.body["data"]["postings"]["created"]
    return pid


def _label(vault, pid: str, label: str, profile: str | None = None) -> None:
    """Set the Label, and the Profile it is given under when `profile` is passed (an
    unscored Posting found by several Profiles needs one for `apply`)."""
    vault.set_frontmatter(f"5-job-postings/{pid}.md",
                          {"label": label, **({"profile": profile} if profile else {})})


def _sweep(vault, at: str | None = None):
    run = vault.run(SWEEP, env={"JOBPIPE_NOW": at} if at else None)
    assert run.exit_code == 0, run.stdout + run.stderr
    return run


def _applications(vault) -> dict[str, dict]:
    folder = vault.root / "6-job-applications"
    return {path.stem: vault.note(path) for path in sorted(folder.glob("*.md"))}


def test_apply_shortlists_the_posting_and_creates_one_application_in_drafting(vault):
    pid = _posting(vault)
    _label(vault, pid, "apply", "menuisier")

    run = _sweep(vault)

    posting = vault.postings()[pid]
    assert posting["status"] == "shortlisted"
    assert posting["label"] == "apply"
    assert posting["label_source"] == "triage"
    assert list(_applications(vault)) == [pid]
    assert _applications(vault)[pid]["status"] == "drafting"
    assert run.body["data"]["applications"]["created"] == [pid]


def test_running_the_sweep_twice_never_creates_a_second_application(vault):
    pid = _posting(vault)
    _label(vault, pid, "apply", "menuisier")
    _sweep(vault)
    first = (vault.root / "6-job-applications" / f"{pid}.md").read_text(encoding="utf-8")

    again = _sweep(vault, at="2026-11-30T07:00:00+00:00")

    assert list(_applications(vault)) == [pid]
    assert (vault.root / "6-job-applications" / f"{pid}.md").read_text(encoding="utf-8") == first
    assert again.body["data"]["applications"]["created"] == []


def test_a_deleted_application_is_not_created_again(vault):
    pid = _posting(vault)
    _label(vault, pid, "apply", "menuisier")
    _sweep(vault)
    (vault.root / "6-job-applications" / f"{pid}.md").unlink()

    _sweep(vault)

    assert _applications(vault) == {}


def test_the_application_links_back_and_the_posting_does_not_list_it(vault):
    pid = _posting(vault)
    _label(vault, pid, "apply", "menuisier")

    _sweep(vault)

    application_path = vault.root / "6-job-applications" / f"{pid}.md"
    application = vault.note(application_path)
    assert application["posting"] == f"[[5-job-postings/{pid}]]"
    assert application["posting_id"] == pid
    posting_text = (vault.root / "5-job-postings" / f"{pid}.md").read_text(encoding="utf-8")
    posting_front = posting_text.split("---", 2)[1]
    assert "6-job-applications/" not in posting_front
    assert not any("application" in key for key in vault.postings()[pid])


def test_no_archives_the_posting_as_bad_fit(vault):
    pid = _posting(vault)
    _label(vault, pid, "no")

    run = _sweep(vault)

    posting = vault.postings()[pid]
    assert posting["status"] == "archived"
    assert posting["archive_reason"] == "bad_fit"
    assert posting["label"] == "no"
    assert posting["label_source"] == "triage"
    assert _applications(vault) == {}
    assert run.body["data"]["archived"]["bad_fit"] == [pid]


def test_maybe_stays_in_triage_until_seven_days_pass_then_goes_stale(vault):
    pid = _posting(vault)
    _label(vault, pid, "maybe")

    _sweep(vault)  # 2026-11-29 07:00: the sweep first sees the Label
    assert vault.postings()[pid]["status"] == "to_triage"
    assert vault.postings()[pid]["label_source"] == "triage"

    _sweep(vault, at="2026-12-06T06:59:00+00:00")  # not quite 7 days
    assert vault.postings()[pid]["status"] == "to_triage"

    run = _sweep(vault, at="2026-12-06T07:00:00+00:00")
    posting = vault.postings()[pid]
    assert posting["status"] == "archived"
    assert posting["archive_reason"] == "stale"
    assert posting["label"] == "maybe"
    assert run.body["data"]["archived"]["stale"] == [pid]


def test_maybe_changed_to_apply_within_the_week_is_shortlisted(vault):
    pid = _posting(vault)
    _label(vault, pid, "maybe")
    _sweep(vault)
    _label(vault, pid, "apply", "menuisier")

    _sweep(vault, at="2026-12-02T07:00:00+00:00")

    assert vault.postings()[pid]["status"] == "shortlisted"
    assert list(_applications(vault)) == [pid]


def test_every_applied_label_records_label_source_triage(vault):
    pids = {
        label: _posting(vault, url=f"https://jobboard-hebdo.example/jobs/{label}")
        for label in ("apply", "maybe", "no")
    }
    for label, pid in pids.items():
        _label(vault, pid, label, "menuisier")

    run = _sweep(vault)

    postings = vault.postings()
    assert {postings[pid]["label_source"] for pid in pids.values()} == {"triage"}
    for label, pid in pids.items():
        [event] = [e for e in postings[pid]["events"] if e["type"] == "labelled"]
        assert event["detail"] == label
        assert run.body["data"]["labels"][label] == [pid]


def test_postings_without_a_label_are_left_alone(vault):
    waiting = _posting(vault)
    before = (vault.root / "5-job-postings" / f"{waiting}.md").read_text(encoding="utf-8")

    run = _sweep(vault)

    assert (vault.root / "5-job-postings" / f"{waiting}.md").read_text(encoding="utf-8") == before
    assert run.body["data"]["labels"] == {"apply": [], "maybe": [], "no": []}


def test_an_unknown_label_is_reported_and_left_for_the_candidate(vault):
    pid = _posting(vault)
    _label(vault, pid, "yes")

    run = _sweep(vault)

    assert vault.postings()[pid]["status"] == "to_triage"
    assert vault.postings()[pid]["label_source"] is None
    assert run.body["data"]["invalid_labels"] == {pid: "yes"}


def test_the_sweep_ends_with_one_trace_line(vault):
    pid = _posting(vault)
    _label(vault, pid, "apply", "menuisier")

    _sweep(vault)

    [line] = [line for line in vault.trace_lines() if line["tool"] == "triage_sweep"]
    assert line["exit"] == 0


def test_a_posting_shortlisted_by_its_score_gets_its_application_too(vault):
    pid = _posting(vault)
    vault.set_frontmatter(f"5-job-postings/{pid}.md",
                          {"status": "shortlisted", "profile": "menuisier"})

    _sweep(vault)

    [created] = _applications(vault)[pid]["events"]
    assert created["type"] == "created"
    assert created["detail"] == "score"
