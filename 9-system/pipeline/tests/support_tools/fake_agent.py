"""A fake headless agent: replays a recorded script as Claude Code stream-json events.

Usage: fake_agent.py <script.json> [agent arguments, logged]

The script holds one entry per run attempt (picked by JOBPIPE_ATTEMPT; the last
entry is reused for later attempts):

  {"attempts": [{
      "steps": [{"tool": "Bash", "input": {...}, "tokens": 1000,
                 "result": {...tool body...} | "result_text": "...",
                 "sleep": 0.0, "repeat": 1}],
      "summary": {...} | "final_text": "...",
      "cost_usd": 0.01
  }]}

A script may instead hold one such script per agent, by the JOBPIPE_AGENT the
wrapper sets: {"agents": {"alerts": {"attempts": [...]}, "drafts": {...}}}.

With FAKE_AGENT_FORMAT=codex the same script is played as `codex exec --json` events:
a Bash step is a command_execution item (in Codex's shell wrapper), a Write or Edit a
file_change, and the tokens of every step are reported once, as a total, when the
turn completes.

With FAKE_AGENT_FORMAT=gemini it is played as Gemini CLI's stream-json: a tool_use and
a tool_result per step (Bash as run_shell_command, Write as write_file), the final
report as assistant message deltas, and the tokens once, in the closing `result`.

`{n}` in a repeated step's input is replaced by the repetition number. A step
without "tool" only sleeps. If FAKE_AGENT_LOG names a file, the fake appends one
JSON line per event it reached (start, step, end), so tests can see what it did
and what it was given (prompt and run settings).
"""

from __future__ import annotations

import json
import os
import shlex
import sys
import time
from typing import Any

PASSED_ENV = ("JOBPIPE_AGENT", "JOBPIPE_RUN_ID", "JOBPIPE_ATTEMPT", "JOBPIPE_MAX_ATTEMPTS",
              "JOBPIPE_DRY_RUN", "VAULT_PATH", "PATH", "BASH_DEFAULT_TIMEOUT_MS")

FORMAT = os.environ.get("FAKE_AGENT_FORMAT", "claude")
CODEX = FORMAT == "codex"
GEMINI = FORMAT == "gemini"


def log(event: dict[str, Any]) -> None:
    path = os.environ.get("FAKE_AGENT_LOG")
    if path:
        with open(path, "a", encoding="utf-8") as handle:
            handle.write(json.dumps(event) + "\n")


def emit(event: dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(event) + "\n")
    sys.stdout.flush()


def main() -> None:
    with open(sys.argv[1], encoding="utf-8") as handle:
        script = json.load(handle)
    if "agents" in script:
        script = script["agents"][os.environ.get("JOBPIPE_AGENT", "drafts")]
    attempt = int(os.environ.get("JOBPIPE_ATTEMPT", "1"))
    plan = script["attempts"][min(attempt, len(script["attempts"])) - 1]
    prompt = sys.stdin.read()
    log({"event": "start", "agent": os.environ.get("JOBPIPE_AGENT"), "attempt": attempt, "prompt": prompt, "argv": sys.argv[2:],
         "env": {key: os.environ.get(key) for key in PASSED_ENV}})
    emit_begin()

    number = 0
    for step in plan.get("steps", []):
        for n in range(1, step.get("repeat", 1) + 1):
            number += 1
            run_step(step, number, n)

    if "summary" in plan:
        final = "Run finished.\n\n```json\n" + json.dumps(plan["summary"]) + "\n```\n"
    else:
        final = plan.get("final_text", "")
    (codex_end if CODEX else gemini_end if GEMINI else claude_end)(final, plan)
    log({"event": "end"})


def run_step(step: dict[str, Any], number: int, n: int) -> None:
    (codex_step if CODEX else gemini_step if GEMINI else claude_step)(step, number, n)
    log({"event": "step", "number": number})


def emit_begin() -> None:
    if CODEX:
        emit({"type": "thread.started", "thread_id": "fake"})
        emit({"type": "turn.started"})
    elif GEMINI:
        emit({"type": "init", "session_id": "fake", "model": "fake-flash"})
    else:
        emit({"type": "system", "subtype": "init", "session_id": "fake"})


def claude_end(final: str, plan: dict[str, Any]) -> None:
    emit({"type": "result", "subtype": "success", "is_error": False,
          "result": final, "total_cost_usd": plan.get("cost_usd", 0.0)})


