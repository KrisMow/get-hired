"""The Harnesses the vault can run with, one adapter module each (ADR 0006).

`agent:` in 3-settings/run.md names the Harness; when it is missing, the run uses the
only supported Harness whose program is on PATH. `models.<name>` there sets the model
each one runs (its adapter's default_model when left out). None or several: E004. A Harness
that cannot deny reads by path to the private files does not start unless
`agent_privacy: unenforced` is set (E004).

JOBPIPE_AGENT_CMD (a JSON list or a shell-style string) replaces the command line
only: the chosen adapter still reads the stream.
"""

from __future__ import annotations

import json
import os
import shlex
import shutil
from typing import Callable

from jobpipe.errors import ToolError
from jobpipe.harness import claude, codex, gemini
from jobpipe.harness.base import (
    AGENT_COMMANDS, AGENT_FOLDER, ALERTS, DRAFTS, Call, CommandRun, Event, FileWritten,
    Final, Harness, OtherCall, ToolResult, Usage,
)

__all__ = [
    "AGENT_COMMANDS", "AGENT_FOLDER", "ALERTS", "DRAFTS", "Call", "CommandRun", "Event",
    "FileWritten", "Final", "Harness", "HARNESSES", "OtherCall", "ToolResult", "Usage",
    "PRIVACY_CHOICES", "UNENFORCED", "agent_command", "choose", "supported",
]

# Every supported Harness, by its `agent:` value.
HARNESSES: dict[str, Harness] = {adapter.name: adapter for adapter in (claude.ADAPTER, codex.ADAPTER,
                                                                   gemini.ADAPTER)}
UNENFORCED = "unenforced"
PRIVACY_CHOICES = ("enforced", UNENFORCED)
AGENT_CMD_ENV = "JOBPIPE_AGENT_CMD"


def supported() -> str:
    """The supported Harnesses, for a hint: `Claude Code (claude)`."""
    return ", ".join(f"{adapter.title} ({adapter.name})" for adapter in HARNESSES.values())


def choose(agent: str | None, agent_privacy: str | None,
           which: Callable[[str], str | None] = shutil.which) -> Harness:
    """The Harness the run starts, from `agent:` and `agent_privacy:` (E004)."""
    if agent is not None:
        harness = HARNESSES[agent]  # the settings loader checked the name
    else:
        found = [adapter for adapter in HARNESSES.values() if which(adapter.program)]
        if len(found) != 1:
            names = ", ".join(adapter.name for adapter in found)
            raise ToolError(
                "E004",
                (f"Several agent programs are on PATH ({names}) and 3-settings/run.md "
                 "does not say which one to use." if found else
                 "No supported agent program is on PATH, so no agent could start."),
                param="agent",
                hint=f"Install one of {supported()}, or set `agent:` in 3-settings/run.md "
                     "to the one to use.",
            )
        [harness] = found
    if not harness.enforces_privacy and agent_privacy != UNENFORCED:
        raise ToolError(
            "E004",
            f"{harness.title} cannot deny an agent's reads of the private files (the "
            "identity note, CV sources, Send packs, .env), so it was not started.",
            param="agent_privacy",
            hint=f"Use a Harness that enforces them ({_enforcing()}), or accept the risk "
                 "in writing: `agent_privacy: unenforced` in 3-settings/run.md.",
        )
    return harness


def agent_command(harness: Harness, kind: str, model: str | None = None) -> list[str]:
    """The agent's command line: JOBPIPE_AGENT_CMD, or the Harness's own on `model`."""
    configured = os.environ.get(AGENT_CMD_ENV, "").strip()
    if not configured:
        return harness.command(kind, model)
    if configured.startswith("["):
        command = json.loads(configured)
        if isinstance(command, list) and all(isinstance(part, str) for part in command):
            return command
        raise ToolError("E002", f"{AGENT_CMD_ENV} must be a JSON list of strings.")
    return shlex.split(configured, posix=os.name != "nt")


def _enforcing() -> str:
    return ", ".join(adapter.title for adapter in HARNESSES.values()
                     if adapter.enforces_privacy)
