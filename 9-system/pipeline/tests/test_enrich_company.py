"""Each Posting's Poster is looked up in the company register (recorded responses)
and its Poster type set by the NAF rule where one applies."""

from __future__ import annotations

import json

import pytest

ADD = "jobpipe.tools.add_sightings"
ENRICH = "jobpipe.tools.enrich_company"


def _posting(vault, company: str) -> str:
    """Create one Posting in Triage for a Poster, through the agent's Sighting tool."""
    slug = company.lower().replace(" ", "-")
    sighting = {
        "title": "Intégrateur Make", "company": company, "location": "Toulouse",
        "url": f"https://jobs.example/{slug}", "source": "jobboard_alert",
    }
    path = vault.scratch / f"sighting-{slug}.json"
    path.write_text(json.dumps({"sightings": [sighting]}, ensure_ascii=False), encoding="utf-8")
    run = vault.run(ADD, "--input", str(path))
    assert run.exit_code == 0, run.stdout
    [pid] = run.body["data"]["postings"]["created"]
    return pid


def test_a_recorded_register_response_fills_the_company_fields(vault):
    pid = _posting(vault, "Garonne Logistique")

    run = vault.run(ENRICH, "--posting-id", pid)

    assert run.exit_code == 0, run.stdout + run.stderr
    posting = vault.postings()[pid]
    assert posting["company_siren"] == "812345678"
    assert posting["naf_code"] == "52.29A"
    assert posting["company_size"] == "20-49"
    assert posting["poster_type"] == "unknown"
    assert run.body["data"]["company_siren"] == "812345678"


def _register(vault, company: str, results: list[dict], status: int = 200) -> dict[str, str]:
    """Record the register's answer to a search for `company`; returns the env to use it."""
    recordings = vault.scratch / f"recordings-{len(list(vault.scratch.iterdir()))}"
    slug = company.lower().replace(" ", "-")
    (recordings / "register").mkdir(parents=True)
    body = {"results": results, "total_results": len(results), "page": 1, "per_page": 10}
    (recordings / "register" / f"search-{slug}.json").write_text(
        json.dumps({"status": status, "body": body}), encoding="utf-8"
    )
    return {"JOBPIPE_RECORDINGS_DIR": str(recordings)}


def _company(name: str, siren: str, naf: str | None, band: str | None = "11") -> dict:
    return {
        "siren": siren, "nom_complet": name.upper(), "nom_raison_sociale": name.upper(),
        "sigle": None, "activite_principale": naf, "tranche_effectif_salarie": band,
        "etat_administratif": "A", "siege": {"libelle_commune": "TOULOUSE"},
    }


@pytest.mark.parametrize(("naf", "poster_type"), [
    ("78.10Z", "cabinet"),
    ("78.20Z", "interim"),
    ("62.02A", "esn"),
])
def test_the_naf_rules_set_the_poster_type(vault, naf, poster_type):
    pid = _posting(vault, "Talents Occitanie")
    env = _register(vault, "Talents Occitanie", [_company("Talents Occitanie", "401234567", naf)])

    run = vault.run(ENRICH, "--posting-id", pid, env=env)

    assert run.exit_code == 0, run.stdout + run.stderr
    assert vault.postings()[pid]["poster_type"] == poster_type
    assert vault.postings()[pid]["naf_code"] == naf
    assert run.body["data"]["poster_type_by"] == "naf_rule"


@pytest.mark.parametrize("naf", [None, "", "70.22Z", "62.02B", "not a code"])
def test_a_missing_or_ambiguous_code_leaves_the_poster_type_to_jev(vault, naf):
    pid = _posting(vault, "Talents Occitanie")
    env = _register(vault, "Talents Occitanie", [_company("Talents Occitanie", "401234567", naf)])

    run = vault.run(ENRICH, "--posting-id", pid, env=env)

    assert run.exit_code == 0, run.stdout + run.stderr
    posting = vault.postings()[pid]
    assert posting["poster_type"] == "unknown"
    assert posting["company_siren"] == "401234567"
    assert run.body["data"]["poster_type_by"] == "jev"


