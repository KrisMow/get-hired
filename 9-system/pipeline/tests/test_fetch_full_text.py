"""Postings with only a summary get their full text: the full-text fetcher run
as a subprocess against recorded Posting pages."""

from __future__ import annotations

import json

import pytest

from conftest import PAGES_DIR

FETCH_ALERTS = "jobpipe.tools.fetch_alerts"
FETCH_TEXT = "jobpipe.tools.fetch_full_text"

APEC_FIRST = "https://www.apec.fr/candidat/recherche-emploi.html/emploi/detail-offre/178459W"
APEC_SECOND = "https://www.apec.fr/candidat/recherche-emploi.html/emploi/detail-offre/178502W"


def _by_url(postings: dict[str, dict]) -> dict[str, dict]:
    return {posting["url"]: posting for posting in postings.values()}


def _alerts(vault, *emails: str) -> None:
    run = vault.run(FETCH_ALERTS, env=vault.inbox(*emails))
    assert run.exit_code == 0, run.stdout + run.stderr


def test_a_page_with_json_ld_fills_the_posting_text_from_it(vault):
    _alerts(vault, "apec")

    run = vault.run(FETCH_TEXT, env=vault.web({
        APEC_FIRST: "apec-jsonld", APEC_SECOND: "apec-readable",
    }))

    assert run.exit_code == 0, run.stdout + run.stderr
    posting = _by_url(vault.postings())[APEC_FIRST]
    text = posting["text"]
    assert text.startswith("Garonne Logistique, acteur régional de la logistique")
    assert "Concevoir et maintenir les workflows n8n et Make" in text
    assert "Deux jours de télétravail par semaine." in text
    assert "<p>" not in text and "&lt;" not in text
    assert "version courte" not in text  # the page's visible stub is not used
    assert posting["text_status"] == "full"
    assert posting["events"][-1]["type"] == "text_fetched"
    assert posting["events"][-1]["detail"] == "json_ld"


def test_pay_stated_in_the_full_text_fills_the_postings_salary(vault):
    _alerts(vault, "apec")
    assert _by_url(vault.postings())[APEC_FIRST]["salary"] is None

    run = vault.run(FETCH_TEXT, env=vault.web({
        APEC_FIRST: "apec-jsonld", APEC_SECOND: "apec-readable",
    }))

    assert run.exit_code == 0, run.stdout + run.stderr
    posting = _by_url(vault.postings())[APEC_FIRST]
    assert (posting["salary_net_min"], posting["salary_net_max"]) == (2620, 3000)
    assert "− 25 % cotisations (cadre)" in posting["salary_basis"]


def test_a_page_without_json_ld_fills_the_text_from_its_readable_content(vault):
    _alerts(vault, "apec")

    run = vault.run(FETCH_TEXT, env=vault.web({
        APEC_FIRST: "apec-jsonld", APEC_SECOND: "apec-readable",
    }))

    assert run.exit_code == 0, run.stdout + run.stderr
    posting = _by_url(vault.postings())[APEC_SECOND]
    text = posting["text"]
    assert "Chargé de données CDD H/F" in text
    assert "Fiabiliser les flux d'import depuis les logiciels métiers" in text
    assert "télétravail partiel possible" in text
    for junk in ("Accepter les cookies", "Offres similaires", "Mentions légales",
                 "Mon espace", "dataLayer", "font-family"):
        assert junk not in text
    assert posting["text_status"] == "full"
    assert posting["events"][-1]["detail"] == "readable"
    note = (vault.root / "5-job-postings" / f"{posting['id']}.md").read_text(encoding="utf-8")
    assert "## Full text" in note and "## Summary" in note


