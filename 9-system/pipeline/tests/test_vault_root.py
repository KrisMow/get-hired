"""The vault root is found from the code's own location, or from VAULT_PATH."""

from __future__ import annotations

import shutil
from pathlib import Path

import jobpipe

TOOL = "jobpipe.tools.sample_fetch"
PACKAGE_DIR = Path(jobpipe.__file__).resolve().parent


def _install_code_into(vault_root: Path) -> Path:
    """Place the pipeline package inside a vault copy, as it ships in the vault."""
    src = vault_root / "9-system/pipeline" / "src"
    shutil.copytree(PACKAGE_DIR, src / "jobpipe",
                    ignore=shutil.ignore_patterns("__pycache__"))
    return src


def test_vault_root_resolves_from_the_code_location(vault):
    src = _install_code_into(vault.root)

    run = vault.run(TOOL, "--posting-id", "p-1", "--request", "full-posting",
                    vault_path_override=False, pythonpath=src)

    assert run.exit_code == 0, run.stderr
    assert len(vault.trace_lines()) == 1


def test_vault_path_override_wins_over_the_code_location(vault, tmp_path):
    src = _install_code_into(vault.root)
    other = tmp_path / "other-vault"
    other.mkdir()

    run = vault.run(TOOL, "--posting-id", "p-1", "--request", "full-posting",
                    pythonpath=src, env={"VAULT_PATH": str(other)})

    assert run.exit_code == 0, run.stderr
    assert vault.trace_lines() == []
    assert len(list((other / "9-system/logs").glob("trace-*.jsonl"))) == 1