def claude_step(step: dict[str, Any], number: int, n: int) -> None:
    if "tool" in step:
        tool_id = f"toolu_{number}"
        tool_input = json.loads(json.dumps(step.get("input", {})).replace("{n}", str(n)))
        tokens = step.get("tokens", 100)
        emit({"type": "assistant", "message": {
            "id": f"msg_{number}", "role": "assistant",
            "content": [{"type": "tool_use", "id": tool_id, "name": step["tool"],
                         "input": tool_input}],
            "usage": {"input_tokens": tokens // 2, "output_tokens": tokens - tokens // 2,
                      "cache_read_input_tokens": 50000},
        }})
    time.sleep(step.get("sleep", 0))
    if "tool" in step:
        if "result" in step:
            content = json.dumps(step["result"])
        else:
            content = step.get("result_text", "")
        emit({"type": "user", "message": {"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": tool_id, "content": content,
             "is_error": "result" in step and step["result"].get("ok") is not True},
        ]}})


_codex_tokens = 0


def codex_step(step: dict[str, Any], number: int, n: int) -> None:
    global _codex_tokens  # noqa: PLW0603
    item_id = f"item_{number}"
    tool_input = json.loads(json.dumps(step.get("input", {})).replace("{n}", str(n)))
    if "tool" in step:
        _codex_tokens += step.get("tokens", 100)
    if step.get("tool") == "Bash":
        command = "/bin/bash -c " + shlex.quote(tool_input["command"])
        emit({"type": "item.started", "item": {
            "id": item_id, "type": "command_execution", "command": command,
            "aggregated_output": "", "exit_code": None, "status": "in_progress"}})
    time.sleep(step.get("sleep", 0))
    if step.get("tool") == "Bash":
        output = (json.dumps(step["result"]) if "result" in step
                  else step.get("result_text", ""))
        failed = "result" in step and step["result"].get("ok") is not True
        emit({"type": "item.completed", "item": {
            "id": item_id, "type": "command_execution", "command": command,
            "aggregated_output": output, "exit_code": 1 if failed else 0,
            "status": "failed" if failed else "completed"}})
    elif step.get("tool") in ("Write", "Edit"):
        emit({"type": "item.completed", "item": {
            "id": item_id, "type": "file_change", "status": "completed",
            "changes": [{"path": tool_input["file_path"], "kind": "add"}]}})
    elif "tool" in step:
        emit({"type": "item.completed", "item": {
            "id": item_id, "type": "mcp_tool_call", "server": "fake", "tool": step["tool"],
            "arguments": tool_input, "result": None, "error": None, "status": "completed"}})


def codex_end(final: str, plan: dict[str, Any]) -> None:
    emit({"type": "item.completed", "item": {
        "id": "item_final", "type": "agent_message", "text": final}})
    emit({"type": "turn.completed", "usage": {
        "input_tokens": _codex_tokens // 2 + 50000, "cached_input_tokens": 50000,
        "cache_write_input_tokens": 0, "output_tokens": _codex_tokens - _codex_tokens // 2,
        "reasoning_output_tokens": 0}})


_gemini_tokens = 0
_GEMINI_TOOLS = {"Bash": "run_shell_command", "Write": "write_file", "Edit": "replace"}


def gemini_step(step: dict[str, Any], number: int, n: int) -> None:
    global _gemini_tokens  # noqa: PLW0603
    tool_id = f"{step.get('tool', '').lower()}_{number}"
    tool_input = json.loads(json.dumps(step.get("input", {})).replace("{n}", str(n)))
    if "tool" in step:
        _gemini_tokens += step.get("tokens", 100)
        emit({"type": "tool_use", "tool_name": _GEMINI_TOOLS.get(step["tool"], step["tool"]),
              "tool_id": tool_id, "parameters": tool_input})
    time.sleep(step.get("sleep", 0))
    if "tool" in step:
        output = (json.dumps(step["result"]) if "result" in step
                  else step.get("result_text", ""))
        emit({"type": "tool_result", "tool_id": tool_id, "status": "success",
              "output": output})


def gemini_end(final: str, plan: dict[str, Any]) -> None:
    for start in range(0, len(final), 40):
        emit({"type": "message", "role": "assistant", "content": final[start:start + 40],
              "delta": True})
    emit({"type": "result", "status": "success", "stats": {
        "total_tokens": _gemini_tokens + 50000, "input_tokens": _gemini_tokens // 2 + 50000,
        "output_tokens": _gemini_tokens - _gemini_tokens // 2, "cached": 50000,
        "input": _gemini_tokens // 2, "duration_ms": 10, "tool_calls": 0, "models": {}}})


if __name__ == "__main__":
    main()
