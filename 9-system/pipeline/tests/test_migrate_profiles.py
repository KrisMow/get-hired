"""The Profiles migration (ADR 0004): a vault with one search in 2-profile/ and the
scoring note in 3-settings/ becomes one with the Profile `menuisier` in 2-profiles/.
Run as the Candidate runs it, on a vault laid out the old way."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import yaml

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "migrate_profiles.py"
PDF = b"%PDF-1.4 fictional CV\n"
# The sources note before Profiles: menuisier's France Travail search lived here.
SOURCES_BEFORE = """---
alerts:
  inbox_label: jobs-alerts
sources:
  apec_alert:
    enabled: false
  france_travail:
    enabled: true
    commune: "31555"
    domaines:
      - F
      - H
    published_within_days: 3
    max_offers: 300
---

# Sources

Switch a source on or off with `enabled`.
"""
# The same note as the code now ships it (what `git pull` brings).
SOURCES_SHIPPED = """---
alerts:
  inbox_label: jobs-alerts
sources:
  apec_alert:
    enabled: false
  france_travail:
    enabled: true
    max_offers: 300
---

# Sources

Switch a source on or off with `enabled`.
"""


# A Posting scored before Profiles: its flat score fields are menuisier's.
SCORED_POSTING = """---
id: p-2
first_seen: '2026-11-20T07:00:00Z'
gates:
  vivier: 0.98
score_answers:
  must_cov: 0.3
score: 0.3
confidence: 0.9
priority: 0.3
route: archive
status: archived
archive_reason: low_score
must_cov: 0.3
hard_miss: 2
events:
- at: '2026-11-20T07:05:00Z'
  type: scored
  detail: low_score
---