def test_several_matching_companies_give_e302_and_leave_the_company_fields_empty(vault):
    pid = _posting(vault, "Atelier Brique")
    env = _register(vault, "Atelier Brique", [
        _company("Atelier Brique", "501234567", "78.10Z"),
        _company("Atelier Brique SAS", "601234567", "62.02A"),
    ])

    run = vault.run(ENRICH, "--posting-id", pid, env=env)

    assert run.exit_code == 5, run.stdout + run.stderr
    body = run.body
    assert body["code"] == "E302"
    assert body["next_step"] == "escalate"
    assert body["stage"] == "enrich"
    assert body["posting_id"] == pid
    assert {c["siren"] for c in body["data"]["candidates"]} == {"501234567", "601234567"}
    posting = vault.postings()[pid]
    assert posting["company_siren"] is None
    assert posting["naf_code"] is None
    assert posting["company_size"] is None
    assert posting["poster_type"] == "unknown"


def test_only_near_names_in_the_register_give_e301_and_never_a_guess(vault):
    pid = _posting(vault, "Rose Ops")
    env = _register(vault, "Rose Ops", [_company("Rose Ops Consulting", "701234567", "62.02A")])

    run = vault.run(ENRICH, "--posting-id", pid, env=env)

    assert run.exit_code == 6, run.stdout + run.stderr
    assert run.body["code"] == "E301"
    assert run.body["data"]["candidates"][0]["siren"] == "701234567"
    assert vault.postings()[pid]["company_siren"] is None


def test_a_ceased_company_never_matches(vault):
    pid = _posting(vault, "Rose Ops")
    ceased = {**_company("Rose Ops", "701234567", "62.02A"), "etat_administratif": "C"}
    env = _register(vault, "Rose Ops", [ceased, _company("Rose Ops", "801234567", "58.29C")])

    run = vault.run(ENRICH, "--posting-id", pid, env=env)

    assert run.exit_code == 0, run.stdout + run.stderr
    assert vault.postings()[pid]["company_siren"] == "801234567"


def test_a_register_outage_is_a_wait(vault):
    pid = _posting(vault, "Rose Ops")
    env = _register(vault, "Rose Ops", [], status=503)

    run = vault.run(ENRICH, "--posting-id", pid, env=env)

    assert run.exit_code == 3
    assert run.body["code"] == "E101"
    assert run.body["retry_after"]
    assert vault.postings()[pid]["company_siren"] is None


def test_a_rate_limited_register_is_a_wait(vault):
    pid = _posting(vault, "Rose Ops")
    env = _register(vault, "Rose Ops", [], status=429)

    run = vault.run(ENRICH, "--posting-id", pid, env=env)

    assert run.exit_code == 3
    assert run.body["code"] == "E103"
    assert run.body["next_step"] == "wait"
    assert run.body["retry_after"] > 0
    assert vault.postings()[pid]["company_siren"] is None


def test_the_register_response_is_saved_with_the_runs_raw_inputs(vault):
    pid = _posting(vault, "Talents Occitanie")
    company = _company("Talents Occitanie", "401234567", "78.10Z")
    env = _register(vault, "Talents Occitanie", [company])

    vault.run(ENRICH, "--posting-id", pid, env=env)

    [saved] = (vault.root / "9-system/data" / "raw" / "2026-11-29" / "register").glob("*.json")
    raw = json.loads(saved.read_text(encoding="utf-8"))
    assert raw["query"] == "Talents Occitanie"
    assert raw["status"] == 200
    assert raw["body"]["results"] == [company]


def test_an_unknown_posting_is_a_fix_request(vault):
    run = vault.run(ENRICH, "--posting-id", "../2-profiles/identity")

    assert run.exit_code == 2
    assert run.body["code"] == "E002"
    assert run.body["param"] == "posting_id"
