"""`models:` in 3-settings/run.md sets the model each Harness runs; a Harness the note
gives no model runs its adapter's default. A typo must not silently fall back."""

from __future__ import annotations

import pytest

from jobpipe.errors import ToolError
from jobpipe.harness import HARNESSES, agent_command
from jobpipe.settings import RUN_NOTE, load_run_settings


def _with_models(vault, lines: str) -> None:
    note = vault.root / RUN_NOTE
    text = note.read_text(encoding="utf-8")
    note.write_text(text.replace("---\n", f"---\nmodels:\n{lines}", 1), encoding="utf-8")


def _model_on_command_line(vault, name: str, monkeypatch) -> str:
    monkeypatch.delenv("JOBPIPE_AGENT_CMD", raising=False)
    models = load_run_settings(vault.root).models
    command = agent_command(HARNESSES[name], "drafts", models[name])
    return command[command.index("--model") + 1]


def test_each_harness_runs_the_model_the_run_note_sets_or_its_default(vault, monkeypatch):
    for name, adapter in HARNESSES.items():
        assert _model_on_command_line(vault, name, monkeypatch) == adapter.default_model
    _with_models(vault, "  claude: opus\n  codex: gpt-6.2\n")
    assert _model_on_command_line(vault, "claude", monkeypatch) == "opus"
    assert _model_on_command_line(vault, "codex", monkeypatch) == "gpt-6.2"
    assert _model_on_command_line(vault, "gemini", monkeypatch) == "flash"


@pytest.mark.parametrize("lines", ["  claud: opus\n", "  claude: ''\n", "  claude: [a]\n"])
def test_a_model_for_an_unknown_harness_or_not_a_name_is_refused(vault, lines):
    _with_models(vault, lines)
    with pytest.raises(ToolError) as refused:
        load_run_settings(vault.root)
    assert refused.value.error.code == "E003"
