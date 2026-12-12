"""Reposts of one job by different Posters become one Posting: text similarity finds
them, clear matches merge, and Jev (recorded answers) decides the grey zone."""

from __future__ import annotations

import json

import pytest

import jev_bodies as jev

ADD = "jobpipe.tools.add_sightings"
SWEEP = "jobpipe.tools.triage_sweep"
MERGE = "jobpipe.tools.merge_duplicates"
JEV_ENV = {"JEV_API_KEY": "test-jev-key-123", "JEV_API_URL": "https://jev.test/ask"}

JOB_TEXT = (
    "Au sein de l'équipe Systèmes d'information, vous automatisez les flux entre le CRM, "
    "la facturation et l'outil de support. Vous concevez des scénarios Make et n8n, "
    "écrivez des scripts Python pour les intégrations d'API REST, documentez chaque flux "
    "et formez les équipes métier à leur usage. Vous suivez les incidents de niveau 2 sur "
    "les intégrations et proposez des améliorations continues. Poste basé à Toulouse, deux "
    "jours de télétravail par semaine, CDI, démarrage en janvier."
)
OTHER_TEXT = (
    "Notre boulangerie artisanale recherche un pâtissier confirmé pour préparer les "
    "entremets, viennoiseries et tartes du jour. Vous travaillez de nuit avec le chef "
    "boulanger, gérez les commandes de matières premières, respectez les règles d'hygiène "
    "et participez à la création des nouvelles recettes de saison. Expérience de trois ans "
    "en pâtisserie demandée, CAP pâtissier exigé, travail le week-end par roulement."
)

DIRECT = {
    "title": "Intégrateur Make / n8n", "company": "Violette Conseil", "location": "Toulouse",
    "url": "https://jobboard-hebdo.example/jobs/9912", "source": "jobboard_hebdo_alert",
    "text": JOB_TEXT,
}
AGENCY = {
    "title": "Intégrateur no-code (H/F)", "company": "Cabinet Azur Talents",
    "location": "Toulouse (31)", "url": "https://azur-talents.example/offres/4471",
    "source": "apec_alert",
    "text": "Notre client, éditeur toulousain, recrute. " + JOB_TEXT,
}
# The same job reworded: similar enough to be the same job, not enough to be sure.
REWORDED = {
    "title": "Intégrateur automatisation", "company": "Nord Sud Recrutement",
    "location": "Toulouse", "url": "https://hellowork.example/emplois/77120",
    "source": "hellowork_alert",
    "text": "Rattaché à la DSI, vous automatisez les flux entre le CRM, la facturation et "
            "l'outil de support. Vous concevez des scénarios Make et n8n, écrivez des scripts "
            "Python pour les intégrations d'API REST et documentez chaque flux. Vous assurez "
            "le support de niveau 2 sur les intégrations et proposez des améliorations. "
            "Toulouse, télétravail partiel, CDI à pourvoir dès que possible.",
}
PASTRY = {
    "title": "Pâtissier confirmé", "company": "Fournil du Capitole", "location": "Toulouse",
    "url": "https://jobboard-hebdo.example/jobs/5501", "source": "jobboard_hebdo_alert",
    "text": OTHER_TEXT,
}


def _posting(vault, sighting: dict, at: str | None = None) -> str:
    path = vault.scratch / f"sightings-{len(list(vault.scratch.iterdir()))}.json"
    path.write_text(json.dumps({"message_id": None, "sightings": [sighting]},
                               ensure_ascii=False), encoding="utf-8")
    run = vault.run(ADD, "--input", str(path), env={"JOBPIPE_NOW": at} if at else None)
    assert run.exit_code == 0, run.stdout + run.stderr
    [pid] = run.body["data"]["postings"]["created"]
    return pid


def _jev(vault, answers: dict[tuple[str, str], float], status: int = 200) -> dict[str, str]:
    """Record Jev's P(same job) per pair of Posting ids; returns the env to use them."""
    recordings = vault.scratch / f"recordings-{len(list(vault.scratch.iterdir()))}"
    (recordings / "jev").mkdir(parents=True)
    for pair, p in answers.items():
        first, second = sorted(pair)
        (recordings / "jev" / f"same-job-{first}-{second}.json").write_text(
            json.dumps({"status": status, "body": jev.body({"same_job": jev.noul(p)})}),
            encoding="utf-8")
    vault.write_env(JEV_ENV)
    return {"JOBPIPE_RECORDINGS_DIR": str(recordings)}


def _jev_asked(vault) -> list[str]:
    """The Jev requests saved under 9-system/data/raw, by file name."""
    return sorted(path.name for path in (vault.root / "9-system/data" / "raw").glob("*/jev/*.json"))


