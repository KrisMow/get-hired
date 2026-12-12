"""Alert emails become Postings in Triage: the alert fetcher run as a subprocess
against a recorded Gmail inbox."""

from __future__ import annotations

import json

import pytest

FETCH = "jobpipe.tools.fetch_alerts"


def _by_url(postings: dict[str, dict]) -> dict[str, dict]:
    return {posting["url"]: posting for posting in postings.values()}


def test_an_apec_alert_email_becomes_postings_waiting_in_triage(vault):
    run = vault.run(FETCH, env=vault.inbox("apec"))

    assert run.exit_code == 0, run.stdout + run.stderr
    postings = _by_url(vault.postings())
    assert set(postings) == {
        "https://www.apec.fr/candidat/recherche-emploi.html/emploi/detail-offre/178459W",
        "https://www.apec.fr/candidat/recherche-emploi.html/emploi/detail-offre/178502W",
    }
    first = postings[
        "https://www.apec.fr/candidat/recherche-emploi.html/emploi/detail-offre/178459W"
    ]
    assert first["title"] == "Ingénieur automatisation no-code H/F"
    assert first["company_raw"] == "Garonne Logistique"
    assert first["location_raw"] == "Toulouse - 31"
    assert first["contract"] == "cdi"
    assert first["remote"] == "hybrid"
    assert first["language"] == "fr"
    assert first["sources"] == ["apec_alert"]
    assert first["status"] == "to_triage"
    assert first["route"] == "triage"
    second = postings[
        "https://www.apec.fr/candidat/recherche-emploi.html/emploi/detail-offre/178502W"
    ]
    assert second["company_raw"] == "Occitanie Data Services"
    assert second["contract"] == "cdd"
    assert run.body["data"]["sources"]["apec_alert"]["sightings"] == 2


EXPECTED = {
    "indeed": [
        {"source": "indeed_alert", "title": "Automation Engineer (n8n / Zapier)",
         "company_raw": "Pyrène Cloud", "location_raw": "Toulouse (31) · Télétravail hybride",
         "url": "https://fr.indeed.com/viewjob?jk=4b1d9e0f2c3a7788",
         "remote": "hybrid", "language": "en"},
        {"source": "indeed_alert", "title": "Spécialiste intégration",
         "company_raw": "Capitole Robotics", "location_raw": "Colomiers (31)",
         "url": "https://careers.capitole-robotics.example/jobs/integration-specialist",
         "contract": "cdi"},
    ],
    "linkedin": [
        {"source": "linkedin_alert", "title": "No-code Developer", "company_raw": "Atelier Brique",
         "location_raw": "Toulouse, Occitanie, France (Hybride)",
         "url": "https://www.linkedin.com/jobs/view/3987654321", "remote": "hybrid"},
    ],
    "wttj": [
        {"source": "wttj_alert", "title": "Automation Ops Specialist", "company_raw": "Rose Ops",
         "location_raw": "Toulouse",
         "url": "https://www.welcometothejungle.com/fr/companies/rose-ops/jobs/automation-ops-specialist_toulouse",
         "contract": "cdi", "remote": "hybrid"},
    ],
    "hellowork": [
        {"source": "hellowork_alert", "title": "Technicien support applicatif H/F",
         "company_raw": "Midi Santé Numérique", "location_raw": "Toulouse",
         "url": "https://www.hellowork.com/fr-fr/emplois/61234567.html",
         "contract": "cdi", "remote": "hybrid"},
        {"source": "hellowork_alert", "title": "Spécialiste intégration",
         "company_raw": "Capitole Robotics", "location_raw": "Colomiers",
         "url": "https://careers.capitole-robotics.example/jobs/integration-specialist",
         "contract": "cdi"},
    ],
}


