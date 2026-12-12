"""Codex: `codex exec --json`, the prompt on stdin.

Each stdout line is one JSON event. A `command_execution` item is a shell command:
`item.started` when it starts, `item.completed` with its output. A `file_change` item
is an apply_patch write, completed with its paths but not their content. Each
completed `agent_message` is the agent speaking; the last one is its final report.
`turn.completed` carries the tokens of the whole run so far, once, when the agent ends:
Codex reports no tokens per message and no cost.

Permissions, all on the command line so that they hold whatever the Candidate's own
Codex config says:
- a permissions profile (the sandbox of every command the agent runs, and of its
  writes): read the vault except what layout.PRIVATE covers, write only AGENT_FOLDER,
  no network;
- approval_policy "never": nothing outside the sandbox is ever approved.
The pipeline commands run outside the sandbox (they write notes and call the network)
through the allow rules in .codex/rules/jobpipe.rules. Codex loads a project's rules
only for a trusted project, so the run passes --trust (saved in the Candidate's
~/.codex/config.toml, as opening the vault in Codex once would). Rule files are
per project, not per run: both agents may run every agent command (the alert agent
could run jobpipe-write-draft), and only their prompts keep each to its own.

.codex/config.toml gives an interactive Codex session in the vault the same privacy
denials, with the usual workspace writes.
"""

from __future__ import annotations

import json
import shlex
from pathlib import Path
from typing import Any, Iterator

from jobpipe import layout
from jobpipe.harness.base import (
    AGENT_COMMANDS, AGENT_FOLDER, CommandRun, Event, FileWritten, Final, Harness,
    OtherCall, ToolResult, Usage, contract_body, json_object,
)

# Codex's fast everyday model: the agents follow a written procedure. `models.codex`
# in 3-settings/run.md replaces it.
MODEL = "gpt-6.2-sol"
CONFIG = Path(".codex") / "config.toml"
RULES = Path(".codex") / "rules" / "jobpipe.rules"
# The profile the run's agents get, and the one an interactive session gets.
RUN_PROFILE = "jobpipe-agent"
VAULT_PROFILE = "vault"
# Shells Codex wraps a command in: `/bin/bash -lc 'jobpipe-write-draft …'`.
_SHELLS = {"bash", "sh", "zsh", "pwsh", "powershell", "powershell.exe", "cmd", "cmd.exe"}
_SHELL_FLAGS = {"-c", "-lc", "-l", "-Command", "/c"}