def test_the_postings_application_section_survives_the_fetch(vault):
    _alerts(vault, "apec")
    env = vault.web({APEC_FIRST: "apec-jsonld", APEC_SECOND: "apec-readable"})

    vault.run(FETCH_TEXT, env=env)
    pid = _by_url(vault.postings())[APEC_FIRST]["id"]
    note = vault.root / "5-job-postings" / f"{pid}.md"
    # A later fetch (here forced by resetting the status) replaces the full text, once.
    text = note.read_text(encoding="utf-8").replace("text_status: full", "text_status: summary")
    note.write_text(text, encoding="utf-8")
    vault.run(FETCH_TEXT, env=env)

    body = note.read_text(encoding="utf-8").split("\n---\n", 1)[1]
    headings = [line for line in body.splitlines() if line.startswith("## ")]
    assert headings == ["## Summary", "## Full text", "## Application"]
    assert body.rstrip().endswith("## Application\n\n![[1-bases/job-applications.base#Posting]]")
    assert body.count("Concevoir et maintenir les workflows") == 1


INDEED = "https://fr.indeed.com/viewjob?jk=4b1d9e0f2c3a7788"
CAPITOLE = "https://careers.capitole-robotics.example/jobs/integration-specialist"


def test_text_under_300_characters_gives_e403_and_holds_the_posting_back(vault):
    _alerts(vault, "indeed")
    summary = _by_url(vault.postings())[CAPITOLE]["text"]

    run = vault.run(FETCH_TEXT, env=vault.web({INDEED: "apec-jsonld", CAPITOLE: "short"}))

    assert run.exit_code == 2, run.stdout + run.stderr
    body = run.body
    assert body["code"] == "E403"
    assert body["next_step"] == "fix_request"
    assert "held back" in body["hint"]
    postings = _by_url(vault.postings())
    held = postings[CAPITOLE]
    assert held["text_status"] == "held_back"
    assert held["text"] == summary  # the fragment never replaces what was known
    assert held["status"] == "to_triage"
    assert held["events"][-1]["type"] == "held_back"
    assert body["data"]["postings"]["held_back"] == [held["id"]]
    # The other Posting was still filled before the error was reported.
    assert postings[INDEED]["text_status"] == "full"
    assert body["data"]["postings"]["filled"] == [postings[INDEED]["id"]]


def test_a_held_back_posting_is_fetched_again_on_the_next_run(vault):
    _alerts(vault, "indeed")
    vault.run(FETCH_TEXT, env=vault.web({INDEED: "apec-jsonld", CAPITOLE: "short"}))

    run = vault.run(FETCH_TEXT, env=vault.web({CAPITOLE: "apec-readable"}))

    assert run.exit_code == 0, run.stdout + run.stderr
    assert _by_url(vault.postings())[CAPITOLE]["text_status"] == "full"


@pytest.mark.parametrize("status, page, code, exit_code, next_step", [
    (429, "rate-limited", "E103", 3, "wait"),
    (403, "forbidden", "E102", 4, "give_up"),
])
def test_a_429_or_403_stops_further_requests_to_that_host(
    vault, status, page, code, exit_code, next_step,
):
    _alerts(vault, "apec", "indeed")

    run = vault.run(FETCH_TEXT, env=vault.web({
        APEC_FIRST: (page, status), APEC_SECOND: (page, status),
        INDEED: "apec-jsonld", CAPITOLE: "apec-readable",
    }))

    assert run.exit_code == exit_code, run.stdout + run.stderr
    body = run.body
    assert body["code"] == code
    assert body["next_step"] == next_step
    assert f"HTTP {status}" in body["detail"]
    hosts = body["data"]["hosts"]
    assert hosts["www.apec.fr"] == {"requests": 1, "blocked_by": status}
    assert len(list(_raw_pages(vault))) == 3  # the second APEC page was never asked for
    postings = _by_url(vault.postings())
    apec_ids = sorted(postings[url]["id"] for url in (APEC_FIRST, APEC_SECOND))
    for url in (APEC_FIRST, APEC_SECOND):
        assert postings[url]["text_status"] == "summary"  # keeps its summary
    # Both APEC Postings are problems, the one never asked for included.
    problems = body["data"]["problems"]
    assert sorted(problem["posting_id"] for problem in problems) == apec_ids
    assert {problem["code"] for problem in problems} == {code}
    # Other hosts are still fetched.
    assert postings[INDEED]["text_status"] == "full"
    assert postings[CAPITOLE]["text_status"] == "full"