def _sent(vault) -> dict:
    """The one "same job?" request sent to Jev, as saved raw."""
    [path] = (vault.root / "9-system/data" / "raw").glob("*/jev/same-job-*.json")
    return json.loads(path.read_text(encoding="utf-8"))["request"]


def _apply(vault, pid: str) -> None:
    """The Candidate labels the Posting `apply` and the sweep creates its Application."""
    vault.set_frontmatter(f"5-job-postings/{pid}.md", {"label": "apply", "profile": "menuisier"})
    run = vault.run(SWEEP)
    assert run.exit_code == 0, run.stdout + run.stderr
    assert (vault.root / "6-job-applications" / f"{pid}.md").is_file()


def _merge(vault, env: dict[str, str] | None = None):
    run = vault.run(MERGE, env=env)
    assert run.exit_code == 0, run.stdout + run.stderr
    return run


def test_reposts_by_different_posters_merge_into_one_posting_keeping_both_sources(vault):
    direct = _posting(vault, DIRECT, at="2026-11-27T07:00:00+00:00")
    agency = _posting(vault, AGENCY)

    run = _merge(vault)

    postings = vault.postings()
    kept, merged = postings[direct], postings[agency]
    assert sorted(kept["sources"]) == ["apec_alert", "jobboard_hebdo_alert"]
    assert kept["first_seen"] == "2026-11-27T07:00:00Z"
    assert kept["status"] == "to_triage"
    assert merged["status"] == "archived"
    assert merged["archive_reason"] == "duplicate"
    assert merged["duplicate_of"] == f"[[5-job-postings/{direct}]]"
    assert run.body["data"]["merged"] == {agency: direct}


def test_clearly_different_postings_are_never_merged_nor_sent_to_jev(vault):
    direct = _posting(vault, DIRECT)
    pastry = _posting(vault, PASTRY)

    run = _merge(vault, _jev(vault, {}))

    postings = vault.postings()
    assert [postings[pid]["status"] for pid in (direct, pastry)] == ["to_triage", "to_triage"]
    assert postings[direct]["sources"] == ["jobboard_hebdo_alert"]
    assert "duplicate_of" not in postings[pastry]
    assert run.body["data"]["merged"] == {}
    assert _jev_asked(vault) == []


def test_a_grey_zone_pair_jev_calls_the_same_job_is_merged(vault):
    direct = _posting(vault, DIRECT, at="2026-11-27T07:00:00+00:00")
    reworded = _posting(vault, REWORDED)

    run = _merge(vault, _jev(vault, {(direct, reworded): 0.93}))

    postings = vault.postings()
    assert postings[reworded]["duplicate_of"] == f"[[5-job-postings/{direct}]]"
    assert postings[direct]["sources"] == ["jobboard_hebdo_alert", "hellowork_alert"]
    assert run.body["data"]["merged"] == {reworded: direct}
    assert len(_jev_asked(vault)) == 1
    assert run.body["cost_eur"] > 0  # the tokens Jev reports using


def test_a_same_job_answer_in_the_old_internal_shape_is_a_wait_and_merges_nothing(vault):
    direct = _posting(vault, DIRECT, at="2026-11-27T07:00:00+00:00")
    reworded = _posting(vault, REWORDED)
    env = _jev(vault, {(direct, reworded): 0.93})
    [recording] = (vault.scratch.glob("recordings-*/jev/same-job-*.json"))
    recording.write_text(json.dumps({"status": 200, "body": {
        "answers": {"same_job": {"p": 0.93}}}}), encoding="utf-8")

    run = vault.run(MERGE, env=env)

    assert (run.body["code"], run.body["next_step"]) == ("E401", "wait")
    assert "System One" in run.body["detail"]
    assert vault.postings()[reworded].get("duplicate_of") is None


@pytest.mark.parametrize("status, answer", [
    (200, jev.choice("same", ["same", "different"])),  # not a yes/no answer
    (500, jev.noul(0.93)),
])
def test_a_jev_error_on_a_same_job_check_never_merges_the_pair(vault, status, answer):
    direct = _posting(vault, DIRECT, at="2026-11-27T07:00:00+00:00")
    reworded = _posting(vault, REWORDED)
    env = _jev(vault, {(direct, reworded): 0.93})
    [recording] = (vault.scratch.glob("recordings-*/jev/same-job-*.json"))
    recording.write_text(json.dumps({"status": status, "body": jev.body(
        {"same_job": answer})}), encoding="utf-8")

    run = vault.run(MERGE, env=env)
    again = vault.run(MERGE, env=env)

    assert (run.body["code"], run.body["next_step"]) == ("E401", "wait")
    assert run.body["data"]["merged"] == {}
    assert again.body["code"] == "E401"  # nothing remembered: asked again next run
    assert vault.postings()[reworded].get("duplicate_of") is None


