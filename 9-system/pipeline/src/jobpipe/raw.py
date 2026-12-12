"""Every raw input of a run, saved under 9-system/data/raw/YYYY-MM-DD/ for inspection or Replay."""

from __future__ import annotations

import hashlib
import json
import re
from datetime import date
from pathlib import Path
from typing import Any
from jobpipe import layout

RAW_DIR = f"{layout.DATA}/raw"


def save_raw(vault: Path, day: date, kind: str, name: str, content: Any) -> Path:
    folder = vault / RAW_DIR / day.isoformat() / kind
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{safe_name(name)}.json"
    path.write_text(
        json.dumps(content, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    return path


def safe_name(name: str) -> str:
    """A file name that is valid on Linux, Windows and macOS and still unique."""
    readable = re.sub(r"[^A-Za-z0-9._-]+", "-", name).strip("-.")[:60] or "item"
    digest = hashlib.sha256(name.encode("utf-8")).hexdigest()[:8]
    return f"{readable}-{digest}"