@pytest.mark.parametrize("platform", sorted(EXPECTED))
def test_each_platform_layout_parses_into_the_expected_sightings(vault, platform):
    run = vault.run(FETCH, env=vault.inbox(platform))

    assert run.exit_code == 0, run.stdout + run.stderr
    postings = _by_url(vault.postings())
    expected = EXPECTED[platform]
    assert set(postings) == {job["url"] for job in expected}
    for job in expected:
        posting = postings[job["url"]]
        for field, value in job.items():
            if field == "source":
                assert posting["sources"] == [value]
            else:
                assert posting[field] == value, field
    assert run.body["data"]["sources"][expected[0]["source"]]["sightings"] == len(expected)
    assert run.body["data"]["unparsed"] == []


def test_a_known_sender_whose_layout_changed_escalates_e105_and_hands_over_the_email(vault):
    run = vault.run(FETCH, env=vault.inbox("apec-new-layout"))

    assert run.exit_code == 5
    body = run.body
    assert body["code"] == "E105"
    assert body["next_step"] == "escalate"
    assert "apec_alert" in body["detail"]
    [email] = body["data"]["unparsed"]
    assert email["reason"] == "layout_changed"
    assert email["source"] == "apec_alert"
    assert "Consultant automatisation H/F" in email["text"]
    assert vault.postings() == {}
    assert vault.trace_lines()[0]["code"] == "E105"


def test_an_email_no_parser_understands_is_returned_for_the_agent_not_dropped(vault):
    inbox = vault.inbox("unknown", "apec")

    first = vault.run(FETCH, env=inbox)

    assert first.exit_code == 0, first.stdout
    [email] = first.body["data"]["unparsed"]
    assert email["message_id"] == "<news-1@example-newsletter.fr>"
    assert email["reason"] == "no_parser"
    assert email["source"] is None
    assert "Intégrateur Make chez Violette Conseil" in email["text"]
    assert "<https://jobboard-hebdo.example/jobs/9912>" in email["text"]
    # Still pending on the next run, until the agent hands over its Sightings.
    second = vault.run(FETCH, env=inbox)
    assert [e["message_id"] for e in second.body["data"]["unparsed"]] == [email["message_id"]]


def test_a_source_with_no_sightings_when_it_usually_has_some_is_flagged_e104(vault):
    inbox = vault.inbox("apec")
    first = vault.run(FETCH, env=inbox)
    assert first.exit_code == 0, first.stdout
    # A re-run the same morning adds to the same day: nothing suspicious.
    rerun = vault.run(FETCH, env=inbox)
    assert rerun.exit_code == 0, rerun.stdout

    # Next morning the APEC email is already processed and no new one arrived.
    second = vault.run(FETCH, env={**inbox, "JOBPIPE_NOW": "2026-11-30T07:00:00+00:00"})

    assert second.exit_code == 5
    assert second.body["code"] == "E104"
    assert "apec_alert" in second.body["detail"]
    sources = second.body["data"]["sources"]
    assert sources["apec_alert"] == {"sightings": 0, "usual": 2}
    # Sources that never had Sightings are not suspicious.
    assert [p["source"] for p in second.body["data"]["problems"]] == ["apec_alert"]


def test_a_changed_layout_is_reported_once_as_e105_not_also_as_e104(vault):
    vault.run(FETCH, env=vault.inbox("apec"))

    run = vault.run(FETCH, env={**vault.inbox("apec", "apec-new-layout"),
                                "JOBPIPE_NOW": "2026-11-30T07:00:00+00:00"})

    assert run.body["code"] == "E105"
    assert [p["code"] for p in run.body["data"]["problems"]] == ["E105"]


def test_a_parsed_sighting_that_fails_normalisation_gives_e201_and_keeps_the_valid_ones(vault):
    run = vault.run(FETCH, env=vault.inbox("apec-missing-company"))

    assert run.exit_code == 2
    body = run.body
    assert body["code"] == "E201"
    assert "company" in body["detail"]
    assert "Consultant no-code H/F" in body["detail"]
    [email] = body["data"]["unparsed"]
    assert email["reason"] == "invalid_sighting"
    assert [p["title"] for p in vault.postings().values()] == ["Développeur intégration API H/F"]


