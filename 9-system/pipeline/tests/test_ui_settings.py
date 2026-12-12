"""The Settings screen (spec §8): the vault's current Run, Scoring (per Profile) and Jev
settings, each change saved on its own through jobpipe-settings and confirmed with the
note it was saved to; the caps read-only; a new schedule time offers Reinstall the
schedule, run through the runner. And the Dry run toggle of the Runs screen."""

from __future__ import annotations

import re

import yaml

from jobpipe.run_limits import Limits
from jobpipe.ui.runner import Runner
from test_run_wrapper import wait_for
from test_ui_runner import _fake

HX = {"HX-Request": "true"}


def _front(vault, note: str) -> dict:
    return yaml.safe_load((vault.root / note).read_text(encoding="utf-8").split("---", 2)[1])


def _set(ui, note: str, key: str, value: str, **extra: str):
    return ui.post("/settings/set", data={"note": note, "key": key, "value": value, **extra},
                   headers=HX)


def _switch(page: str, key: str) -> str:
    found = re.search(rf'<button[^>]*data-key="{re.escape(key)}"[^>]*>', page)
    assert found, key
    return found.group(0)


def test_the_screen_shows_the_vaults_current_settings(ui, vault):
    vault.set_frontmatter("3-settings/run.md", {"dry_run": True, "schedule": {"time": "06:40"}})
    vault.set_frontmatter("2-profiles/hybrid/scoring.md", {"thresholds": {"archive": 0.3}})
    vault.set_frontmatter("3-settings/jev.md", {"jev": {"enabled": False}})
    page = ui.get("/settings").text
    assert 'aria-checked="true"' in _switch(page, "dry_run")
    assert 'value="06:40"' in page
    assert 'aria-checked="false"' in _switch(page, "jev.enabled")
    # Scoring shows the first Profile by default.
    assert "2-profiles/creative/scoring.md" in page
    page = ui.get("/settings", params={"scoring": "hybrid"}).text
    assert re.search(r'name="value"[^>]*value="0.3"', page)
    # The caps are read-only, from run_limits.
    limits = Limits()
    assert f"€{limits.max_cost_eur:.2f}" in page and f"{limits.max_calls}" in page
    assert "Telegram" not in page and "Daily digest email" not in page


def test_the_profile_filter_picks_the_scoring_profile(ui):
    page = ui.get("/settings", params={"profile": "menuisier"}).text
    assert "2-profiles/menuisier/scoring.md" in page
    fragment = ui.get("/settings/scoring", params={"scoring": "hybrid"}).text
    assert "2-profiles/hybrid/scoring.md" in fragment and "<html" not in fragment


def test_a_change_is_saved_and_confirmed_with_its_note(ui, vault):
    answer = _set(ui, "2-profiles/menuisier/scoring.md", "thresholds.shortlist", "0.65",
                  card="scoring", scoring="menuisier")
    assert answer.status_code == 200
    assert "Saved to 2-profiles/menuisier/scoring.md" in answer.text
    assert _front(vault, "2-profiles/menuisier/scoring.md")["thresholds"]["shortlist"] == 0.65
    assert re.search(r'name="value"[^>]*value="0.65"', answer.text)


def test_a_refused_value_shows_the_loaders_words_and_the_note_is_untouched(ui, vault):
    note = vault.root / "3-settings/run.md"
    before = note.read_bytes()
    answer = _set(ui, "3-settings/run.md", "schedule.time", "25:00", card="run")
    assert answer.status_code == 200
    assert "HH:MM" in answer.text and "Nothing was saved" in answer.text
    assert "Saved to" not in answer.text
    assert note.read_bytes() == before
    assert 'value="07:30"' in answer.text  # the field shows the vault's value again


def test_dry_run_toggles_and_the_header_follows(ui, vault):
    page = ui.get("/settings").text
    assert '"value": "true"' in _switch(page, "dry_run")
    answer = _set(ui, "3-settings/run.md", "dry_run", "true", card="run")
    assert _front(vault, "3-settings/run.md")["dry_run"] is True
    assert "Saved to 3-settings/run.md" in answer.text
    status = re.search(r'<div class="status-line" hx-swap-oob="[^"]*">.*?</div>', answer.text,
                       re.DOTALL)
    assert status and "Dry run" in status.group(0)  # the header, swapped out of band
    assert 'aria-checked="true"' in _switch(answer.text, "dry_run")


def test_jev_switches_off(ui, vault):
    answer = _set(ui, "3-settings/jev.md", "jev.enabled", "false", card="jev")
    assert "Saved to 3-settings/jev.md" in answer.text
    assert _front(vault, "3-settings/jev.md")["jev"]["enabled"] is False


def test_a_new_schedule_time_offers_reinstall_which_runs_through_the_runner(ui, vault):
    job = _fake(vault, key="schedule", seconds=0.2)
    ui.app.state.runner = Runner(vault.root, jobs=[job])
    unchanged = _set(ui, "3-settings/run.md", "schedule.time", "07:30", card="run")
    assert "Reinstall the schedule" not in unchanged.text
    answer = _set(ui, "3-settings/run.md", "schedule.time", "06:15", card="run")
    assert _front(vault, "3-settings/run.md")["schedule"]["time"] == "06:15"
    assert 'hx-post="/settings/reinstall"' in answer.text

    started = ui.post("/settings/reinstall", headers=HX)
    assert started.status_code == 200
    wait_for(lambda: "Schedule reinstalled" in ui.get("/settings/reinstall").text)


def test_a_failed_reinstall_says_so(ui, vault):
    job = _fake(vault, key="schedule", seconds=0.2, exit_code=1)
    ui.app.state.runner = Runner(vault.root, jobs=[job])
    ui.post("/settings/reinstall", headers=HX)
    wait_for(lambda: "E104" in ui.get("/settings/reinstall").text)


def test_the_runs_screen_toggles_dry_run(ui, vault):
    page = ui.get("/runs").text
    switch = _switch(page, "dry_run")
    assert 'aria-checked="false"' in switch and 'hx-post="/runs/dry-run"' in switch
    answer = ui.post("/runs/dry-run", data={"value": "true"}, headers=HX)
    assert answer.headers["HX-Redirect"].startswith("/runs")
    assert _front(vault, "3-settings/run.md")["dry_run"] is True
    assert 'aria-checked="true"' in _switch(ui.get("/runs").text, "dry_run")
    refused = ui.post("/runs/dry-run", data={"value": "perhaps"}, headers=HX)
    assert "true or false" in refused.text


def test_each_agents_model_shows_its_default_and_a_new_one_is_saved(ui, vault):
    page = ui.get("/settings").text
    assert re.search(r'id="model-claude"[^>]*value="sonnet"', page)
    assert re.search(r'id="model-gemini"[^>]*value="flash"', page)
    answer = _set(ui, "3-settings/run.md", "models.claude", "opus", card="run")
    assert "Saved to 3-settings/run.md" in answer.text
    assert _front(vault, "3-settings/run.md")["models"] == {"claude": "opus"}
    assert re.search(r'id="model-claude"[^>]*value="opus"', answer.text)
