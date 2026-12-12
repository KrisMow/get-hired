"""What every Harness adapter gives the run wrapper (ADR 0006): its command line and
its event stream as neutral events. The wrapper, run_limits and the run summary see
only these, never a Harness's own tool names.

The two agents, what each may run and where it hands JSON to a command, live here
too: every adapter builds its permissions from them.
"""

from __future__ import annotations

import json
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterator, Union

from jobpipe import layout

ALERTS = "alerts"
DRAFTS = "drafts"
# The only commands each agent may run: the ones that carry its judgement. Not the
# fixed commands (the wrapper runs them), the wrapper or the schedule: an agent never
# starts a run or changes it.
AGENT_COMMANDS = {ALERTS: ("add-sightings",), DRAFTS: ("draft-brief", "write-draft")}
# Where an agent writes the JSON it hands to a command (--input <file>): a Harness's
# command guard may refuse JSON inline in a command line. The only folder it may write.
AGENT_FOLDER = f"{layout.DATA}/agent"


@dataclass(frozen=True)
class CommandRun:
    """The agent ran one command line."""
    call_id: str
    command: str


@dataclass(frozen=True)
class FileWritten:
    """The agent wrote (or edited) a file. `content` tells two writes apart."""
    call_id: str
    path: str
    content: str = ""


@dataclass(frozen=True)
class OtherCall:
    """Any other tool call. `args` is its input, as the Harness gave it, in JSON."""
    call_id: str
    tool: str
    args: str = ""


Call = Union[CommandRun, FileWritten, OtherCall]


@dataclass(frozen=True)
class ToolResult:
    call_id: str
    body: dict[str, Any] | None  # the error-contract body, if the output held one


@dataclass(frozen=True)
class Usage:
    message_id: str
    tokens: int  # new tokens: cache reads are not counted
    # True when the Harness reports only the agent's whole spend so far (Codex, once,
    # when the agent ends) rather than one message's: it cannot be split by Posting.
    cumulative: bool = False


@dataclass(frozen=True)
class Final:
    text: str
    cost_usd: float  # 0 when the Harness reports no cost


Event = Union[CommandRun, FileWritten, OtherCall, ToolResult, Usage, Final]


class Harness(ABC):
    """One agent program the Candidate may have (Claude Code, Codex, Gemini CLI)."""

    name: str  # its value for `agent:` in 3-settings/run.md
    program: str  # what must be on PATH
    title: str  # its name for the Candidate
    # Whether its rule files deny reads by path to what layout.PRIVATE covers.
    enforces_privacy: bool
    # The model it runs when `models.<name>` in 3-settings/run.md sets none.
    default_model: str

    @abstractmethod
    def command(self, kind: str, model: str | None = None) -> list[str]:
        """The headless command line of that agent, on `model` (None: default_model):
        it may run only AGENT_COMMANDS[kind] and write only to AGENT_FOLDER. The prompt
        goes on stdin."""

    @abstractmethod
    def parse_line(self, line: str) -> Iterator[Event]:
        """One line of its stdout, as neutral events (none for a line that is not one)."""

    @abstractmethod
    def privacy_rules(self) -> dict[Path, str]:
        """Its own rule files (vault-relative path -> text), written from layout.PRIVATE."""

    def environment(self) -> dict[str, str]:
        """Variables its process needs, unless the environment already sets them."""
        return {}


def contract_body(content: Any) -> dict[str, Any] | None:
    """The last contract body (an object with `ok` or `next_step`) in a tool's output:
    a string, or a list of parts with `text`."""
    if isinstance(content, list):
        content = "\n".join(
            str(part.get("text", "")) for part in content if isinstance(part, dict)
        )
    if not isinstance(content, str):
        return None
    found: dict[str, Any] | None = None
    for candidate in [content, *content.splitlines()]:
        try:
            value = json.loads(candidate)
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict) and ("next_step" in value or "ok" in value):
            found = value
    return found


def json_object(line: str) -> dict[str, Any] | None:
    """A stream line as a JSON object; None for stray output."""
    try:
        event = json.loads(line)
    except json.JSONDecodeError:
        return None
    return event if isinstance(event, dict) else None