def test_a_grey_zone_pair_jev_calls_different_jobs_stays_apart_and_is_not_asked_again(vault):
    direct = _posting(vault, DIRECT)
    reworded = _posting(vault, REWORDED)
    env = _jev(vault, {(direct, reworded): 0.08})

    first = _merge(vault, env)
    _posting(vault, PASTRY)
    again = _merge(vault, env)

    postings = vault.postings()
    assert [postings[pid]["status"] for pid in (direct, reworded)] == ["to_triage", "to_triage"]
    assert first.body["data"]["merged"] == again.body["data"]["merged"] == {}
    assert first.body["data"]["problems"] == []
    assert len(_jev_asked(vault)) == 1


def test_a_grey_zone_pair_jev_is_unsure_about_stays_apart_and_is_escalated(vault):
    direct = _posting(vault, DIRECT)
    reworded = _posting(vault, REWORDED)

    run = _merge(vault, _jev(vault, {(direct, reworded): 0.55}))

    assert run.body["data"]["merged"] == {}
    [problem] = run.body["data"]["problems"]
    assert (problem["code"], problem["next_step"]) == ("E203", "escalate")
    assert {problem["posting_id"], problem["other_posting_id"]} == {direct, reworded}


def test_without_jev_a_grey_zone_pair_waits_for_a_later_run(vault):
    direct = _posting(vault, DIRECT)
    reworded = _posting(vault, REWORDED)

    waiting = _merge(vault)
    later = _merge(vault, _jev(vault, {(direct, reworded): 0.93}))

    assert waiting.body["data"]["mode"] == "jev_unavailable"
    assert waiting.body["data"]["merged"] == {}
    assert waiting.body["data"]["undecided"] == [sorted((direct, reworded))]
    assert later.body["data"]["merged"] == {reworded: direct}


def test_a_merge_keeps_the_posting_with_an_application_and_every_link(vault):
    direct = _posting(vault, DIRECT, at="2026-11-27T07:00:00+00:00")
    agency = _posting(vault, AGENCY)
    _apply(vault, agency)
    application = (vault.root / "6-job-applications" / f"{agency}.md").read_text(encoding="utf-8")

    run = _merge(vault)

    postings = vault.postings()
    assert run.body["data"]["merged"] == {direct: agency}
    assert postings[agency]["status"] == "shortlisted"
    assert postings[agency]["first_seen"] == "2026-11-27T07:00:00Z"
    assert sorted(postings[agency]["sources"]) == ["apec_alert", "jobboard_hebdo_alert"]
    # Both notes stay, so every [[5-job-postings/<id>]] link still resolves.
    assert postings[direct]["id"] == direct
    assert postings[direct]["duplicate_of"] == f"[[5-job-postings/{agency}]]"
    assert (vault.root / "6-job-applications" / f"{agency}.md").read_text(
        encoding="utf-8") == application
    assert f"posting: '[[5-job-postings/{agency}]]'" in application or \
        f'posting: "[[5-job-postings/{agency}]]"' in application
    assert not (vault.root / "6-job-applications" / f"{direct}.md").exists()


def test_two_postings_that_both_have_an_application_are_never_merged(vault):
    direct = _posting(vault, DIRECT)
    agency = _posting(vault, AGENCY)
    _apply(vault, direct)
    _apply(vault, agency)

    run = _merge(vault)

    postings = vault.postings()
    assert [postings[pid]["status"] for pid in (direct, agency)] == [
        "shortlisted", "shortlisted"]
    assert run.body["data"]["merged"] == {}
    [problem] = run.body["data"]["problems"]
    assert problem["code"] == "E203"


def test_a_later_sighting_of_a_merged_url_adds_its_source_to_the_kept_posting(vault):
    direct = _posting(vault, DIRECT, at="2026-11-27T07:00:00+00:00")
    agency = _posting(vault, AGENCY)
    _merge(vault)

    path = vault.scratch / "again.json"
    again = {**AGENCY, "source": "linkedin_alert"}
    path.write_text(json.dumps({"message_id": None, "sightings": [again]},
                               ensure_ascii=False), encoding="utf-8")
    run = vault.run(ADD, "--input", str(path))

    assert run.exit_code == 0, run.stdout
    assert run.body["data"]["postings"] == {"created": [], "updated": [direct]}
    postings = vault.postings()
    assert postings[direct]["sources"] == ["jobboard_hebdo_alert", "apec_alert",
                                           "linkedin_alert"]
    assert postings[agency]["sources"] == ["apec_alert"]