def test_sightings_with_the_same_normalised_url_become_one_posting_listing_both_sources(vault):
    run = vault.run(FETCH, env=vault.inbox("indeed", "hellowork"))

    assert run.exit_code == 0, run.stdout
    shared = [p for p in vault.postings().values() if p["company_raw"] == "Capitole Robotics"]
    assert len(shared) == 1
    assert shared[0]["sources"] == ["indeed_alert", "hellowork_alert"]
    assert len(vault.postings()) == 3


def test_a_later_run_adds_its_source_to_the_same_note_and_never_duplicates_it(vault):
    vault.run(FETCH, env={**vault.inbox("indeed"), "JOBPIPE_RUN_ID": "run-1"})
    before = vault.postings()
    [(name, posting)] = [
        (name, p) for name, p in before.items() if p["company_raw"] == "Capitole Robotics"
    ]
    assert name == posting["id"]
    # The Candidate triages it in Obsidian before the next run.
    note = vault.root / "5-job-postings" / f"{name}.md"
    note.write_text(
        note.read_text(encoding="utf-8").replace("label: null", "label: maybe"),
        encoding="utf-8",
    )

    run = vault.run(
        FETCH,
        env={**vault.inbox("indeed", "hellowork"), "JOBPIPE_RUN_ID": "run-2",
             "JOBPIPE_NOW": "2026-11-30T07:00:00+00:00"},
    )

    # The Indeed email was already read in run-1, so Indeed is silent: E104.
    assert run.exit_code == 5, run.stdout
    assert [p["source"] for p in run.body["data"]["problems"]] == ["indeed_alert"]
    after = vault.postings()
    assert set(before) <= set(after)
    assert len(after) == len(before) + 1  # only the Hellowork-only job is new
    merged = after[name]
    assert merged["id"] == posting["id"]
    assert merged["sources"] == ["indeed_alert", "hellowork_alert"]
    assert merged["first_seen"] == posting["first_seen"] == "2026-11-29T07:00:00Z"
    assert merged["label"] == "maybe"
    assert run.body["data"]["postings"]["updated"] == [name]


POSTING_FIELDS = {
    "id", "url", "sources", "found_by", "first_seen", "title", "company_raw", "company_siren",
    "naf_code", "company_size", "poster_type", "location_raw", "remote", "contract", "language",
    "salary", "salary_net_min", "salary_net_max", "salary_stated", "salary_basis",
    "text", "text_status", "stack", "gates", "score_answers", "score", "confidence", "priority",
    "route", "status", "profile", "other_profiles", "profiles",
    "archive_reason", "label", "label_source", "label_profile", "events",
}


def test_new_postings_follow_the_schema_in_triage_without_personal_details(vault):
    vault.write_identity()
    inbox = vault.inbox("apec", "indeed", "linkedin", "wttj", "hellowork", "unknown")

    run = vault.run(FETCH, env=inbox)

    assert run.exit_code == 0, run.stdout
    postings = vault.postings()
    assert len(postings) == 7
    for name, posting in postings.items():
        assert set(posting) == POSTING_FIELDS
        assert name == posting["id"]
        assert posting["status"] == "to_triage"
        assert posting["route"] == "triage"
        assert posting["label"] is None
        assert posting["poster_type"] == "unknown"
        assert posting["text_status"] == "summary"  # full text comes from fetch_full_text
        # An alert inbox has no per-Profile query: every enabled Profile judges its jobs.
        assert posting["found_by"] == ["hybrid", "menuisier"]
    # The emails greet the Candidate and carry the alias address; none of it may
    # reach a note, the raw inputs, or what the agent reads.
    written = [p.read_text(encoding="utf-8") for p in (vault.root / "5-job-postings").glob("*.md")]
    written += [p.read_text(encoding="utf-8") for p in (vault.root / "9-system/data" / "raw").rglob("*.json")]
    for text in [*written, run.stdout]:
        for value in ("Camille", "Durand", "camille.durand"):
            assert value.casefold() not in text.casefold()


