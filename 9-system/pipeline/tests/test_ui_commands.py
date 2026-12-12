"""The UI writes only by running a pipeline command and reading its JSON body: `ok`
and its data, or the error's code, detail and hint."""

from __future__ import annotations

import pytest

from jobpipe.ui.commands import command_path, run_command


def test_a_command_runs_against_the_vault_and_its_data_comes_back(vault):
    switch = vault.root / "9-system/data/kill-switch"
    result = run_command(vault.root, "jobpipe-run", "--kill")
    assert result.ok, result.body
    assert result.data == {"kill_switch": "on"}
    assert switch.is_file()
    assert run_command(vault.root, "jobpipe-run", "--release").ok
    assert not switch.exists()


def test_the_kill_switch_set_by_a_command_shows_on_every_page(ui, vault):
    assert run_command(vault.root, "jobpipe-run", "--kill").ok
    assert "Kill switch ON" in ui.get("/approvals").text


def test_an_error_comes_back_with_its_detail_and_hint(vault):
    result = run_command(vault.root, "jobpipe-run", "--no-such-flag")
    assert not result.ok
    assert result.exit_code == 2
    assert result.code == "E002"
    assert "--no-such-flag" in result.detail
    assert result.hint


def test_a_missing_command_says_how_to_install_it(vault):
    result = run_command(vault.root, "jobpipe-not-a-command")
    assert not result.ok
    assert "uv sync" in result.hint


@pytest.mark.parametrize("name", ["rm", "python", "jobpipe-../../bin/sh", "jobpipe-a b", "jobpipe-"])
def test_only_pipeline_commands_can_be_run(name):
    with pytest.raises(ValueError):
        command_path(name)
