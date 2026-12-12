"""The limits the wrapper enforces on one agent run attempt (error contract §5).

Budgets are kept per Posting: a call naming `--posting-id X` makes X the
current Posting, and every later call, token and second counts towards it
until another Posting is named. Work before the first Posting (sourcing, the
Triage sweep) counts towards the run itself, under the same call budget and its
own token budget, run_tokens: what the run's commands print grows with the
number of Postings, so with the number of Profiles, and the wrapper sizes it to
them. Only Postings have a time limit. What the tool bodies report spending
(`cost_eur`, the Jev calls) counts against one cost cap per attempt, max_cost_eur.

The wrapper, not the agent, owns retries: the agent must not repeat a call
whose body said anything but `continue`. Doing so is E804 (flagged, not
stopped); three identical calls in one run is a loop, E802 (stopped).
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field
from typing import Any

from jobpipe.harness import Call, CommandRun, FileWritten, ToolResult, Usage
from jobpipe.numbers import is_number

_POSTING_ARG = re.compile(r"--posting-id[= ]+[\"']?([^\s\"']+)")


# How long a timed-out Posting waits before a later attempt or run (error contract §5).
TIMEOUT_RETRY_AFTER = 600


@dataclass(frozen=True)
class Limits:
    max_calls: int = 25
    max_tokens: int = 60_000
    posting_seconds: float = 300.0
    repeats: int = 3
    max_cost_eur: float = 1.0  # what the tools may report spending (Jev calls) per attempt
    run_tokens: int | None = None  # the run's own token budget; max_tokens when None

    @property
    def run_token_limit(self) -> int:
        return self.max_tokens if self.run_tokens is None else self.run_tokens


@dataclass(frozen=True)
class Breach:
    code: str
    detail: str
    posting_id: str | None
    hint: str | None = None
    retry_after: int | None = None  # seconds, for a breach whose next_step is `wait`


@dataclass
class _Budget:
    calls: int = 0
    tokens: int = 0
    seconds: float = 0.0


@dataclass
class Watchdog:
    limits: Limits
    started: float
    flags: list[Breach] = field(default_factory=list)
    waits: list[dict[str, Any]] = field(default_factory=list)
    calls: int = 0
    tokens: int = 0
    tool_cost_eur: float = 0.0  # what the tool bodies reported spending
    _budgets: dict[str | None, _Budget] = field(default_factory=dict)
    _current: str | None = None
    _since: float = 0.0
    _seen: Counter[str] = field(default_factory=Counter)
    _outcome: dict[str, str] = field(default_factory=dict)
    _pending: dict[str, tuple[str, Call, str | None]] = field(default_factory=dict)
    _messages: set[str] = field(default_factory=set)

    def __post_init__(self) -> None:
        self._since = self.started

    @property
    def current_posting(self) -> str | None:
        return self._current

    def on_call(self, call: Call, now: float) -> Breach | None:
        posting = _posting_in(call)
        if posting is not None and posting != self._current:
            self._switch(posting, now)
        signature = _signature(call)
        self._pending[call.call_id] = (signature, call, self._current)
        self.calls += 1

        told = self._outcome.get(signature)
        if told is not None and told != "continue":
            self.flags.append(Breach(
                "E804",
                f"The agent repeated {_describe(call)} after its body said next_step "
                f"'{told}'.",
                self._current,
                hint="Fix the daily run prompt: the agent must follow next_step and "
                     "leave retries to the wrapper.",
            ))

        self._seen[signature] += 1
        if self._seen[signature] >= self.limits.repeats:
            return Breach(
                "E802",
                f"Loop: {_describe(call)} was called {self._seen[signature]} times "
                f"(limit {self.limits.repeats}).",
                self._current,
                hint="Look at the trace for this Posting; the agent is stuck.",
            )
        budget = self._budget()
        budget.calls += 1
        if budget.calls > self.limits.max_calls:
            return Breach(
                "E801",
                f"Tool call budget used up for {self._scope()}: more than "
                f"{self.limits.max_calls} calls.",
                self._current,
                hint="Look at the prompt and context size, or split the task.",
            )
        return None

    def on_result(self, result: ToolResult) -> Breach | None:
        pending = self._pending.pop(result.call_id, None)
        if pending is None or result.body is None:
            return None
        signature, call, posting = pending
        body = result.body
        step = "continue" if body.get("ok") is True else str(body.get("next_step", "continue"))
        self._outcome[signature] = step
        if step == "wait":
            self.waits.append({
                "call": _describe(call), "code": body.get("code"),
                "posting_id": body.get("posting_id") or posting,
                # Only a command line can be run again by the wrapper itself.
                **({"command": call.command} if isinstance(call, CommandRun) else {}),
            })
        cost = body.get("cost_eur")
        if is_number(cost) and cost > 0:
            self.tool_cost_eur += cost
        if self.tool_cost_eur > self.limits.max_cost_eur:
            return Breach(
                "E801",
                f"Cost budget used up: the tools report a cost of €{self.tool_cost_eur:g} "
                f"(limit €{self.limits.max_cost_eur:g}).",
                self._current,
                hint="Look at what the paid calls (Jev) were asked, or raise --max-cost-eur.",
            )
        return None

    def on_usage(self, usage: Usage) -> Breach | None:
        if usage.cumulative:
            return self._on_total(usage.tokens)
        if usage.message_id and usage.message_id in self._messages:
            return None  # one message streamed as several events reports usage once
        self._messages.add(usage.message_id)
        self.tokens += usage.tokens
        budget = self._budget()
        budget.tokens += usage.tokens
        limit = self.limits.max_tokens if self._current else self.limits.run_token_limit
        if budget.tokens > limit:
            return Breach(
                "E801",
                f"Token budget used up for {self._scope()}: {budget.tokens} tokens "
                f"(limit {limit}).",
                self._current,
                hint="Look at the prompt and context size, or split the task.",
            )
        return None

    def _on_total(self, total: int) -> Breach | None:
        """The agent's whole spend, known only as a total: held against the sum of the
        budgets it had, the run's own and one per Posting it worked on."""
        self.tokens = max(self.tokens, total)
        postings = sum(1 for posting in self._budgets if posting is not None)
        limit = self.limits.run_token_limit + self.limits.max_tokens * postings
        if self.tokens > limit:
            return Breach(
                "E801",
                f"Token budget used up for the whole agent: {self.tokens} tokens (limit "
                f"{limit}: the run's own and {postings} Posting(s)). This agent reports "
                "its tokens only when it ends.",
                None,
                hint="Look at the prompt and context size, or split the task.",
            )
        return None

    def on_tick(self, now: float) -> Breach | None:
        if self._current is None:
            return None
        spent = self._budget().seconds + (now - self._since)
        if spent > self.limits.posting_seconds:
            return Breach(
                "E803",
                f"Time limit for Posting {self._current} exceeded: {spent:.1f}s "
                f"(limit {self.limits.posting_seconds:g}s).",
                self._current,
                hint="The wrapper retries the run later; a second timeout needs a look.",
                retry_after=TIMEOUT_RETRY_AFTER,
            )
        return None

    def _switch(self, posting: str, now: float) -> None:
        self._budget().seconds += now - self._since
        self._current = posting
        self._since = now

    def _budget(self) -> _Budget:
        return self._budgets.setdefault(self._current, _Budget())

    def _scope(self) -> str:
        return f"Posting {self._current}" if self._current else "the run"


def _posting_in(call: Call) -> str | None:
    match = _POSTING_ARG.search(_text(call))
    return match.group(1) if match else None


def _text(call: Call) -> str:
    if isinstance(call, CommandRun):
        return call.command
    if isinstance(call, FileWritten):
        return call.path
    return call.args


def _signature(call: Call) -> str:
    if isinstance(call, CommandRun):
        return "run " + call.command
    if isinstance(call, FileWritten):
        return f"write {call.path} {call.content}"
    return f"{call.tool} {call.args}"


def _describe(call: Call) -> str:
    if isinstance(call, CommandRun):
        return f"`{call.command[:200]}`"
    if isinstance(call, FileWritten):
        return f"the same write to {call.path}"
    return f"the same {call.tool} call"
