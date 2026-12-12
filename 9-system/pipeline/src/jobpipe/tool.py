"""Run a pipeline tool under the error contract.

A tool is a function that takes parsed arguments and returns a Success, or raises
ToolError. The runner turns that into the exit code, the JSON body on stdout and
one trace line. Run, attempt and retry limits come from the pipeline through
JOBPIPE_RUN_ID, JOBPIPE_ATTEMPT and JOBPIPE_MAX_ATTEMPTS.

Anything that goes wrong outside a ToolError, including the runner's own setup
and the trace log, becomes E001 (exit 1) with a full error body.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import traceback
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable, Literal

from jobpipe.errors import ERROR_TYPE_BASE, OK, ToolError
from jobpipe.secrets import RedactingStream, Redactor, env_values
from jobpipe.trace import write_trace
from jobpipe.vault import vault_root

Stage = Literal[
    "sourcing", "normalise", "dedup", "enrich", "score",
    "draft", "draft_qa", "send", "track", "agent",
]


@dataclass
class Success:
    data: Any
    checks: list[str]  # names of the output checks the tool ran and passed
    cost_eur: float = 0.0
    posting_id: str | None = None


class _ArgumentParser(argparse.ArgumentParser):
    def error(self, message: str) -> None:  # type: ignore[override]
        raise ToolError(
            "E002", message, hint=f"Fix the arguments. Usage: {self.format_usage().strip()}"
        )


def argument_parser(prog: str, description: str | None = None) -> argparse.ArgumentParser:
    """An ArgumentParser whose errors follow the contract instead of printing usage."""
    return _ArgumentParser(prog=prog, description=description)


@dataclass
class _Call:
    """What one tool call reports, in its body and its trace line."""

    run_id: str
    attempt: int
    max_attempts: int
    posting_id: str | None = None
    cost_eur: float = 0.0


@dataclass
class Tool:
    name: str
    stage: Stage
    parser: argparse.ArgumentParser
    handler: Callable[[argparse.Namespace], Success]

    def main(self, argv: list[str] | None = None) -> int:
        started = time.monotonic()
        _use_utf8_lf()
        call = _Call(
            run_id=os.environ.get("JOBPIPE_RUN_ID") or _adhoc_run_id(),
            attempt=_env_int("JOBPIPE_ATTEMPT", 1),
            max_attempts=_env_int("JOBPIPE_MAX_ATTEMPTS", 1),
        )
        redact: Callable[[str], str] = lambda text: text
        try:
            vault = vault_root()
            redact = Redactor(env_values())
            sys.stderr = RedactingStream(sys.stderr, redact)
            exit_code, code, body = self._run(argv, call)
            write_trace(
                vault, run_id=call.run_id, posting_id=call.posting_id,
                stage=self.stage, tool=self.name, exit_code=exit_code, code=code,
                attempt=call.attempt,
                duration_ms=int((time.monotonic() - started) * 1000),
                cost_eur=call.cost_eur, redact=redact,
            )
        except Exception as crash:  # noqa: BLE001 - the contract demands a body
            exit_code, code, body = self._crash(crash, call)
        sys.stdout.write(redact(json.dumps(body, ensure_ascii=False)) + "\n")
        return exit_code

    def _run(
        self, argv: list[str] | None, call: _Call
    ) -> tuple[int, str | None, dict[str, Any]]:
        try:
            args = self.parser.parse_args(argv)
            call.posting_id = getattr(args, "posting_id", None)
            result = self.handler(args)
            call.posting_id = result.posting_id or call.posting_id
            call.cost_eur = result.cost_eur
            if not result.checks:
                raise RuntimeError(f"{self.name} returned success without output checks")
        except ToolError as error:
            call.posting_id = error.posting_id or call.posting_id
            call.cost_eur = error.cost_eur
            call.attempt = error.attempt or call.attempt
            call.max_attempts = error.max_attempts or call.max_attempts
            return error.error.exit_code, error.error.code, self._error_body(error, call)
        except Exception as crash:  # noqa: BLE001
            return self._crash(crash, call)
        body = {"ok": True, "data": result.data, "checks": result.checks,
                "cost_eur": result.cost_eur}
        return OK, None, body

    def _crash(self, crash: Exception, call: _Call) -> tuple[int, str, dict[str, Any]]:
        traceback.print_exception(crash, file=sys.stderr)
        bug = ToolError(
            "E001", f"{type(crash).__name__}: {crash}",
            hint="This is a bug in the tool; do not retry. Report it.",
        )
        return bug.error.exit_code, bug.error.code, self._error_body(bug, call)

    def _error_body(self, error: ToolError, call: _Call) -> dict[str, Any]:
        body = {
            "type": ERROR_TYPE_BASE + error.error.code,
            "title": error.error.title,
            "status": error.error.status,
            "detail": error.detail,
            "instance": _instance(call.run_id, call.posting_id, self.name),
            "code": error.error.code,
            "stage": self.stage,
            "param": error.param,
            "next_step": error.error.next_step,
            "hint": error.hint,
            "retry_after": error.retry_after,
            "attempt": call.attempt,
            "max_attempts": call.max_attempts,
            "run_id": call.run_id,
            "posting_id": call.posting_id,
            "cost_eur": call.cost_eur,
        }
        if error.data is not None:
            body["data"] = error.data
        return body


def _use_utf8_lf() -> None:
    # UTF-8 and LF on every OS (Windows consoles default to cp1252 and CRLF).
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8", newline="\n")


def _instance(run_id: str, posting_id: str | None, tool: str) -> str:
    if posting_id:
        return f"run/{run_id}/posting/{posting_id}"
    return f"run/{run_id}/tool/{tool}"


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except ValueError:
        return default


def _adhoc_run_id() -> str:
    return "adhoc-" + datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")
