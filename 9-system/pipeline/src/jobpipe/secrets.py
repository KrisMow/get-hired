"""Secrets from the vault's .env file: read by scripts only, never printed.

Tools take no key as an argument. They call get_secret(), and the tool runner
redacts every .env value from stdout, stderr and the trace log.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any, TextIO

from dotenv import dotenv_values

from jobpipe.vault import vault_root

# Shorter values (flags such as "true" or "1") are settings, not secrets, and
# redacting them would mangle ordinary output.
MIN_SECRET_LENGTH = 6


@lru_cache(maxsize=None)
def _load(env_file: Path) -> dict[str, str]:
    if not env_file.is_file():
        return {}
    values = dotenv_values(env_file, encoding="utf-8")
    return {key: value for key, value in values.items() if value}


def env_values() -> dict[str, str]:
    return _load(vault_root() / ".env")


def get_secret(name: str) -> str | None:
    return env_values().get(name)


class Redactor:
    def __init__(self, values: dict[str, str]) -> None:
        # Each value is matched raw and as it appears inside a JSON string, so
        # quotes or backslashes in a secret cannot slip past the JSON body.
        pairs = {
            form: f"[REDACTED:{key}]"
            for key, value in values.items()
            if len(value) >= MIN_SECRET_LENGTH
            for form in (value, json.dumps(value, ensure_ascii=False)[1:-1])
        }
        # Longest first, so a secret containing another is replaced whole.
        self._pairs = sorted(pairs.items(), key=lambda pair: len(pair[0]), reverse=True)

    def __call__(self, text: str) -> str:
        for value, mask in self._pairs:
            text = text.replace(value, mask)
        return text


class RedactingStream:
    """Wraps a text stream (stderr) so nothing written to it leaks a secret."""

    def __init__(self, stream: TextIO, redact: Redactor) -> None:
        self._stream = stream
        self._redact = redact

    def write(self, text: str) -> int:
        return self._stream.write(self._redact(text))

    def flush(self) -> None:
        self._stream.flush()

    def __getattr__(self, name: str) -> Any:
        return getattr(self._stream, name)
