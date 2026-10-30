"""Paths inside a workspace folder."""

from __future__ import annotations

from pathlib import Path


class UnsafePath(ValueError):
    """The path would leave the workspace."""


def safe_join(root: Path, relative: str) -> Path:
    """``root / relative`` for a relative path without ``..``."""
    if Path(relative).is_absolute() or ".." in Path(relative).parts:
        raise UnsafePath(relative)
    return root / relative
