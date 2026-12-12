"""Find the vault root: from the VAULT_PATH override, else relative to this file."""

from __future__ import annotations

import os
from pathlib import Path

# This file lives at <vault>/9-system/pipeline/src/jobpipe/vault.py
_VAULT_FROM_CODE = Path(__file__).resolve().parents[4]


def vault_root() -> Path:
    override = os.environ.get("VAULT_PATH")
    if override:
        return Path(override).expanduser().resolve()
    return _VAULT_FROM_CODE
