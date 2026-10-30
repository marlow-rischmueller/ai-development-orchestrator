"""Attachments of a task arrive as zip files and are unpacked into the task folder.

Archives come from outside and are untrusted: every entry name is checked before anything
is written, links and oversized archives are refused, and extraction is all-or-nothing.
"""

from __future__ import annotations

import re
import shutil
import stat
import tempfile
import zipfile
from pathlib import Path

_DRIVE = re.compile(r"^[A-Za-z]:")


class UnsafeArchive(ValueError):
    """The archive could write outside the target or is too large."""


def _safe_name(name: str) -> str:
    norm = name.replace("\\", "/")
    if not norm or "\x00" in norm or norm.startswith("/") or _DRIVE.match(norm):
        raise UnsafeArchive(f"unsafe entry {name!r}")
    parts = norm.split("/")
    if any(p in ("", ".", "..") or ":" in p for p in parts):
        raise UnsafeArchive(f"unsafe entry {name!r}")
    return norm


def extract_zip(
    archive: Path, dest: Path, *, max_files: int = 1000, max_bytes: int = 50_000_000
) -> list[str]:
    """Unpack ``archive`` into ``dest``; returns the extracted file names (sorted)."""
    with zipfile.ZipFile(archive) as zf:
        infos = [i for i in zf.infolist() if not i.is_dir()]
        if len(infos) > max_files:
            raise UnsafeArchive(f"more than {max_files} files")
        if sum(i.file_size for i in infos) > max_bytes:
            raise UnsafeArchive(f"more than {max_bytes} bytes")
        names, seen = [], set()
        for info in infos:
            if stat.S_ISLNK(info.external_attr >> 16):
                raise UnsafeArchive(f"link entry {info.filename!r}")
            name = _safe_name(info.filename)
            key = name.casefold()
            if key in seen:
                raise UnsafeArchive(f"duplicate entry {info.filename!r}")
            seen.add(key)
            if (dest / name).exists():
                raise UnsafeArchive(f"{name} exists already")
            if not (dest / name).resolve().is_relative_to(dest.resolve()):
                raise UnsafeArchive(f"{name} would leave the target through a link")
            names.append(name)
        dest.mkdir(parents=True, exist_ok=True)
        staging = Path(tempfile.mkdtemp(prefix=".extract-", dir=dest))
        try:
            written = 0
            for info, name in zip(infos, names, strict=True):
                target = staging / name
                target.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(info) as source, target.open("wb") as out:
                    while chunk := source.read(65536):
                        written += len(chunk)
                        if written > max_bytes:
                            raise UnsafeArchive(f"more than {max_bytes} bytes")
                        out.write(chunk)
            for name in names:
                final = dest / name
                final.parent.mkdir(parents=True, exist_ok=True)
                if not final.resolve().is_relative_to(dest.resolve()):
                    raise UnsafeArchive(f"{name} would leave the target through a link")
                (staging / name).replace(final)
        finally:
            shutil.rmtree(staging, ignore_errors=True)
    return sorted(names)
