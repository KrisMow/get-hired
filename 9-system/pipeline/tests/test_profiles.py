"""Profiles (ADR 0004): every folder under 2-profiles/ is a Profile, checked before a
tool uses any of them; a broken one stops the tool with E003 naming the Profile and
the field."""

from __future__ import annotations

import shutil

import pytest

from jobpipe import profiles

SCORE = "jobpipe.tools.score_postings"
FETCH = "jobpipe.tools.fetch_alerts"
MENUISIER = "2-profiles/menuisier"


def _add_profile(vault, slug: str, **search: object) -> None:
    """A copy of menuisier under another slug, with its search note changed."""
    shutil.copytree(vault.root / MENUISIER, vault.root / "2-profiles" / slug)
    if search:
        vault.set_frontmatter(f"2-profiles/{slug}/search.md", search)


def _stopped(run, profile: str, field: str) -> None:
    assert run.exit_code == 5, run.stdout + run.stderr
    assert run.body["code"] == "E003"
    assert run.body["data"] == {"profile": profile, "field": field}
    assert profile in run.body["detail"] and field in run.body["detail"]


@pytest.mark.parametrize("update, field", [
    ({"radius_km": "thirty"}, "radius_km"),
    ({"target_roles": []}, "target_roles"),
    ({"enabled": "yes"}, "enabled"),
    ({"max_years_required": None}, "max_years_required"),
])
def test_a_bad_search_field_stops_the_tool_naming_the_profile_and_field(vault, update, field):
    vault.set_frontmatter(f"{MENUISIER}/search.md", update)

    _stopped(vault.run(SCORE), "menuisier", field)


@pytest.mark.parametrize("queries, field", [
    ({"monster": [{"keywords": ["menuisier"]}]}, "queries.monster"),
    ({"france_travail": {"domaines": ["F"]}}, "queries.france_travail"),
    ({"france_travail": [{"commune": "31555", "domaines": ["F16x"]}]},
     "queries.france_travail[0].domaines"),
])
def test_a_bad_query_stops_the_tool_naming_the_profile_and_field(vault, queries, field):
    vault.set_frontmatter(f"{MENUISIER}/search.md", {"queries": queries})

    _stopped(vault.run(SCORE), "menuisier", field)


def test_a_query_of_a_paused_profile_naming_an_unknown_source_stops_the_tool(vault):
    vault.set_frontmatter("2-profiles/creative/search.md",
                          {"queries": {"indeed": [{"keywords": ["design"]}]}})

    _stopped(vault.run(FETCH, env=vault.inbox()), "creative", "queries.indeed")


def test_a_bad_scoring_field_stops_the_tool_naming_the_profile_and_field(vault):
    vault.set_frontmatter(f"{MENUISIER}/scoring.md", {"thresholds": {"shortlist": 2}})

    run = vault.run(SCORE)

    _stopped(run, "menuisier", "thresholds.shortlist")
    assert run.body["param"] == f"{MENUISIER}/scoring.md"


def test_any_broken_profile_stops_the_tool_even_a_paused_one(vault):
    (vault.root / "2-profiles" / "creative" / "scoring.md").unlink()  # creative is paused

    run = vault.run(FETCH, env=vault.inbox())

    _stopped(run, "creative", "scoring.md")
    assert run.body["param"] == "2-profiles/creative/scoring.md"


@pytest.mark.parametrize("folder", ["Hybrid", "ia_btp", "ia--btp", "-btp"])
def test_a_profile_folder_not_named_by_a_slug_stops_the_tool(vault, folder):
    shutil.copytree(vault.root / MENUISIER, vault.root / "2-profiles" / folder)

    run = vault.run(SCORE)

    _stopped(run, folder, "slug")
    assert "lowercase" in run.body["hint"]


def test_a_vault_without_profiles_stops_the_tool(vault):
    for profile in ("creative", "hybrid", "menuisier"):
        shutil.rmtree(vault.root / "2-profiles" / profile)

    run = vault.run(SCORE)

    assert run.exit_code == 5
    assert run.body["code"] == "E003"
    assert run.body["param"] == "2-profiles"


def test_hyphenated_profiles_load_and_only_enabled_ones_are_exposed(vault):
    _add_profile(vault, "ia-btp", enabled=False, radius_km=50)

    loaded = profiles.load_profiles(vault.root)

    assert [p.slug for p in loaded] == ["creative", "hybrid", "ia-btp", "menuisier"]
    assert loaded[2].search.radius_km == 50 and not loaded[2].enabled
    assert [p.slug for p in profiles.enabled_profiles(vault.root)] == ["hybrid", "menuisier"]


def test_each_profile_loads_its_own_queries(vault):
    [creative, hybrid, menuisier] = profiles.load_profiles(vault.root)

    assert [q.domaines for q in creative.queries.france_travail] == [["B"]]
    assert [q.domaines for q in hybrid.queries.france_travail] == [["M18"]]
    [query] = menuisier.queries.france_travail
    assert query.commune == "31555"