# Menuisier agenceur
"""


def _old_vault(root: Path) -> Path:
    files = {
        "2-profile/search.md": "---\ntarget_roles:\n  - Menuisier agenceur\nlocation: Toulouse\n"
                               "radius_km: 30\nmax_years_required: 5\n---\n\n# Search\n",
        "2-profile/voice-settings.md": "---\nwarmth: 4\n---\n",
        "2-profile/cv/source/cv.md": "# CV\n",
        "2-profile/cv/cv_facts.md": "---\nsource: 2-profile/cv/source/cv.md\nfacts: []\n---\n",
        "2-profile/cv/cv-anonymised.md": "---\nsource: 2-profile/cv/source/cv.md\n---\n",
        "3-settings/scoring.md": "---\njev:\n  enabled: true\n  model: jev-1.13.0\n"
                                 "same_job_min_probability: 0.85\nweights:\n  must_cov: 1\n"
                                 "---\n\nYears: `max_years_required` "
                                 "in `2-profile/search.md`.\n",
        "3-settings/run.md": "---\ndry_run: true\n---\n",
        "3-settings/sources.md": SOURCES_BEFORE,
        "6-job-applications/p-1.md": "---\nposting: \"[[5-job-postings/p-1]]\"\n"
                                     "cv_file: 2-profile/cv/cv--v1--2026-11-20.pdf\n---\n",
        "5-job-postings/p-1.md": "---\nid: p-1\n---\n",
        "5-job-postings/p-2.md": SCORED_POSTING,
        "5-job-postings/p-3.md": "---\nid: p-3\nlabel: no\nlabel_source: triage\n---\n",
    }
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")
    (root / "2-profile/cv/cv--v1--2026-11-20.pdf").write_bytes(PDF)
    # Written by code, as the tests' identity notes are (agents may not write one).
    (root / "2-profile" / "identity.md").write_text("---\nfirst_name: Camille\n---\n",
                                                    encoding="utf-8")
    return root


def _migrate(vault: Path) -> subprocess.CompletedProcess[str]:
    run = subprocess.run([sys.executable, str(SCRIPT), str(vault)], capture_output=True,
                         text=True, encoding="utf-8", timeout=60)
    assert run.returncode == 0, run.stderr
    return run


def _tree(root: Path) -> dict[str, bytes]:
    return {path.relative_to(root).as_posix(): path.read_bytes()
            for path in sorted(root.rglob("*")) if path.is_file()}


def _front(path: Path) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8").split("---", 2)[1])


def test_the_single_search_becomes_the_menuisier_profile(tmp_path):
    vault = _old_vault(tmp_path / "vault")
    _migrate(vault)
    profile = vault / "2-profiles" / "menuisier"
    assert not (vault / "2-profile").exists()
    assert (vault / "2-profiles" / "identity.md").read_text(encoding="utf-8") \
        == "---\nfirst_name: Camille\n---\n"
    assert (vault / "2-profiles" / "voice-settings.md").is_file()
    assert _front(profile / "search.md")["target_roles"] == ["Menuisier agenceur"]
    assert (profile / "cv" / "cv--fr--v1--2026-11-20.pdf").read_bytes() == PDF
    assert (profile / "cv" / "source" / "cv--fr.md").is_file()
    assert (profile / "cv" / "cv_facts--fr.md").is_file()


def test_the_scoring_note_moves_into_the_profile_and_the_shared_settings_stay(tmp_path):
    vault = _old_vault(tmp_path / "vault")
    _migrate(vault)
    scoring = vault / "2-profiles" / "menuisier" / "scoring.md"
    assert _front(scoring)["weights"] == {"must_cov": 1}
    assert "`2-profiles/menuisier/search.md`" in scoring.read_text(encoding="utf-8")
    assert not (vault / "3-settings" / "scoring.md").exists()
    assert sorted(p.name for p in (vault / "3-settings").iterdir()) == [
        "jev.md", "run.md", "sources.md"]


def test_the_jev_settings_every_profile_shares_move_to_their_own_settings_note(tmp_path):
    vault = _old_vault(tmp_path / "vault")
    _migrate(vault)
    assert _front(vault / "3-settings" / "jev.md") == {
        "jev": {"enabled": True, "model": "jev-1.13.0"}, "same_job_min_probability": 0.85}
    scoring = _front(vault / "2-profiles" / "menuisier" / "scoring.md")
    assert "jev" not in scoring and "same_job_min_probability" not in scoring
    assert scoring["weights"] == {"must_cov": 1}


def test_a_shared_jev_note_git_already_brought_is_kept_and_the_profiles_lose_theirs(
        tmp_path):
    vault = _old_vault(tmp_path / "vault")
    (vault / "3-settings" / "jev.md").write_text(
        "---\njev:\n  enabled: false\n  model: jev-1.14.0\nsame_job_min_probability: 0.8\n"
        "---\n", encoding="utf-8")
    _migrate(vault)
    assert _front(vault / "3-settings" / "jev.md")["jev"] == {
        "enabled": False, "model": "jev-1.14.0"}
    assert "jev" not in _front(vault / "2-profiles" / "menuisier" / "scoring.md")


def test_the_profile_is_enabled_and_applications_point_at_the_moved_cv(tmp_path):
    vault = _old_vault(tmp_path / "vault")
    _migrate(vault)
    assert _front(vault / "2-profiles/menuisier/search.md")["enabled"] is True
    assert _front(vault / "6-job-applications/p-1.md")["cv_file"] \
        == "2-profiles/menuisier/cv/cv--fr--v1--2026-11-20.pdf"


def test_the_cv_its_text_and_its_facts_are_renamed_with_their_language(tmp_path):
    # A vault already moved to 2-profiles/ by the first Profiles migration.
    vault = _old_vault(tmp_path / "vault")
    _migrate(vault)
    cv = vault / "2-profiles" / "menuisier" / "cv"
    (cv / "cv--fr--v1--2026-11-20.pdf").rename(cv / "cv--v1--2026-11-20.pdf")
    (cv / "cv--v2--2026-11-28.pdf").write_bytes(PDF)
    (cv / "source" / "cv--fr.md").rename(cv / "source" / "cv.md")
    (cv / "cv_facts--fr.md").rename(cv / "cv_facts.md")
    (cv / "cv-anonymised--fr.md").rename(cv / "cv-anonymised.md")
    application = vault / "6-job-applications" / "p-1.md"
    application.write_text("---\ncv_file: 2-profiles/menuisier/cv/cv--v2--2026-11-28.pdf\n---\n",
                           encoding="utf-8")

    _migrate(vault)

    assert sorted(path.name for path in cv.iterdir() if path.is_file()) == [
        "cv--fr--v1--2026-11-20.pdf", "cv--fr--v2--2026-11-28.pdf",
        "cv-anonymised--fr.md", "cv_facts--fr.md"]
    assert [path.name for path in (cv / "source").iterdir()] == ["cv--fr.md"]
    assert _front(application)["cv_file"] == "2-profiles/menuisier/cv/cv--fr--v2--2026-11-28.pdf"
    assert _front(cv / "cv_facts--fr.md")["source"] == "2-profiles/menuisier/cv/source/cv--fr.md"


def test_running_it_twice_gives_the_same_vault(tmp_path):
    vault = _old_vault(tmp_path / "vault")
    _migrate(vault)
    once = _tree(vault)
    second = _migrate(vault)
    assert _tree(vault) == once
    assert "0 files rewritten" in second.stdout


def test_a_vault_where_git_already_moved_the_scoring_note_is_finished(tmp_path):
    # After `git pull` on the other copy: the tracked scoring note is already in the
    # Profile, while the untracked search note and CV are still in 2-profile/.
    vault = _old_vault(tmp_path / "vault")
    scoring = vault / "2-profiles" / "menuisier" / "scoring.md"
    scoring.parent.mkdir(parents=True)
    (vault / "3-settings" / "scoring.md").rename(scoring)
    _migrate(vault)
    assert (vault / "2-profiles/menuisier/search.md").is_file()
    assert (vault / "2-profiles/menuisier/cv/cv--fr--v1--2026-11-20.pdf").read_bytes() == PDF
    assert not (vault / "2-profile").exists()
    assert not (vault / "3-settings" / "scoring.md").exists()


def test_the_france_travail_search_moves_into_menuisiers_queries(tmp_path):
    vault = _old_vault(tmp_path / "vault")
    _migrate(vault)
    search = _front(vault / "2-profiles/menuisier/search.md")
    assert search["queries"] == {"france_travail": [
        {"domaines": ["F", "H"], "commune": "31555", "published_within_days": 3}]}
    assert search["target_roles"] == ["Menuisier agenceur"]
    sources = vault / "3-settings/sources.md"
    assert _front(sources)["sources"] == {"apec_alert": {"enabled": False},
                                          "france_travail": {"enabled": True,
                                                             "max_offers": 300}}
    assert sources.read_text(encoding="utf-8").endswith(
        "# Sources\n\nSwitch a source on or off with `enabled`.\n")


def test_when_git_already_brought_the_shared_sources_note_menuisier_gets_its_known_query(
        tmp_path):
    vault = _old_vault(tmp_path / "vault")
    (vault / "3-settings/sources.md").write_text(SOURCES_SHIPPED, encoding="utf-8")
    _migrate(vault)
    assert _front(vault / "2-profiles/menuisier/search.md")["queries"] == {"france_travail": [
        {"domaines": ["F", "H"], "commune": "31555", "published_within_days": 1}]}
    assert (vault / "3-settings/sources.md").read_text(encoding="utf-8") == SOURCES_SHIPPED


def test_existing_postings_are_found_by_menuisier(tmp_path):
    vault = _old_vault(tmp_path / "vault")
    _migrate(vault)
    posting = _front(vault / "5-job-postings/p-1.md")
    assert posting == {"id": "p-1", "found_by": ["menuisier"], "profile": "menuisier",
                       "other_profiles": None, "profiles": {}, "label_profile": None}


def test_a_scored_posting_keeps_its_score_as_menuisiers_in_the_profiles_map(tmp_path):
    vault = _old_vault(tmp_path / "vault")
    _migrate(vault)
    posting = _front(vault / "5-job-postings/p-2.md")
    assert (posting["profile"], posting["other_profiles"]) == ("menuisier", None)
    assert posting["profiles"] == {"menuisier": {
        "score": 0.3, "priority": 0.3, "confidence": 0.9, "route": "archive",
        "archive_reason": "low_score", "gates": {"vivier": 0.98}, "unsure_gates": [],
        "score_answers": {"must_cov": 0.3}, "must_cov": 0.3, "hard_miss": 2,
        "nice_cov": None, "flags": {}}}
    assert posting["score"] == 0.3  # the flat fields stay
    text = (vault / "5-job-postings/p-2.md").read_text(encoding="utf-8")
    assert text.endswith("---\n\n# Menuisier agenceur\n")


def test_existing_labels_count_for_menuisier(tmp_path):
    vault = _old_vault(tmp_path / "vault")
    _migrate(vault)
    posting = _front(vault / "5-job-postings/p-3.md")
    assert posting["label_profile"] == "menuisier"  # `label: no`, as Obsidian writes it
    assert _front(vault / "5-job-postings/p-2.md")["label_profile"] is None
    once = _tree(vault)
    _migrate(vault)
    assert _tree(vault) == once


def test_a_vault_migrated_before_labels_had_a_profile_gets_label_profile(tmp_path):
    # Migrated by an earlier version of the script: `profile` is there, `label_profile` not.
    vault = _old_vault(tmp_path / "vault")
    _migrate(vault)
    path = vault / "5-job-postings/p-3.md"
    path.write_text(path.read_text(encoding="utf-8").replace("label_profile: menuisier\n", ""),
                    encoding="utf-8", newline="\n")
    _migrate(vault)
    assert _front(path)["label_profile"] == "menuisier"


def test_existing_applications_are_under_menuisier(tmp_path):
    vault = _old_vault(tmp_path / "vault")
    _migrate(vault)
    path = vault / "6-job-applications/p-1.md"
    assert _front(path) == {"posting": "[[5-job-postings/p-1]]",
                            "cv_file": "2-profiles/menuisier/cv/cv--fr--v1--2026-11-20.pdf",
                            "profile": "menuisier"}
    once = _tree(vault)
    _migrate(vault)
    assert _tree(vault) == once


def test_an_application_given_another_profile_keeps_it(tmp_path):
    vault = _old_vault(tmp_path / "vault")
    path = vault / "6-job-applications/p-1.md"
    path.write_text(path.read_text(encoding="utf-8").replace("---\nposting", "---\nprofile: hybrid\nposting"),
                    encoding="utf-8", newline="\n")
    _migrate(vault)
    assert _front(path)["profile"] == "hybrid"
