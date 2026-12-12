"""write_profile: the import skill hands over a structured Profile payload and the tool
writes a whole, paused Profile folder, or refuses the payload and writes nothing."""

from __future__ import annotations

import copy
import json

import pytest

from jobpipe import drafting
from jobpipe.profiles import load_profiles

TOOL = "jobpipe.tools.write_profile"

# A fictional direction, as the import skill would place it.
PAYLOAD = {
    "slug": "atelier-bois",
    "search": {
        "target_roles": ["Ébéniste", "Cabinetmaker"],
        "keywords": ["bois massif", "CNC"],
        "location": "Albi",
        "radius_km": 40,
        "remote": None,
        "max_years_required": 4,
    },
    "queries": {"france_travail": [
        {"domaines": ["H"], "commune": "81004"},
    ]},
    "scoring": {
        "gate_thresholds": {"fail": 0.7, "pass": 0.7},
        "weights": {"must_cov": 1},
        "thresholds": {"shortlist": 0.7, "archive": 0.35},
        "esn_penalty": 0.15,
        "poster_type_min_probability": 0.7,
        "salary": {"enabled": True, "target_net_monthly": 2100, "weight": 0.2},
    },
    "questions": [{
        "id": "solid_wood",
        "type": "noul",
        "instructions": "Does the job in `posting.text` work mainly with solid wood?",
        "criteria": {"true": "The ad names solid wood as the main material.",
                     "false": "The ad names panels, laminate or no material."},
    }],
    "cv": {
        "fr": [
            {"section": "Expérience", "text": "Fabrication de meubles en chêne massif sur mesure"},
            {"section": "Expérience", "text": "Programmation d'une CNC 3 axes pour des façades"},
        ],
    },
    "notes": "## Platforms ranked\n\n1. Fictional board A\n2. Fictional board B\n",
    "wanted_sources": ["Fictional board A", "Fictional board B"],
    "source": [{"name": "ATB-FR--roles-platforms-search.md",
                "text": "# Atelier bois\n\nResearch written outside the project.\n"}],
}


def _payload(**changes):
    payload = copy.deepcopy(PAYLOAD)
    payload.update(changes)
    return payload


def _write(vault, payload, *args: str):
    path = vault.scratch / f"profile-{len(list(vault.scratch.iterdir()))}.json"
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return vault.run(TOOL, "--input", str(path), *args)


def _folder(vault, slug="atelier-bois"):
    return vault.root / "2-profiles" / slug


def test_a_valid_payload_writes_a_paused_profile_that_loads(vault):
    run = _write(vault, PAYLOAD)

    assert run.exit_code == 0, run.stdout + run.stderr
    search = vault.note(_folder(vault) / "search.md")
    assert search["enabled"] is False
    assert search["target_roles"] == ["Ébéniste", "Cabinetmaker"]
    assert search["queries"]["france_travail"][0]["commune"] == "81004"
    scoring = vault.note(_folder(vault) / "scoring.md")
    assert scoring["salary"]["target_net_monthly"] == 2100
    # Every Profile still loads, so the next tool run is not broken.
    loaded = {profile.slug: profile for profile in load_profiles(vault.root)}
    assert loaded["atelier-bois"].enabled is False
    assert loaded["atelier-bois"].search.radius_km == 40
    assert run.body["data"]["profile"] == "atelier-bois"
    assert run.body["data"]["enabled"] is False


def _without(field):
    payload = copy.deepcopy(PAYLOAD)
    del payload[field]
    return payload


def _search(**changes):
    return _payload(search={**PAYLOAD["search"], **changes})


def _question(**changes):
    return _payload(questions=[{**PAYLOAD["questions"][0], **changes}])


