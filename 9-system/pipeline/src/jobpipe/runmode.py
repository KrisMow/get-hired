"""Run-wide switches the run wrapper sets and every tool can read.

Dry run: a live run with sending off (GLOSSARY). The wrapper passes it to the
agent and every tool it starts as JOBPIPE_DRY_RUN=1. A tool that would build a
Send pack for sending, or send anything, must check sending_off() first.

Kill switch: a file in the vault's gitignored data folder. While it exists the
wrapper stops any running agent at once and refuses to start a new run, and a
send tool must refuse with E606.
"""

from __future__ import annotations

import os
from pathlib import Path
from jobpipe import layout

DRY_RUN_ENV = "JOBPIPE_DRY_RUN"
KILL_SWITCH = f"{layout.DATA}/kill-switch"


def dry_run() -> bool:
    return os.environ.get(DRY_RUN_ENV, "").strip().lower() in {"1", "true", "yes", "on"}


def sending_off() -> bool:
    return dry_run()


def kill_switch_path(vault: Path) -> Path:
    return vault / KILL_SWITCH


def kill_switch_on(vault: Path) -> bool:
    return kill_switch_path(vault).exists()
