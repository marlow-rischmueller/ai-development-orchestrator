"""Text files of a task inside its workspace folder."""

from __future__ import annotations

from pathlib import Path

from taskhub.paths import safe_join


class Workspace:
    def __init__(self, root: Path) -> None:
        self.root = root

    def write_text(self, relative: str, text: str) -> Path:
        target = safe_join(self.root, relative)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
        return target

    def read_text(self, relative: str) -> str:
        return safe_join(self.root, relative).read_text(encoding="utf-8")

    def list_files(self, prefix: str = "") -> list[str]:
        """Relative POSIX paths of all files (below the folder ``prefix``), sorted."""
        base = safe_join(self.root, prefix) if prefix else self.root
        if not base.is_dir():
            return []
        return sorted(p.relative_to(self.root).as_posix() for p in base.rglob("*") if p.is_file())
