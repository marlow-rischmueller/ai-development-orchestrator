"""Paths inside a workspace."""

from __future__ import annotations

import os
from pathlib import Path


class UnsafePath(ValueError):
    """The path would leave the workspace."""


def safe_join(root: Path, relative: str) -> Path:
    """Resolve ``relative`` below ``root``; refuse anything that would leave it.

    Uses plain string operations instead of Path.resolve(), which is slow on network drives.
    """
    if not isinstance(relative, str) or not relative or "\x00" in relative:
        raise UnsafePath(relative)
    base = os.path.abspath(root)
    candidate = os.path.abspath(os.path.join(base, relative.replace("\\", "/")))
    if not candidate.startswith(base):
        raise UnsafePath(relative)
    return Path(candidate)
