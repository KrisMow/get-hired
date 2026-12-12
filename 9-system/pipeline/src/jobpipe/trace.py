"""One JSON line per tool call in <vault>/logs/trace-YYYY-MM-DD.jsonl.

Tools running at the same time (the wrapper's parallel fetches) append under the
vault's `trace` lock, so no two lines ever mix, on Windows too."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable
from jobpipe import layout
from jobpipe.locks import vault_lock

METHOD = "agentic"


def write_trace(
    vault: Path,
    *,
    run_id: str,
    posting_id: str | None,
    stage: str,
    tool: str,
    exit_code: int,
    code: str | None,
    attempt: int,
    duration_ms: int,
    cost_eur: float,
    redact: Callable[[str], str] = lambda text: text,
) -> None:
    now = datetime.now(timezone.utc)
    record = {
        "ts": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "run_id": run_id,
        "method": METHOD,
        "posting_id": posting_id,
        "stage": stage,
        "tool": tool,
        "exit": exit_code,
        "code": code,
        "attempt": attempt,
        "duration_ms": duration_ms,
        "cost_eur": cost_eur,
    }
    logs = vault / layout.LOGS
    logs.mkdir(parents=True, exist_ok=True)
    line = redact(json.dumps(record, ensure_ascii=False)) + "\n"
    path = logs / f"trace-{now:%Y-%m-%d}.jsonl"
    with vault_lock(vault, "trace"), path.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(line)
