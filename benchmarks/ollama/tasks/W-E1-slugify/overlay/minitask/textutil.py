"""Small text helpers."""

from __future__ import annotations

import re

_UNITS = {"h": 3600, "m": 60, "s": 1}
_PART = re.compile(r"(\d+)([hms])")


def parse_duration(text: str) -> int:
    """Seconds of a duration like "1h30m", "45s" or "2h"; ValueError for anything else."""
    text = text.strip().lower()
    if not text:
        raise ValueError("empty duration")
    total = 0
    pos = 0
    for match in _PART.finditer(text):
        if match.start() != pos:
            raise ValueError(f"invalid duration {text!r}")
        total += int(match.group(1)) * _UNITS[match.group(2)]
        pos = match.end()
    if pos != len(text):
        raise ValueError(f"invalid duration {text!r}")
    return total


def slugify(text: str, max_length: int = 40) -> str:
    """Lowercase ASCII slug of ``text`` (see the task for the exact rules)."""
    raise NotImplementedError("slugify")
