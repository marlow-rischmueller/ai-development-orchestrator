"""Paths inside a workspace."""

from __future__ import annotations

from pathlib import Path


class UnsafePath(ValueError):
    """The path would leave the workspace."""


def safe_join(root: Path, relative: str) -> Path:
    """Resolve ``relative`` below ``root``; refuse anything that is or could leave it."""
    raise NotImplementedError("safe_join")