def test_raw_inputs_are_saved_under_the_run_date(vault):
    vault.run(FETCH, env={**vault.inbox("apec", "unknown"),
                          "JOBPIPE_NOW": "2026-12-01T07:00:00+00:00"})

    saved = sorted((vault.root / "9-system/data" / "raw" / "2026-12-01" / "gmail").glob("*.json"))
    assert len(saved) == 2
    subjects = {json.loads(p.read_text(encoding="utf-8"))["subject"] for p in saved}
    assert "Les jobs tech de la semaine à Toulouse" in subjects


def test_a_source_switched_off_in_the_sources_note_is_not_fetched(vault):
    vault.set_frontmatter("3-settings/sources.md", {"sources": {"apec_alert": {"enabled": False}}})

    run = vault.run(FETCH, env=vault.inbox("apec", "indeed"))

    assert run.exit_code == 0, run.stdout
    assert {p["sources"][0] for p in vault.postings().values()} == {"indeed_alert"}
    data = run.body["data"]
    assert "apec_alert" not in data["sources"]
    assert data["unparsed"] == []
    assert data["emails"]["source_disabled"] == 1


def test_with_every_alert_source_off_the_inbox_is_not_read(vault):
    vault.set_frontmatter("3-settings/sources.md", {"sources": {
        name: {"enabled": False}
        for name in ("apec_alert", "indeed_alert", "linkedin_alert", "wttj_alert", "hellowork_alert")
    }})

    # No recorded inbox exists: reading it would crash the tool.
    run = vault.run(FETCH, env={"JOBPIPE_RECORDINGS_DIR": str(vault.scratch)})

    assert run.exit_code == 0, run.stdout
    assert run.body["data"]["emails"]["read"] == 0


def test_the_search_settings_of_every_enabled_profile_are_reported(vault):
    vault.set_frontmatter("2-profiles/menuisier/search.md", {"location": "Bordeaux", "radius_km": 20})

    run = vault.run(FETCH, env=vault.inbox())

    searches = run.body["data"]["search"]
    assert set(searches) == {"hybrid", "menuisier"}  # creative is paused
    assert (searches["menuisier"]["location"], searches["menuisier"]["radius_km"]) == (
        "Bordeaux", 20)


def test_a_missing_settings_note_escalates_e003(vault):
    (vault.root / "3-settings" / "sources.md").unlink()

    run = vault.run(FETCH, env=vault.inbox("apec"))

    assert run.exit_code == 5
    assert run.body["code"] == "E003"
    assert run.body["param"] == "3-settings/sources.md"


def test_a_refused_gmail_login_gives_up_with_e102(vault):
    run = vault.run(FETCH, env=vault.inbox(status=401))

    assert run.exit_code == 4
    assert run.body["code"] == "E102"


def test_a_label_missing_in_gmail_escalates_e003_instead_of_waiting(vault):
    run = vault.run(FETCH, env=vault.inbox(status=404))

    assert run.exit_code == 5
    assert run.body["code"] == "E003"
    assert run.body["next_step"] == "escalate"
    assert run.body["param"] == "alerts.inbox_label"
    assert "jobs-alerts" in run.body["detail"]


def test_the_gmail_adapter_answers_404_for_a_missing_label_and_503_when_down(monkeypatch):
    import imaplib
    from datetime import date

    from jobpipe.adapters import gmail

    class FakeImap:
        def __init__(self, host):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def login(self, user, password):
            pass

        def select(self, mailbox, readonly):
            return "NO", [b"[NONEXISTENT] Unknown Mailbox"]

    monkeypatch.setattr(imaplib, "IMAP4_SSL", FakeImap)
    missing = gmail.Gmail("a@example.com", "pw").live("inbox", label="jobs-alerts",
                                                       since=date(2026, 11, 1))
    assert missing.status == 404
    assert "jobs-alerts" in missing.body["error"]

    def down(host):
        raise OSError("network is unreachable")

    monkeypatch.setattr(imaplib, "IMAP4_SSL", down)
    unreachable = gmail.Gmail("a@example.com", "pw").live("inbox", label="jobs-alerts",
                                                           since=date(2026, 11, 1))
    assert unreachable.status == 503
