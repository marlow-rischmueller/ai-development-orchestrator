"""Small text helpers."""

from __future__ import annotations

import re
import unicodedata

_UNITS = {"d": 86400, "h": 3600, "m": 60, "s": 1}
_PART = re.compile(r"(\d+)([hms])")
_UMLAUTS = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss"})


def parse_duration(text: str) -> int:
    """Seconds of a duration like "2d", "1h30m", "45s" or "2h"; ValueError for anything else."""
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
    """Lowercase ASCII slug: German umlauts transliterated, other accents dropped, every run of
    other characters one hyphen, no hyphen at either end, at most ``max_length`` characters,
    "task" if nothing is left."""
    text = text.lower().translate(_UMLAUTS)
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^a-z0-9]+", "-", text).strip("-")
    slug = slug[:max_length].rstrip("-")
    return slug or "task"
