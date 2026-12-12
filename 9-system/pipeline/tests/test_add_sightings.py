"""The agent hands over the Sightings it read from an email no parser understood."""

from __future__ import annotations

import json

FETCH = "jobpipe.tools.fetch_alerts"
ADD = "jobpipe.tools.add_sightings"

NEWSLETTER = "<news-1@example-newsletter.fr>"
VIOLETTE = {
    "title": "Intégrateur Make", "company": "Violette Conseil", "location": "Toulouse",
    "contract": "cdi", "url": "https://jobboard-hebdo.example/jobs/9912?utm_source=mail",
    "source": "jobboard_hebdo_alert",
}


def _add(vault, payload: dict, **env: str):
    path = vault.scratch / f"sightings-{len(list(vault.scratch.iterdir()))}.json"
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return vault.run(ADD, "--input", str(path), env=env)


def test_sightings_the_agent_extracted_become_postings_and_the_email_stops_pending(vault):
    inbox = vault.inbox("unknown")
    assert vault.run(FETCH, env=inbox).body["data"]["unparsed"]

    run = _add(vault, {"message_id": NEWSLETTER, "sightings": [VIOLETTE]})

    assert run.exit_code == 0, run.stdout
    [posting] = vault.postings().values()
    assert posting["url"] == "https://jobboard-hebdo.example/jobs/9912"
    assert posting["sources"] == ["jobboard_hebdo_alert"]
    assert posting["status"] == "to_triage"
    assert run.body["data"]["postings"]["created"] == [posting["id"]]
    assert vault.run(FETCH, env=inbox).body["data"]["unparsed"] == []


def test_an_email_with_no_jobs_is_dismissed_with_an_empty_list(vault):
    inbox = vault.inbox("unknown")
    vault.run(FETCH, env=inbox)

    run = _add(vault, {"message_id": NEWSLETTER, "sightings": []})

    assert run.exit_code == 0, run.stdout
    assert vault.postings() == {}
    assert vault.run(FETCH, env=inbox).body["data"]["unparsed"] == []


def test_a_sighting_that_fails_normalisation_gives_e201_and_writes_nothing(vault):
    broken = {**VIOLETTE, "url": "", "remote": "sometimes"}

    run = _add(vault, {"message_id": NEWSLETTER, "sightings": [VIOLETTE, broken]})

    assert run.exit_code == 2
    body = run.body
    assert body["code"] == "E201"
    assert body["next_step"] == "fix_request"
    assert body["param"] == "sightings[1].url"
    assert "sightings[1].remote" in body["detail"]
    assert body["hint"]
    assert vault.postings() == {}


def test_the_agents_input_is_saved_raw_and_scrubbed_of_personal_details(vault):
    vault.write_identity()
    leaky = {**VIOLETTE, "text": "Bonjour Camille, ce poste est pour vous."}

    run = _add(vault, {"message_id": NEWSLETTER, "sightings": [leaky]})

    assert run.exit_code == 0, run.stdout
    [posting] = vault.postings().values()
    assert "Camille" not in posting["text"]
    [saved] = (vault.root / "9-system/data" / "raw" / "2026-11-29" / "agent").glob("*.json")
    assert "Violette Conseil" in saved.read_text(encoding="utf-8")
    assert "Camille" not in saved.read_text(encoding="utf-8")


def test_input_that_is_not_json_is_a_fix_request(vault):
    path = vault.scratch / "bad.json"
    path.write_text("not json", encoding="utf-8")

    run = vault.run(ADD, "--input", str(path))

    assert run.exit_code == 2
    assert run.body["code"] == "E002"


def test_the_pay_the_agent_read_becomes_the_postings_salary(vault):
    run = _add(vault, {"sightings": [{**VIOLETTE, "salary": "35-40 k€ brut annuel"}]})

    assert run.exit_code == 0, run.stdout
    [posting] = vault.postings().values()
    assert posting["salary_stated"] == "35-40 k€ brut annuel"
    assert (posting["salary_net_min"], posting["salary_net_max"]) == (2280, 2600)


def test_an_interim_mission_is_an_interim_contract(vault):
    mission = {key: value for key, value in VIOLETTE.items() if key != "contract"}

    run = _add(vault, {"sightings": [{**mission, "text": "Mission d'intérim de 3 mois."}]})

    assert run.exit_code == 0, run.stdout
    [posting] = vault.postings().values()
    assert posting["contract"] == "interim"


def test_a_posting_written_before_salaries_gains_them_from_a_later_sighting(vault):
    _add(vault, {"sightings": [VIOLETTE]})
    [posting] = vault.postings().values()
    note = vault.root / "5-job-postings" / f"{posting['id']}.md"
    lines = note.read_text(encoding="utf-8").splitlines(keepends=True)
    note.write_text("".join(line for line in lines if not line.startswith("salary")),
                    encoding="utf-8")

    run = _add(vault, {"sightings": [{**VIOLETTE, "source": "other_alert",
                                      "salary": "Mensuel de 2500.0 Euros"}]})

    assert run.exit_code == 0, run.stdout
    [posting] = vault.postings().values()
    assert posting["sources"] == ["jobboard_hebdo_alert", "other_alert"]
    assert posting["salary_net_min"] == 1950


def test_sightings_the_agent_hands_over_are_found_by_every_enabled_profile(vault):
    # An alert inbox has no per-Profile query, so every enabled Profile judges its jobs;
    # creative is paused.
    run = _add(vault, {"message_id": None, "sightings": [VIOLETTE]})

    assert run.exit_code == 0, run.stdout
    [posting] = vault.postings().values()
    assert posting["found_by"] == ["hybrid", "menuisier"]