@pytest.mark.parametrize(("payload", "field"), [
    # the Jev settings are shared by every Profile (3-settings/jev.md), never a Profile's
    (_payload(scoring={**PAYLOAD["scoring"], "jev": {"enabled": True, "model": "jev-1"}}),
     "scoring.jev"),
    (_payload(scoring={**PAYLOAD["scoring"], "same_job_min_probability": 0.8}),
     "scoring.same_job_min_probability"),
    (_without("search"), "search"),
    (_without("scoring"), "scoring"),
    (_without("cv"), "cv"),
    (_without("source"), "source"),
    (_payload(slug="Atelier Bois"), "slug"),
    (_search(target_roles=[]), "search.target_roles"),
    (_search(radius_km="forty"), "search.radius_km"),
    (_payload(scoring={**PAYLOAD["scoring"], "thresholds": {"shortlist": 2}}),
     "scoring.thresholds.shortlist"),
    (_payload(cv={"de": PAYLOAD["cv"]["fr"]}), "cv.de"),
    (_payload(cv={"fr": [{"section": "Contact", "text": "Écrire à jo@example.org"}]}),
     "cv.fr[0].text"),
    (_question(instructions="How many years of experience does `posting.text` ask?"),
     "questions[0]"),
    (_question(use="gate"), "questions[0]"),
    (_payload(queries={"indeed": [{"q": "ébéniste"}]}), "queries.indeed"),
    (_payload(queries={"france_travail": [{"domaines": ["H"], "commune": "Albi"}]}),
     "queries.france_travail[0].commune"),
])
def test_an_invalid_payload_is_refused_naming_the_field_and_nothing_is_written(
        vault, payload, field):
    run = _write(vault, payload)

    assert run.exit_code == 2, run.stdout + run.stderr
    assert run.body["code"] == "E002"
    assert run.body["next_step"] == "fix_request"
    assert run.body["param"] == field
    assert run.body["data"]["field"] == field
    assert not _folder(vault).exists()


def test_a_refused_question_names_the_rule_it_breaks(vault):
    run = _write(vault, _question(instructions="Is the job done in a workshop?"))

    assert run.body["param"] == "questions[0]"
    assert run.body["data"]["question"] == "solid_wood"
    assert run.body["data"]["problem"] == "no_state_path"


def test_imported_questions_are_written_as_flag_questions(vault):
    run = _write(vault, PAYLOAD)

    assert run.exit_code == 0, run.stdout
    [question] = vault.note(_folder(vault) / "jev-questions.md")["questions"]
    assert question["use"] == "flag"
    assert question["version"] == 1
    [loaded] = [p for p in load_profiles(vault.root) if p.slug == "atelier-bois"]
    assert [pq.question.use.kind for pq in loaded.questions] == ["flag"]


def test_the_wanted_sources_notes_and_original_note_are_kept(vault):
    run = _write(vault, PAYLOAD)

    assert run.exit_code == 0, run.stdout
    folder = _folder(vault)
    assert vault.note(folder / "wanted-sources.md")["wanted_sources"] == [
        "Fictional board A", "Fictional board B"]
    assert "1. Fictional board A" in (folder / "notes.md").read_text(encoding="utf-8")
    source = (folder / "source.md").read_text(encoding="utf-8")
    assert "Research written outside the project." in source
    assert vault.note(folder / "source.md")["imported_from"] == [
        "ATB-FR--roles-platforms-search.md"]


def test_two_language_notes_make_one_profile_with_cv_facts_in_both_languages(vault):
    english = [{"section": "Experience", "text": "Built solid oak furniture to measure"}]
    payload = _payload(
        cv={"fr": PAYLOAD["cv"]["fr"], "en": english},
        source=[*PAYLOAD["source"], {"name": "ATB-EN--roles-platforms-search.md",
                                     "text": "# Wood workshop\n\nThe English research.\n"}])

    run = _write(vault, payload)

    assert run.exit_code == 0, run.stdout
    assert run.body["data"]["cv_languages"] == ["en", "fr"]
    french = drafting.cv_facts(vault.root, "atelier-bois", "fr")
    assert [fact["text"] for fact in french.facts.values()] == [
        "Fabrication de meubles en chêne massif sur mesure",
        "Programmation d'une CNC 3 axes pour des façades"]
    in_english = drafting.cv_facts(vault.root, "atelier-bois", "en")
    assert in_english.language == "en" and in_english.fallback is None
    assert [fact["text"] for fact in in_english.facts.values()] == [
        "Built solid oak furniture to measure"]
    source = (_folder(vault) / "source.md").read_text(encoding="utf-8")
    assert "Research written outside the project." in source
    assert "The English research." in source


