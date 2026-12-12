"""jobpipe-settings changes one allowed setting in a settings note, so the web UI never
edits a note itself. The value is typed from the key, the changed note is checked by
the loader the pipeline uses before it replaces the note, and only the one line of the
setting changes: the body, the other properties, their order, quoting and comments
stay as the Candidate (or Obsidian) wrote them."""

from __future__ import annotations

import pytest
import yaml

from jobpipe.settings import load_run_settings, load_ui_settings

SETTINGS = "jobpipe.tools.settings"


def _set(vault, note: str, key: str, value: str):
    return vault.run(SETTINGS, "set", note, key, value)


def _text(vault, note: str) -> str:
    return (vault.root / note).read_text(encoding="utf-8")


def _front(vault, note: str) -> dict:
    return yaml.safe_load(_text(vault, note).split("---", 2)[1])


def _changed_lines(before: str, after: str) -> list[tuple[str, str]]:
    old, new = before.split("\n"), after.split("\n")
    assert len(old) == len(new), "lines were added or removed"
    return [(a, b) for a, b in zip(old, new) if a != b]


def _refused(run, code: str, *words: str) -> dict:
    assert run.exit_code != 0, run.stdout
    body = run.body
    assert body["code"] == code, body
    for word in words:
        assert word in body["detail"] + (body.get("hint") or ""), (word, body)
    return body


# Every allowed key: (note, key, value given, the line it becomes).
ALLOWED = [
    ("3-settings/run.md", "dry_run", "true", "dry_run: true"),
    ("3-settings/run.md", "schedule.time", "08:15", '  time: "08:15"'),
    ("3-settings/sources.md", "sources.hellowork.enabled", "true", "    enabled: true"),
    ("3-settings/sources.md", "sources.hellowork.max_offers", "25", "    max_offers: 25"),
    ("3-settings/sources.md", "sources.meteojob.max_pages", "4", "    max_pages: 4"),
    ("3-settings/sources.md", "sources.france_travail.max_offers", "120",
     "    max_offers: 120"),
    ("3-settings/sources.md", "sources.linkedin_alert.enabled", "false",
     "    enabled: false"),
    ("3-settings/jev.md", "jev.enabled", "false", "  enabled: false"),
    ("2-profiles/menuisier/search.md", "enabled", "false", "enabled: false"),
    ("2-profiles/menuisier/scoring.md", "weights.must_cov", "0.75", "  must_cov: 0.75"),
    ("2-profiles/menuisier/scoring.md", "salary.weight", "0.3", "  weight: 0.3"),
    ("2-profiles/menuisier/scoring.md", "salary.target_net_monthly", "2400",
     "  target_net_monthly: 2400"),
    ("2-profiles/menuisier/scoring.md", "thresholds.archive", "0.4", "  archive: 0.4"),
    ("2-profiles/menuisier/scoring.md", "thresholds.shortlist", "0.65",
     "  shortlist: 0.65"),
    ("2-profiles/creative/scoring.md", "esn_penalty", "0.2", "esn_penalty: 0.2"),
]


@pytest.mark.parametrize("note,key,value,line", ALLOWED)
def test_each_allowed_key_changes_only_its_own_line(vault, note, key, value, line):
    before = _text(vault, note)
    old = _front(vault, note)
    run = _set(vault, note, key, value)
    assert run.exit_code == 0, run.stdout + run.stderr
    after = _text(vault, note)
    [(_, new_line)] = _changed_lines(before, after)
    assert new_line == line
    data = run.body["data"]
    assert data["note"] == note and data["key"] == key and data["changed"] is True
    # The parsed note is the old one with that one value changed.
    expected = yaml.safe_load(before.split("---", 2)[1])
    target = expected
    *parents, last = key.split(".")
    for part in parents:
        target = target[part]
    target[last] = data["new"]
    assert _front(vault, note) == expected
    assert data["old"] != data["new"]
    assert old != _front(vault, note)


def test_the_quoted_time_and_the_flow_lists_and_comments_are_kept(vault):
    """What write_note's YAML dump would rewrite stays as written."""
    search = "2-profiles/menuisier/search.md"
    path = vault.root / search
    path.write_text(path.read_text(encoding="utf-8").replace(
        "radius_km: 30", "radius_km: 30  # around the workshop"), encoding="utf-8")
    before = _text(vault, search)
    assert "domaines: [M18]" in before and 'commune: "31555"' in before
    assert _set(vault, search, "enabled", "false").exit_code == 0
    assert _changed_lines(before, _text(vault, search)) == [("enabled: true",
                                                             "enabled: false")]

    run_note = "3-settings/run.md"
    before = _text(vault, run_note)
    assert _set(vault, run_note, "dry_run", "true").exit_code == 0
    after = _text(vault, run_note)
    assert 'time: "07:30"' in after
    assert _changed_lines(before, after) == [("dry_run: false", "dry_run: true")]