class Codex(Harness):
    name = "codex"
    program = "codex"
    title = "Codex"
    enforces_privacy = True
    default_model = MODEL

    def command(self, kind: str, model: str | None = None) -> list[str]:
        # Both agents get the same command line: what each may run outside the sandbox
        # is in the rules file, which is per vault, not per agent.
        return [
            "codex", "exec", "--json", "--ephemeral", "--skip-git-repo-check", "--trust",
            "--model", model or self.default_model,
            "-c", 'approval_policy="never"',
            # A login shell would reset PATH, which holds the pipeline commands.
            "-c", "allow_login_shell=false",
            "-c", f"permissions.{RUN_PROFILE}={_inline(_run_profile())}",
            "-c", f'default_permissions="{RUN_PROFILE}"',
            "-",  # the prompt is on stdin
        ]

    def parse_line(self, line: str) -> Iterator[Event]:
        event = json_object(line)
        if event is None:
            return
        kind = event.get("type")
        raw_item = event.get("item")
        item: dict[str, Any] = raw_item if isinstance(raw_item, dict) else {}
        item_id = str(item.get("id", ""))
        item_type = item.get("type")
        if kind == "item.started" and item_type == "command_execution":
            yield CommandRun(item_id, unwrap_shell(str(item.get("command", ""))))
        elif kind == "item.started" and item_type == "mcp_tool_call":
            yield OtherCall(item_id, f"{item.get('server')}.{item.get('tool')}",
                            json.dumps(item.get("arguments"), sort_keys=True,
                                       ensure_ascii=False))
        elif kind == "item.completed" and item_type == "command_execution":
            yield ToolResult(item_id, contract_body(item.get("aggregated_output")))
        elif kind == "item.completed" and item_type == "mcp_tool_call":
            result = item.get("result")
            yield ToolResult(item_id, contract_body(
                result.get("content") if isinstance(result, dict) else None))
        elif kind == "item.completed" and item_type == "file_change":
            # Started and completed carry the same paths: the completed one is the write.
            changes = [change for change in item.get("changes") or []
                       if isinstance(change, dict)]
            for number, change in enumerate(changes):
                call_id = item_id if len(changes) == 1 else f"{item_id}:{number}"
                yield FileWritten(call_id, str(change.get("path", "")),
                                  str(change.get("kind", "")))
        elif kind == "item.completed" and item_type == "web_search":
            yield OtherCall(item_id, "web_search", json.dumps(
                {"query": item.get("query")}, ensure_ascii=False))
        elif kind == "item.completed" and item_type == "agent_message":
            # Each message replaces the last: the run keeps the final one.
            yield Final(str(item.get("text") or ""), 0.0)
        elif kind == "turn.completed":
            usage = event.get("usage")
            if isinstance(usage, dict):
                yield Usage("", _tokens(usage), cumulative=True)

    def privacy_rules(self) -> dict[Path, str]:
        lines = [
            "# Written from jobpipe.layout.PRIVATE by jobpipe/harness/codex.py: Codex",
            "# sessions in this vault may not read or write these paths.",
            f'default_permissions = "{VAULT_PROFILE}"',
            "",
            f"[permissions.{VAULT_PROFILE}]",
            'extends = ":workspace"',
            "",
            f'[permissions.{VAULT_PROFILE}.filesystem.":workspace_roots"]',
            *(f'"{pattern}" = "deny"' for pattern in _denied()),
        ]
        return {CONFIG: "\n".join(lines) + "\n", RULES: allow_rules()}


def allow_rules() -> str:
    """The pipeline commands the agents may run outside the sandbox."""
    names = sorted({name for names in AGENT_COMMANDS.values() for name in names})
    lines = [
        "# Written by jobpipe/harness/codex.py from AGENT_COMMANDS: the pipeline commands",
        "# the run's agents may run outside the sandbox (they write notes and call the",
        "# network). Every other command runs sandboxed: read-only, no network.",
        *(f'prefix_rule(pattern = ["jobpipe-{name}"], decision = "allow")' for name in names),
    ]
    return "\n".join(lines) + "\n"


def unwrap_shell(command: str) -> str:
    """The command line inside Codex's shell wrapper, or the command as it came."""
    try:
        argv = shlex.split(command)
    except ValueError:
        return command
    if len(argv) == 3 and Path(argv[0]).name in _SHELLS and argv[1] in _SHELL_FLAGS:
        return argv[2]
    return command


def _denied() -> list[str]:
    return [f"**/{pattern}" for pattern in layout.PRIVATE]


def _run_profile() -> dict[str, Any]:
    paths: dict[str, str] = {".": "read", AGENT_FOLDER: "write"}
    paths.update({pattern: "deny" for pattern in _denied()})
    return {"extends": ":read-only", "filesystem": {":workspace_roots": paths}}


def _inline(value: Any) -> str:
    """A value as a TOML inline value (what `codex -c key=value` parses)."""
    if isinstance(value, dict):
        return "{" + ", ".join(f"{json.dumps(key)}={_inline(item)}"
                               for key, item in value.items()) + "}"
    return json.dumps(value)


def _tokens(usage: dict[str, Any]) -> int:
    # Input tokens include the cached ones; like Claude Code's cache reads, they are
    # not counted. Output tokens include the reasoning.
    fresh = int(usage.get("input_tokens") or 0) - int(usage.get("cached_input_tokens") or 0)
    return max(fresh, 0) + int(usage.get("output_tokens") or 0)


ADAPTER = Codex()