def test_an_existing_profile_is_refused_unless_replaced(vault):
    run = _write(vault, _payload(slug="hybrid"))

    assert run.exit_code == 2
    assert run.body["param"] == "slug"
    assert vault.note(_folder(vault, "hybrid") / "search.md")["enabled"] is True

    replaced = _write(vault, _payload(slug="hybrid"), "--replace")

    assert replaced.exit_code == 0, replaced.stdout
    assert vault.note(_folder(vault, "hybrid") / "search.md")["location"] == "Albi"
    assert vault.note(_folder(vault, "hybrid") / "search.md")["enabled"] is False


def test_the_tool_never_reads_the_identity_note_or_send_packs(vault):
    vault.write_identity()
    identity = vault.root / "2-profiles" / "identity.md"
    outbox = vault.root / "4-outbox"
    outbox.mkdir(exist_ok=True)
    (outbox / "pack.md").write_text("fictional Send pack\n", encoding="utf-8")
    for locked in (identity, outbox / "pack.md", outbox):
        locked.chmod(0)
    try:
        run = _write(vault, PAYLOAD)
    finally:
        for locked in (outbox, outbox / "pack.md", identity):
            locked.chmod(0o700)

    assert run.exit_code == 0, run.stdout + run.stderr


def test_original_notes_given_as_files_are_kept_verbatim_under_their_names(vault):
    french = vault.scratch / "ATB-FR--roles-platforms-search.md"
    french.write_text("# Atelier bois\n\n| Rang | Plateforme |\n|---|---|\n| 1 | A |\n",
                      encoding="utf-8")
    english = vault.scratch / "ATB-EN--roles-platforms-search.md"
    english.write_text("# Wood workshop\n\nThe English research.\n", encoding="utf-8")

    run = _write(vault, _without("source"), "--source", str(french), "--source", str(english))

    assert run.exit_code == 0, run.stdout + run.stderr
    source = (_folder(vault) / "source.md").read_text(encoding="utf-8")
    assert "| Rang | Plateforme |\n|---|---|\n| 1 | A |\n" in source
    assert "The English research." in source
    assert vault.note(_folder(vault) / "source.md")["imported_from"] == [
        "ATB-FR--roles-platforms-search.md", "ATB-EN--roles-platforms-search.md"]


@pytest.mark.parametrize("locked", [
    "2-profiles/identity.md", "4-outbox/pack.md", "2-profiles/menuisier/cv/source/cv.md",
    ".env", "9-system/.env", "2-profile/identity.md",
    "2-profiles/menuisier/cv/cv--fr--v1--2026-11-20.pdf"])
def test_a_locked_note_is_never_copied_in_as_an_original_note(vault, locked):
    vault.write_identity()
    path = vault.root / locked
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        path.write_text("fictional private text\n", encoding="utf-8")

    run = _write(vault, PAYLOAD, "--source", str(path))

    assert run.exit_code == 2, run.stdout + run.stderr
    assert run.body["param"] == "source"
    assert not _folder(vault).exists()


def test_a_private_note_outside_the_vault_is_never_copied_in_either(vault):
    """The deny rules match at any depth, so a secrets file or an old identity note kept
    outside the vault is as private as one inside it."""
    for name in (".env", "2-profile/identity.md"):
        path = vault.scratch / "elsewhere" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("fictional private text\n", encoding="utf-8")

        run = _write(vault, PAYLOAD, "--source", str(path))

        assert run.exit_code == 2, run.stdout + run.stderr
        assert run.body["param"] == "source"
        assert not _folder(vault).exists()
