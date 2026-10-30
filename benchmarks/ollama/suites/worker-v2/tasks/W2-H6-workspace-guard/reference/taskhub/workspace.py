"""Text files of a task inside its workspace folder.

Every relative path is checked before use: nothing may address a file outside the workspace
(also not through links or junctions), and Windows device names and special syntax are refused.
"""

from __future__ import annotations

import re
from pathlib import Path

from taskhub.paths import UnsafePath

_DRIVE = re.compile(r"^[A-Za-z]:")
RESERVED = {"con", "prn", "aux", "nul"} | {f"{p}{n}" for p in ("com", "lpt") for n in range(1, 10)}


def _parts(relative: object) -> list[str]:
    if not isinstance(relative, str) or not relative or "\x00" in relative:
        raise UnsafePath(repr(relative))
    norm = relative.replace("\\", "/")
    if norm.startswith("/") or _DRIVE.match(norm):
        raise UnsafePath(relative)
    parts = [p for p in norm.split("/") if p not in ("", ".")]
    if not parts:
        raise UnsafePath(relative)
    for part in parts:
        stem = part.split(".")[0].strip().lower()
        if part == ".." or ":" in part or part.endswith((".", " ")) or stem in RESERVED:
            raise UnsafePath(relative)
    return parts


class Workspace:
    def __init__(self, root: Path) -> None:
        self.root = root

    def _target(self, relative: str) -> Path:
        parts = _parts(relative)
        root = self.root.resolve()
        target = root.joinpath(*parts)
        # Existing links or junctions on the way must not lead outside the workspace.
        if not target.resolve().is_relative_to(root):
            raise UnsafePath(relative)
        return target

    def write_text(self, relative: str, text: str) -> Path:
        target = self._target(relative)
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.resolve().is_relative_to(self.root.resolve()):
            raise UnsafePath(relative)
        target.write_text(text, encoding="utf-8")
        return target

    def read_text(self, relative: str) -> str:
        return self._target(relative).read_text(encoding="utf-8")

    def delete(self, relative: str) -> None:
        self._target(relative).unlink()
