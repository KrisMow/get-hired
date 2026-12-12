"""Gemini CLI: `gemini --output-format stream-json`, the prompt on stdin.

Each stdout line is one JSON event. `tool_use` is a tool call (`run_shell_command`
runs a command, `write_file` and `replace` write a file), `tool_result` its output.
The agent's text comes as `message` deltas: the final report is the text after its
last tool call. `result` ends the run with the tokens of the whole run, once: Gemini
CLI reports no tokens per message and no cost.

Permissions, per agent, in a policy file passed with --policy: it takes the place of
the Candidate's own ~/.gemini/policies for the run, and Gemini CLI does not load a
workspace's .gemini/policies (disabled in 0.73). It denies every tool, then allows
reading, the agent's own commands and writes to AGENT_FOLDER, and above both denies
any file tool a path layout.PRIVATE covers. Headless, a call no rule allows is refused.

.geminiignore denies the same paths to read_file (on the resolved path too) and keeps
them out of glob, grep and list, in the run and in interactive sessions.
.gemini/settings.json keeps it respected, keeps Gemini CLI from loading the vault's
.env and lets a pipeline command run 10 minutes without output.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Iterator

from jobpipe import layout
from jobpipe.harness.base import (
    AGENT_COMMANDS, AGENT_FOLDER, ALERTS, DRAFTS, CommandRun, Event, FileWritten, Final,
    Harness, OtherCall, ToolResult, Usage, contract_body, json_object,
)

# Gemini CLI's alias for its latest Flash: the agents follow a written procedure.
# `models.gemini` in 3-settings/run.md replaces it.
MODEL = "flash"
IGNORE = Path(".geminiignore")
SETTINGS = Path(".gemini") / "settings.json"
# Not .gemini/policies/: should Gemini CLI load workspace policies again, these would
# then bind interactive sessions too.
POLICIES = Path(".gemini") / "run-policies"
# The pipeline commands print only when done (write-draft runs the QA checks).
SHELL_INACTIVITY_SECONDS = 600
_WRITE_TOOLS = ("write_file", "replace")
# What an agent may read with: everything else (grep_search, read_many_files, the
# web, MCP tools) is refused.
_READ_TOOLS = ("read_file", "list_directory", "glob")
# Every tool that takes a path: none may name a private one.
_FILE_TOOLS = ("read_file", "read_many_files", "list_directory", "glob", "grep_search",
               "write_file", "replace")
_COSMETIC_KEYS = {"description"}
# Patterns in the policy engine's JSON of the arguments. Gemini CLI refuses a pattern
# with a quantified group (its ReDoS guard), so they use character classes only.
# A path separator: `/`, or a Windows `\` (written `\\` in JSON).
_SEP = r"[/\\]+"
# Where a path starts or a folder ends: a separator or the string's opening quote.
_START = r'[/\\"]'
# A `.` or `..` segment: refused, so that the patterns below see the real path.
_DOT_SEGMENT = r'(?:[/\\"]\.\.|[/\\]\.)[/\\"]'


class GeminiCli(Harness):
    name = "gemini"
    program = "gemini"
    title = "Gemini CLI"
    enforces_privacy = True
    default_model = MODEL

    def __init__(self) -> None:
        self._text: list[str] = []  # the agent's text since its last tool call

    def command(self, kind: str, model: str | None = None) -> list[str]:
        return [
            "gemini", "--output-format", "stream-json", "--model", model or self.default_model,
            # A headless run refuses an untrusted folder; this trusts the vault for
            # the run only.
            "--skip-trust",
            "--approval-mode", "default",
            "--policy", policy_path(kind).as_posix(),
        ]

    def parse_line(self, line: str) -> Iterator[Event]:
        event = json_object(line)
        if event is None:
            return
        kind = event.get("type")
        if kind == "init":
            self._text = []
        elif kind == "message" and event.get("role") == "assistant":
            self._text.append(str(event.get("content") or ""))
        elif kind == "tool_use":
            self._text = []
            raw = event.get("parameters")
            yield _call(str(event.get("tool_id", "")), str(event.get("tool_name", "")),
                        raw if isinstance(raw, dict) else {})
        elif kind == "tool_result":
            output = event.get("output")
            error = event.get("error")
            if output is None and isinstance(error, dict):
                output = error.get("message")
            yield ToolResult(str(event.get("tool_id", "")), contract_body(output))
        elif kind == "result":
            stats = event.get("stats")
            if isinstance(stats, dict):
                yield Usage("", _tokens(stats), cumulative=True)
            yield Final("".join(self._text), 0.0)
            self._text = []

    def privacy_rules(self) -> dict[Path, str]:
        return {
            IGNORE: ignore_file(),
            SETTINGS: settings_file(),
            **{policy_path(kind): policy_file(kind) for kind in (ALERTS, DRAFTS)},
        }


def policy_path(kind: str) -> Path:
    return POLICIES / f"{kind}.toml"


def ignore_file() -> str:
    lines = [
        "# Written from jobpipe.layout.PRIVATE by jobpipe/harness/gemini.py: Gemini CLI",
        "# does not read these, and leaves them out of glob, grep and folder lists.",
        *(f"**/{pattern}" for pattern in layout.PRIVATE),
    ]
    return "\n".join(lines) + "\n"


def settings_file() -> str:
    settings = {
        # .geminiignore is what keeps read_file off the private files.
        "context": {"fileFiltering": {"respectGeminiIgnore": True}},
        # Not the vault's .env: it holds the Candidate's keys.
        "advanced": {"ignoreLocalEnv": True},
        "tools": {"shell": {"inactivityTimeout": SHELL_INACTIVITY_SECONDS}},
    }
    return json.dumps(settings, indent=2) + "\n"


def policy_file(kind: str) -> str:
    """The rules of one agent's run, highest priority first."""
    commands = [f"jobpipe-{name}" for name in AGENT_COMMANDS[kind]]
    lines = [
        f"# Written by jobpipe/harness/gemini.py: what the {kind} agent may do in a run",
        "# (passed with --policy). Highest priority wins; headless, a call no rule allows",
        "# is refused.",
        "",
    ]
    for pattern in layout.PRIVATE:
        lines += _rule(_FILE_TOOLS, "deny", 999, args=private_pattern(pattern),
                       message="Private to the Candidate: never read or write it.")
    lines += _rule(_FILE_TOOLS, "deny", 999, args=_DOT_SEGMENT,
                   message="Give the path without . or .. in it.")
    lines += _rule(("run_shell_command",), "allow", 900, prefix=commands)
    lines += _rule(("write_file",), "allow", 900, args=agent_folder_pattern())
    lines += _rule(_READ_TOOLS, "allow", 900)
    lines += _rule(("*",), "deny", 800,
                   message=f"Not for this agent: run {', '.join(commands)} and write "
                           f"to {AGENT_FOLDER}/.")
    return "\n".join(lines)