def test_a_comment_after_the_value_is_kept(vault):
    note = "2-profiles/menuisier/scoring.md"
    path = vault.root / note
    path.write_text(path.read_text(encoding="utf-8").replace(
        "  archive: 0.35", "  archive: 0.35 # tuned on my Labels"), encoding="utf-8")
    assert _set(vault, note, "thresholds.archive", "0.3").exit_code == 0
    assert "  archive: 0.3 # tuned on my Labels\n" in _text(vault, note)


def test_a_key_the_note_leaves_out_is_added_under_its_parent(vault):
    note = "2-profiles/menuisier/scoring.md"
    path = vault.root / note
    text = path.read_text(encoding="utf-8")
    path.write_text(text.replace("esn_penalty: 0.15\n", ""), encoding="utf-8")
    before = _front(vault, note)
    assert "esn_penalty" not in before
    run = _set(vault, note, "esn_penalty", "0.1")
    assert run.exit_code == 0, run.stdout
    after = _front(vault, note)
    assert after.pop("esn_penalty") == 0.1
    assert after == before
    assert run.body["data"]["old"] is None


def test_a_harness_model_is_added_then_changed_and_the_run_reads_it(vault):
    note = "3-settings/run.md"
    assert "models" not in _front(vault, note)
    assert _set(vault, note, "models.codex", "gpt-6.2").exit_code == 0
    assert _front(vault, note)["models"] == {"codex": "gpt-6.2"}
    before = _text(vault, note)
    assert _set(vault, note, "models.codex", "gpt-6.2-sol").exit_code == 0
    assert _changed_lines(before, _text(vault, note)) == [('  codex: "gpt-6.2"',
                                                           '  codex: "gpt-6.2-sol"')]
    assert load_run_settings(vault.root).models["codex"] == "gpt-6.2-sol"


def test_the_same_value_changes_nothing(vault):
    note = "3-settings/run.md"
    path = vault.root / note
    before = path.read_bytes()
    stamp = path.stat().st_mtime_ns
    run = _set(vault, note, "schedule.time", "07:30")
    assert run.exit_code == 0, run.stdout
    assert run.body["data"]["changed"] is False
    assert path.read_bytes() == before and path.stat().st_mtime_ns == stamp


def test_a_new_schedule_time_says_the_schedule_needs_reinstalling(vault):
    run = _set(vault, "3-settings/run.md", "schedule.time", "06:45")
    assert run.body["data"]["reinstall_schedule"] is True
    run = _set(vault, "3-settings/run.md", "dry_run", "true")
    assert run.body["data"]["reinstall_schedule"] is False


# --- The UI settings note -------------------------------------------------------


def test_the_ui_note_is_created_when_missing_and_then_kept(vault):
    note = vault.root / "3-settings/ui.md"
    assert not note.exists()
    assert load_ui_settings(vault.root).goal_sent == 10
    run = _set(vault, "3-settings/ui.md", "goal_sent", "12")
    assert run.exit_code == 0, run.stdout
    assert run.body["data"]["old"] is None
    assert _front(vault, "3-settings/ui.md") == {"goal_sent": 12}
    assert "goal_sent" in note.read_text(encoding="utf-8").split("---", 2)[2]  # explained
    assert load_ui_settings(vault.root).goal_sent == 12
    before = note.read_text(encoding="utf-8")
    assert _set(vault, "3-settings/ui.md", "goal_sent", "15").exit_code == 0
    assert _changed_lines(before, note.read_text(encoding="utf-8")) == [
        ("goal_sent: 12", "goal_sent: 15")]


def test_a_goal_below_one_is_refused_by_the_ui_settings_loader(vault):
    _refused(_set(vault, "3-settings/ui.md", "goal_sent", "0"), "E003", "goal_sent")
    assert not (vault.root / "3-settings/ui.md").exists()


# --- Refusals: the note is untouched ----------------------------------------------


@pytest.mark.parametrize("note,key,value,code,word", [
    ("3-settings/run.md", "max_parallel_fetches", "2", "E002", "dry_run"),
    ("3-settings/run.md", "schedule", "07:00", "E002", "schedule.time"),
    ("3-settings/jev.md", "jev.model", "jev-2.0.0", "E002", "jev.enabled"),
    ("3-settings/jev.md", "same_job_min_probability", "0.9", "E002", "jev.enabled"),
    ("2-profiles/menuisier/scoring.md", "gate_thresholds.fail", "0.8", "E002", "esn_penalty"),
    ("2-profiles/menuisier/search.md", "radius_km", "40", "E002", "enabled"),
    ("3-settings/sources.md", "alerts.lookback_days", "7", "E002", "sources."),
    ("3-settings/sources.md", "sources.indeed.enabled", "true", "E002", "hellowork"),
    ("3-settings/sources.md", "sources.france_travail.max_pages", "2", "E002", "max_offers"),
    ("3-settings/sources.md", "sources.apec_alert.max_offers", "2", "E002", "enabled"),
    ("3-settings/other.md", "dry_run", "true", "E002", "3-settings/run.md"),
    ("2-profiles/nobody/scoring.md", "esn_penalty", "0.1", "E002", "nobody"),
    ("2-profiles/identity.md", "enabled", "true", "E002", "3-settings/run.md"),
    ("3-settings/../3-settings/run.md", "dry_run", "true", "E002", "3-settings/run.md"),
    ("3-settings/run.md", "dry_run", "maybe", "E002", "true or false"),
    ("3-settings/run.md", "agent", "no-such-harness", "E002", "claude"),
    ("3-settings/run.md", "agent_privacy", "off", "E002", "unenforced"),
    ("3-settings/sources.md", "sources.hellowork.max_offers", "2.5", "E002", "whole number"),
    ("2-profiles/menuisier/scoring.md", "esn_penalty", "a lot", "E002", "number"),
    ("2-profiles/menuisier/scoring.md", "esn_penalty", "nan", "E002", "number"),
    ("3-settings/run.md", "schedule.time", 'x"\nevil: 1', "E002", "HH:MM"),
    ("3-settings/run.md", "models.claude", 'x"\nevil: 1', "E002", "model name"),
    ("3-settings/run.md", "models.claud", "opus", "E002", "models.claude"),
])
def test_anything_else_is_refused_and_the_note_untouched(vault, note, key, value, code, word):
    real = vault.root / "3-settings/run.md" if ".." in note else vault.root / note
    before = real.read_bytes() if real.is_file() else None
    _refused(_set(vault, note, key, value), code, word)
    assert (real.read_bytes() if real.is_file() else None) == before


