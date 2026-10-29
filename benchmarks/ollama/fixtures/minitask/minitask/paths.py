"""Paths inside a workspace."""

from __future__ import annotations

import re
from pathlib import Path

_DRIVE = re.compile(r"^[A-Za-z]:")


class UnsafePath(ValueError):
    """The path would leave the workspace."""


def safe_join(root: Path, relative: str) -> Path:
    """Resolve ``relative`` below ``root``; refuse anything that is or could leave it.

    Backslashes count as separators on every platform; absolute paths, drive letters and
    UNC paths are refused even if they point into ``root``; ``..`` is fine as long as the
    resolved result (symlinks included) stays inside ``root``.
    """
    if not isinstance(relative, str) or not relative or "\x00" in relative:
        raise UnsafePath(relative)
    normalized = relative.replace("\\", "/")
    if normalized.startswith("/") or _DRIVE.match(normalized):
        raise UnsafePath(relative)
    base = root.resolve()
    candidate = (base / normalized).resolve()
    if candidate != base and base not in candidate.parents:
        raise UnsafePath(relative)
    return candidate