def test_the_same_job_question_is_sent_with_true_and_false_criteria(vault):
    direct = _posting(vault, DIRECT)
    reworded = _posting(vault, REWORDED)

    _merge(vault, _jev(vault, {(direct, reworded): 0.93}))

    question = _sent(vault)["questions"]["same_job"]
    assert question["type"] == "noul"
    assert set(question["criteria"]) == {"true", "false"}
    assert all(text.strip() for text in question["criteria"].values())


def test_the_same_job_threshold_setting_decides_whether_a_grey_zone_pair_is_merged(vault):
    direct = _posting(vault, DIRECT, at="2026-11-27T07:00:00+00:00")
    reworded = _posting(vault, REWORDED)
    vault.set_frontmatter("3-settings/jev.md", {"same_job_min_probability": 0.9})

    run = _merge(vault, _jev(vault, {(direct, reworded): 0.85}))

    assert run.body["data"]["merged"] == {}
    [problem] = run.body["data"]["problems"]
    assert (problem["code"], problem["next_step"]) == ("E203", "escalate")


def test_the_scoring_gate_thresholds_do_not_change_the_same_job_decision(vault):
    direct = _posting(vault, DIRECT, at="2026-11-27T07:00:00+00:00")
    reworded = _posting(vault, REWORDED)
    vault.set_frontmatter("3-settings/jev.md", {"same_job_min_probability": 0.8})
    for slug in ("menuisier", "hybrid", "creative"):
        vault.set_frontmatter(f"2-profiles/{slug}/scoring.md",
                              {"gate_thresholds": {"fail": 0.99, "pass": 0.99}})

    run = _merge(vault, _jev(vault, {(direct, reworded): 0.85}))

    assert run.body["data"]["merged"] == {reworded: direct}


def test_the_same_job_request_never_carries_an_identity_value(vault):
    vault.write_identity()
    direct = _posting(vault, DIRECT)
    reworded = _posting(vault, {**REWORDED, "text": REWORDED["text"]
                                + " Contact : camille.durand@example.org"})

    _merge(vault, _jev(vault, {(direct, reworded): 0.93}))

    sent = json.dumps(_sent(vault), ensure_ascii=False)
    assert "camille" not in sent.casefold()
    assert "[REDACTED:identity.email]" in sent


@pytest.mark.parametrize("threshold", [None, "high", 0.5, 1.2])
def test_a_broken_same_job_threshold_is_for_the_candidate_to_fix(vault, threshold):
    direct = _posting(vault, DIRECT)
    reworded = _posting(vault, REWORDED)
    vault.set_frontmatter("3-settings/jev.md", {"same_job_min_probability": threshold})

    run = vault.run(MERGE, env=_jev(vault, {(direct, reworded): 0.93}))

    assert (run.exit_code, run.body["code"]) == (5, "E003"), run.stdout + run.stderr
    assert "same_job_min_probability" in run.body["detail"]
    assert vault.postings()[reworded].get("duplicate_of") is None


def _only_enabled(vault, *enabled: str) -> None:
    """Pause every Profile but `enabled`, so new Sightings are found by those only."""
    for profile in ("creative", "hybrid", "menuisier"):
        vault.set_frontmatter(f"2-profiles/{profile}/search.md",
                              {"enabled": profile in enabled})


def test_a_merged_posting_is_found_by_the_profiles_of_both(vault):
    _only_enabled(vault, "menuisier")
    direct = _posting(vault, DIRECT, at="2026-11-27T07:00:00+00:00")
    _only_enabled(vault, "hybrid")
    agency = _posting(vault, AGENCY)

    _merge(vault)

    postings = vault.postings()
    assert postings[direct]["found_by"] == ["hybrid", "menuisier"]
    assert postings[agency]["found_by"] == ["hybrid"]


def test_a_later_sighting_of_a_merged_url_adds_its_profiles_to_the_kept_posting(vault):
    _only_enabled(vault, "menuisier")
    direct = _posting(vault, DIRECT, at="2026-11-27T07:00:00+00:00")
    _posting(vault, AGENCY)
    _merge(vault)
    _only_enabled(vault, "creative")

    path = vault.scratch / "again.json"
    path.write_text(json.dumps({"sightings": [AGENCY]}, ensure_ascii=False), encoding="utf-8")
    run = vault.run(ADD, "--input", str(path))

    assert run.exit_code == 0, run.stdout + run.stderr
    assert vault.postings()[direct]["found_by"] == ["creative", "menuisier"]
