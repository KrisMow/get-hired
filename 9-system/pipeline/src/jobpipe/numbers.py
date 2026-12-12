"""The one check for a number read from a note, a tool body or an API answer."""

from __future__ import annotations

from typing import Any, TypeGuard


def is_number(value: Any) -> TypeGuard[int | float]:
    """A real number: an int or a float, never a bool."""
    return isinstance(value, (int, float)) and not isinstance(value, bool)