def test_a_429_is_a_wait_for_a_later_run(vault):
    _alerts(vault, "apec")

    run = vault.run(FETCH_TEXT, env=vault.web({APEC_FIRST: ("rate-limited", 429), APEC_SECOND: ("rate-limited", 429)}))

    assert run.body["code"] == "E103"
    assert run.body["retry_after"] >= 60
    assert len(run.body["data"]["postings"]["waiting"]) == 2


def test_a_403_is_given_up_and_never_waited_for(vault):
    _alerts(vault, "apec")

    run = vault.run(FETCH_TEXT, env=vault.web({APEC_FIRST: ("forbidden", 403), APEC_SECOND: ("forbidden", 403)}))

    assert run.body["code"] == "E102"
    assert run.body["retry_after"] is None
    assert run.body["data"]["postings"]["waiting"] == []
    assert len(run.body["data"]["postings"]["refused"]) == 2


def test_a_page_that_cannot_be_fetched_is_a_wait(vault):
    _alerts(vault, "indeed")

    run = vault.run(FETCH_TEXT, env=vault.web({
        INDEED: ("forbidden", 500), CAPITOLE: "apec-readable",
    }))

    assert run.exit_code == 3, run.stdout + run.stderr
    assert run.body["code"] == "E202"
    assert run.body["next_step"] == "wait"
    assert run.body["retry_after"] > 0
    assert _by_url(vault.postings())[INDEED]["text_status"] == "summary"


def test_different_problems_in_one_batch_are_a_partial_result_listing_each(vault):
    _alerts(vault, "apec", "indeed")

    run = vault.run(FETCH_TEXT, env=vault.web({
        APEC_FIRST: ("rate-limited", 429), APEC_SECOND: ("rate-limited", 429),
        INDEED: ("forbidden", 500), CAPITOLE: "short",
    }))

    assert run.exit_code == 6, run.stdout + run.stderr
    body = run.body
    assert body["next_step"] == "continue"
    postings = _by_url(vault.postings())
    problems = {problem["posting_id"]: problem for problem in body["data"]["problems"]}
    expected = {
        postings[APEC_FIRST]["id"]: ("E103", "wait"),
        postings[APEC_SECOND]["id"]: ("E103", "wait"),
        postings[INDEED]["id"]: ("E202", "wait"),
        postings[CAPITOLE]["id"]: ("E403", "fix_request"),
    }
    assert {pid: (p["code"], p["next_step"]) for pid, p in problems.items()} == expected
    for code in ("E103", "E202", "E403"):
        assert code in body["detail"]
    assert postings[CAPITOLE]["text_status"] == "held_back"


def test_a_batch_whose_only_problems_are_short_texts_gives_e403(vault):
    _alerts(vault, "apec")

    run = vault.run(FETCH_TEXT, env=vault.web({APEC_FIRST: "short", APEC_SECOND: "short"}))

    assert run.exit_code == 2, run.stdout + run.stderr
    assert run.body["code"] == "E403"
    assert len(run.body["data"]["problems"]) == 2
    assert {p["code"] for p in run.body["data"]["problems"]} == {"E403"}


def test_the_raw_fetched_pages_are_saved_with_the_runs_raw_inputs(vault):
    _alerts(vault, "apec")

    vault.run(FETCH_TEXT, env=vault.web({
        APEC_FIRST: "apec-jsonld", APEC_SECOND: "apec-readable",
    }))

    saved = {page["url"]: page for page in _raw_pages(vault)}
    assert set(saved) == {APEC_FIRST, APEC_SECOND}
    expected = (PAGES_DIR / "apec-jsonld.html").read_text(encoding="utf-8")
    assert saved[APEC_FIRST]["html"] == expected
    assert saved[APEC_FIRST]["status"] == 200
    # Saved next to the day's alert emails, under 9-system/data/raw/<day>/.
    day = vault.root / "9-system/data" / "raw" / "2026-11-29"
    assert (day / "gmail").is_dir() and (day / "pages").is_dir()


def _raw_pages(vault):
    for path in sorted((vault.root / "9-system/data" / "raw").glob("*/pages/*.json")):
        yield json.loads(path.read_text(encoding="utf-8"))