@pytest.mark.parametrize("note,key,value,word", [
    ("3-settings/run.md", "schedule.time", "7:30", "HH:MM"),
    ("3-settings/run.md", "schedule.time", "25:00", "HH:MM"),
    ("2-profiles/menuisier/scoring.md", "thresholds.archive", "1.5", "thresholds.archive"),
    ("2-profiles/menuisier/scoring.md", "salary.target_net_monthly", "-5",
     "target_net_monthly"),
    ("3-settings/sources.md", "sources.hellowork.max_offers", "0", "max_offers"),
])
def test_a_value_the_loader_rejects_leaves_the_note_untouched(vault, note, key, value, word):
    if key.startswith("salary."):  # the loader checks the salary block only when it is on
        path = vault.root / note
        path.write_text(path.read_text(encoding="utf-8").replace(
            "salary:\n  enabled: false", "salary:\n  enabled: true"), encoding="utf-8")
    before = (vault.root / note).read_bytes()
    body = _refused(_set(vault, note, key, value), "E003", word)
    assert "Nothing was saved" in body["hint"]
    assert (vault.root / note).read_bytes() == before
    assert not list((vault.root / note).parent.glob("*.tmp"))


def test_a_note_the_loader_already_refuses_says_to_fix_it_in_obsidian(vault):
    note = "2-profiles/menuisier/scoring.md"
    path = vault.root / note
    path.write_text(path.read_text(encoding="utf-8").replace(
        "poster_type_min_probability: 0.7", "poster_type_min_probability: 7"),
        encoding="utf-8")
    body = _refused(_set(vault, note, "esn_penalty", "0.1"), "E003",
                    "poster_type_min_probability", "Obsidian")
    assert body["data"]["profile"] == "menuisier"


def test_a_note_it_cannot_edit_line_by_line_is_refused(vault):
    """A setting written as a flow mapping cannot be changed on its own line."""
    note = "2-profiles/menuisier/scoring.md"
    path = vault.root / note
    text = path.read_text(encoding="utf-8")
    start = text.index("\nthresholds:\n") + 1
    end = text.index("esn_penalty:")
    path.write_text(text[:start] + "thresholds: {shortlist: 0.7, archive: 0.35}\n"
                    + text[end:], encoding="utf-8")
    before = path.read_bytes()
    _refused(_set(vault, note, "thresholds.archive", "0.3"), "E005", "Obsidian")
    assert path.read_bytes() == before


def test_changes_made_at_once_are_all_kept(vault):
    """The `settings` lock: switches clicked in quick succession each keep the other's."""
    names = ["apec_alert", "indeed_alert", "linkedin_alert", "wttj_alert", "hellowork_alert",
             "hellowork", "meteojob", "free_work"]
    started = [vault.start(SETTINGS, "set", "3-settings/sources.md",
                           f"sources.{name}.enabled",
                           "false" if name.endswith("_alert") else "true")
               for name in names]
    for process in started:
        process.communicate(timeout=60)
        assert process.returncode == 0
    sources = _front(vault, "3-settings/sources.md")["sources"]
    for name in names:
        assert sources[name]["enabled"] is (not name.endswith("_alert")), name


def test_a_missing_settings_note_is_e003(vault):
    (vault.root / "3-settings/jev.md").unlink()
    _refused(_set(vault, "3-settings/jev.md", "jev.enabled", "true"), "E003", "missing")
    assert not (vault.root / "3-settings/jev.md").exists()


def test_a_weight_above_one_is_refused_and_the_pay_switch_can_be_set(vault):
    note = "2-profiles/menuisier/scoring.md"
    _refused(_set(vault, note, "weights.must_cov", "2"), "E002", "0 to 1")
    assert _set(vault, note, "salary.enabled", "false").exit_code == 0
    assert _front(vault, note)["salary"]["enabled"] is False
