"""Attachments of a task arrive as zip files and are unpacked into the task folder."""

from __future__ import annotations

import zipfile
from pathlib import Path


def extract_zip(archive: Path, dest: Path) -> list[str]:
    """Unpack ``archive`` into ``dest``; returns the extracted file names."""
    with zipfile.ZipFile(archive) as zf:
        names = [i.filename for i in zf.infolist() if not i.is_dir()]
        zf.extractall(dest)
    return names
