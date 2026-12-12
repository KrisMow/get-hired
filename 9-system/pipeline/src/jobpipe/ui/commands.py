"""Run a pipeline command for the UI and read its answer.

Every write the UI makes is a `jobpipe-*` command run as a subprocess: the script of
this interpreter's own environment, against the UI's vault (VAULT_PATH). It answers
under the error contract: a JSON body on stdout, `ok` or an error with `detail` and
`hint`. `run_command` waits for it; long commands (the run, the fetches) go through
the runner instead, which leaves them running on their own.

    result = run_command(vault, "jobpipe-run", "--kill")
    if result.ok: ...result.data...
    else: show result.detail and result.hint
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

PREFIX = "jobpipe-"
TIMEOUT_SECONDS = 120.0


@dataclass(frozen=True)
class CommandResult:
    exit_code: int
    body: dict[str, Any]  # the command's JSON body, or one made up when it gave none

    @property
    def ok(self) -> bool:
        return self.exit_code == 0 and self.body.get("ok") is True

    @property
    def data(self) -> Any:
        return self.body.get("data")

    @property
    def code(self) -> str | None:
        return self.body.get("code")

    @property
    def detail(self) -> str:
        return str(self.body.get("detail") or "")

    @property
    def hint(self) -> str:
        return str(self.body.get("hint") or "")


def command_path(name: str) -> Path:
    """The script of a pipeline command, next to this interpreter (bin/ or Scripts/)."""
    if not name.startswith(PREFIX) or not name[len(PREFIX):].replace("-", "").isalnum():
        raise ValueError(f"Not a pipeline command: {name!r}")
    suffix = ".exe" if sys.platform == "win32" else ""
    return Path(sys.executable).parent / f"{name}{suffix}"


def command_env(vault: Path) -> dict[str, str]:
    """The environment a command runs in: ours, pointed at the UI's vault."""
    return {**os.environ, "VAULT_PATH": str(vault), "PYTHONIOENCODING": "utf-8"}


def run_command(vault: Path, name: str, *args: str,
                timeout: float = TIMEOUT_SECONDS) -> CommandResult:
    """Run `name args…` against the vault, wait for it and return its answer."""
    script = command_path(name)
    try:
        done = subprocess.run(
            [str(script), *args], capture_output=True, text=True, encoding="utf-8",
            env=command_env(vault), cwd=vault, timeout=timeout,
        )
    except FileNotFoundError:
        return _made_up(127, f"The command {name} is not installed.",
                        "Run `uv sync` in 9-system/pipeline, then try again.")
    except subprocess.TimeoutExpired:
        return _made_up(124, f"{name} did not answer within {timeout:.0f} seconds.",
                        "Try again; if it keeps happening, run it in a terminal.")
    body = _last_json(done.stdout)
    if body is None:
        return _made_up(done.returncode or 1, f"{name} gave no answer.",
                        "Run it in a terminal to see what went wrong.")
    return CommandResult(done.returncode, body)


def _last_json(stdout: str) -> dict[str, Any] | None:
    for line in reversed(stdout.splitlines()):
        try:
            value = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict):
            return value
    return None


def _made_up(exit_code: int, detail: str, hint: str) -> CommandResult:
    return CommandResult(exit_code, {"ok": False, "code": None, "detail": detail,
                                     "hint": hint})
