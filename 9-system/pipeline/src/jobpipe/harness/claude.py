"""Claude Code: `claude -p --output-format stream-json`.

Each stdout line is one JSON event: `assistant` messages hold the tool calls and the
message's token usage, `user` messages the tool results, `result` the final report
and its cost. The Bash tool runs commands; Write and Edit write files.

Permissions go on the command line (--allowedTools): headless Claude Code ignores a
vault's own allow rules until someone has trusted the folder interactively. Its deny
rules (.claude/settings.json, from layout.PRIVATE) still apply.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Iterator

from jobpipe import layout
from jobpipe.harness.base import (
    AGENT_COMMANDS, AGENT_FOLDER, CommandRun, Event, FileWritten, Final, Harness,
    OtherCall, ToolResult, Usage, contract_body, json_object,
)

# Sonnet (Claude Code's alias for its latest Sonnet): the agents follow a written
# procedure, which does not need the larger model's price. `models.claude` in
# 3-settings/run.md replaces it.
MODEL = "sonnet"
# The longest a command may run before Claude Code moves it to the background (its own
# default is 2 minutes).
BASH_TIMEOUT_MS = "600000"
SETTINGS = Path(".claude") / "settings.json"
_WRITE_TOOLS = ("Write", "Edit", "MultiEdit")
# Keys that describe a call without changing what it does.
_COSMETIC_KEYS = {"description"}


class ClaudeCode(Harness):
    name = "claude"
    program = "claude"
    title = "Claude Code"
    enforces_privacy = True
    default_model = MODEL

    def command(self, kind: str, model: str | None = None) -> list[str]:
        return ["claude", "-p", "--model", model or self.default_model,
                "--output-format", "stream-json", "--verbose",
                "--allowedTools", allowed_tools(kind)]

    def parse_line(self, line: str) -> Iterator[Event]:
        event = json_object(line)
        if event is None:
            return
        kind = event.get("type")
        raw_message = event.get("message")
        message: dict[str, Any] = raw_message if isinstance(raw_message, dict) else {}
        if kind == "assistant":
            for block in _blocks(message):
                if block.get("type") == "tool_use":
                    raw_input = block.get("input")
                    yield _call(str(block.get("id", "")), str(block.get("name", "")),
                                raw_input if isinstance(raw_input, dict) else {})
            # After the calls: a message's tokens count towards the Posting it acts on.
            usage = message.get("usage")
            if isinstance(usage, dict):
                yield Usage(str(message.get("id", "")), _tokens(usage))
        elif kind == "user":
            for block in _blocks(message):
                if block.get("type") == "tool_result":
                    yield ToolResult(str(block.get("tool_use_id", "")),
                                     contract_body(block.get("content")))
        elif kind == "result":
            cost = event.get("total_cost_usd")
            yield Final(str(event.get("result") or ""),
                        float(cost) if isinstance(cost, (int, float)) else 0.0)

    def privacy_rules(self) -> dict[Path, str]:
        deny = [f"{verb}(**/{pattern})" for pattern in layout.PRIVATE
                for verb in ("Read", "Edit")]
        return {SETTINGS: json.dumps({"permissions": {"deny": deny}}, indent=2) + "\n"}

    def environment(self) -> dict[str, str]:
        return {"BASH_DEFAULT_TIMEOUT_MS": BASH_TIMEOUT_MS,
                "BASH_MAX_TIMEOUT_MS": BASH_TIMEOUT_MS}


def allowed_tools(kind: str) -> str:
    return ",".join([
        *(f"Bash(jobpipe-{name}:*)" for name in AGENT_COMMANDS[kind]),
        # Edit rules are the ones Claude Code checks for the Write tool's paths.
        f"Edit(./{AGENT_FOLDER}/**)",
    ])


def _call(call_id: str, tool: str, tool_input: dict[str, Any]) -> Event:
    command = tool_input.get("command")
    if tool == "Bash" and isinstance(command, str):
        return CommandRun(call_id, command)
    path = tool_input.get("file_path")
    if tool in _WRITE_TOOLS and isinstance(path, str):
        rest = {key: value for key, value in tool_input.items() if key != "file_path"}
        return FileWritten(call_id, path, json.dumps(rest, sort_keys=True, ensure_ascii=False))
    meaningful = {key: value for key, value in tool_input.items() if key not in _COSMETIC_KEYS}
    return OtherCall(call_id, tool, json.dumps(meaningful, sort_keys=True, ensure_ascii=False))


def _tokens(usage: dict[str, Any]) -> int:
    # Cache reads re-send the same context on every turn at a tenth of the
    # price; counting them would spend the budget on the system prompt alone.
    keys = ("input_tokens", "output_tokens", "cache_creation_input_tokens")
    return sum(int(usage.get(key) or 0) for key in keys)


def _blocks(message: dict[str, Any]) -> list[dict[str, Any]]:
    content = message.get("content")
    if not isinstance(content, list):
        return []
    return [block for block in content if isinstance(block, dict)]


ADAPTER = ClaudeCode()