def private_pattern(glob: str) -> str:
    """RE2 for a path argument (any key) that a PRIVATE glob covers, at any depth."""
    parts = re.split(r"(\*\*|\*)", glob.removesuffix("/**"))
    body = "".join('[^"]*' if part == "**" else r'[^"/\\]*' if part == "*"
                   else _SEP.join(re.escape(piece) for piece in part.split("/"))
                   for part in parts)
    # A folder's glob also covers the folder and all below; a file's ends the string.
    end = _START if glob.endswith("/**") else '"'
    return f"(?i){_START}{body}{end}"


def agent_folder_pattern() -> str:
    """RE2 for a write_file path that is a file right in AGENT_FOLDER (no `..`: the
    rule above refuses it)."""
    folder = _SEP.join(re.escape(part) for part in AGENT_FOLDER.split("/"))
    return rf'\x00"file_path":(?:"|"[^"]*[/\\]){folder}{_SEP}[^"/\\]+"'


def _rule(tools: tuple[str, ...], decision: str, priority: int, *, args: str = "",
          prefix: list[str] | None = None, message: str = "") -> list[str]:
    lines = ["[[rule]]", f"toolName = {_toml_list(tools)}"]
    if prefix:
        lines.append(f"commandPrefix = {_toml_list(prefix)}")
    if args:
        lines.append(f"argsPattern = '{args}'")
    lines += [f'decision = "{decision}"', f"priority = {priority}"]
    if message:
        lines.append(f"denyMessage = {json.dumps(message)}")
    return [*lines, ""]


def _toml_list(values: tuple[str, ...] | list[str]) -> str:
    if len(values) == 1:
        return json.dumps(values[0])
    return "[" + ", ".join(json.dumps(value) for value in values) + "]"


def _call(call_id: str, tool: str, args: dict[str, Any]) -> Event:
    command = args.get("command")
    if tool == "run_shell_command" and isinstance(command, str):
        return CommandRun(call_id, command)
    path = args.get("file_path")
    if tool in _WRITE_TOOLS and isinstance(path, str):
        rest = {key: value for key, value in args.items() if key != "file_path"}
        return FileWritten(call_id, path, json.dumps(rest, sort_keys=True, ensure_ascii=False))
    meaningful = {key: value for key, value in args.items() if key not in _COSMETIC_KEYS}
    return OtherCall(call_id, tool, json.dumps(meaningful, sort_keys=True, ensure_ascii=False))


def _tokens(stats: dict[str, Any]) -> int:
    # The total holds the prompt (cached part included), the output, the thoughts and
    # the tool prompts; like Claude Code's cache reads, the cached part is not counted.
    return max(int(stats.get("total_tokens") or 0) - int(stats.get("cached") or 0), 0)


ADAPTER = GeminiCli()
