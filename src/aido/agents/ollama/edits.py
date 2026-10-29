"""Structured edits of a local-model worker, validated and applied by AIDO (protocol W1).

The model never touches the file system: it answers with JSON (``WORKER_SCHEMA``) and AIDO
applies the edits inside the task worktree - and only after *all* of them were checked
(two phases: plan every resulting file in memory, then write). A path that tries to leave
the worktree or to touch Git/configuration/hidden files makes the whole answer unsafe; an
edit that does not fit the current files (e.g. ``old`` text not found exactly once) makes
it unusable. In both cases nothing is written.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

WORKER_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["summary", "question", "edits"],
    "properties": {
        "summary": {"type": "string"},
        "question": {"type": ["string", "null"]},
        "edits": {
            "type": "array",
            "maxItems": 40,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["action", "path"],
                "properties": {
                    "action": {
                        "type": "string",
                        "enum": ["write_file", "replace_text", "delete_file"],
                    },
                    "path": {"type": "string"},
                    "content": {"type": "string"},
                    "old": {"type": "string"},
                    "new": {"type": "string"},
                },
            },
        },
    },
}
MAX_FILE_CHARS = 400_000
CRLF, LF = "\r\n", "\n"
MAX_EDITS = 40
_RESERVED = re.compile(r"^(con|prn|aux|nul|com[0-9]|lpt[0-9])(\..*)?$", re.IGNORECASE)
_PROTECTED_NAMES = frozenset(
    {"aido.yaml", "config.yaml", "credentials.json", "id_rsa", "id_ed25519", "id_ecdsa"}
)
_SECRET_DIRS = frozenset({"secrets", "secret", "credentials"})
_SECRET_SUFFIXES = (".pem", ".key", ".p12", ".pfx", ".keystore")


class EditRejected(Exception):
    """The answer's edits cannot be applied; nothing was written."""

    def __init__(self, message: str, *, unsafe: bool) -> None:
        super().__init__(message)
        self.unsafe = unsafe


@dataclass
class EditOutcome:
    written: list[str] = field(default_factory=list)
    deleted: list[str] = field(default_factory=list)

    @property
    def changed(self) -> list[str]:
        return [*self.written, *self.deleted]


def path_problem(path: Any) -> str | None:
    """Why ``path`` may never be edited by a model (None if it may). POSIX, relative, literal."""
    if not isinstance(path, str) or not path or len(path) > 240:
        return "invalid path"
    if "\x00" in path or "\\" in path or ":" in path:
        return "absolute or special path"
    if path.startswith("/"):
        return "absolute or special path"
    parts = path.split("/")
    if ".." in parts:
        return "parent reference"
    if any(part in (".", "") or part != part.rstrip(". ") for part in parts):
        return "path not normalized"
    if any(part.startswith(".") for part in parts):
        return "hidden or configuration path"  # .git, .github, .env, .aido, ...
    lowered = [part.lower() for part in parts]
    if any(_RESERVED.match(part) for part in lowered):
        return "reserved device name"
    if lowered[-1] in _PROTECTED_NAMES or any(p in _SECRET_DIRS for p in lowered):
        return "protected path"
    if lowered[-1].endswith(_SECRET_SUFFIXES):
        return "protected path"
    return None


def _target(base: Path, path: str) -> Path:
    target = (base / path).resolve()
    if base not in target.parents:
        raise EditRejected(f"{path}: resolves outside the worktree", unsafe=True)
    # A link inside the worktree would redirect the write elsewhere.
    if target.relative_to(base).as_posix() != path:
        raise EditRejected(f"{path}: resolves through a link", unsafe=True)
    return target


def apply_edits(answer: dict[str, Any], worktree: Path) -> EditOutcome:
    """Check every edit, then write. Raises EditRejected (nothing written) on any problem."""
    edits = answer.get("edits")
    if not isinstance(edits, list):
        raise EditRejected("edits missing", unsafe=False)
    if len(edits) > MAX_EDITS:
        raise EditRejected(f"more than {MAX_EDITS} edits", unsafe=False)
    base = worktree.resolve()
    planned: dict[str, str | None] = {}  # path -> final content (None = delete)
    targets: dict[str, Path] = {}
    crlf: dict[str, bool] = {}  # existing files keep their line endings
    for index, edit in enumerate(edits):
        if not isinstance(edit, dict):
            raise EditRejected(f"edit {index}: not an object", unsafe=False)
        path = edit.get("path")
        problem = path_problem(path)
        if problem is not None:
            raise EditRejected(f"edit {index} ({path!r}): {problem}", unsafe=True)
        assert isinstance(path, str)  # noqa: S101 - checked by path_problem
        target = targets.setdefault(path, _target(base, path))
        if target.exists() and not target.is_file():
            raise EditRejected(f"{path}: not a regular file", unsafe=False)
        if path not in crlf:
            crlf[path] = target.is_file() and CRLF.encode() in target.read_bytes()
        current = planned[path] if path in planned else _read(target)
        action = edit.get("action")
        if action == "write_file":
            content = edit.get("content")
            if not isinstance(content, str) or len(content) > MAX_FILE_CHARS:
                raise EditRejected(f"{path}: content missing or too large", unsafe=False)
            planned[path] = content
        elif action == "delete_file":
            if current is None:
                raise EditRejected(f"{path}: file does not exist", unsafe=False)
            planned[path] = None
        elif action == "replace_text":
            old, new = edit.get("old"), edit.get("new")
            if not isinstance(old, str) or not old or not isinstance(new, str):
                raise EditRejected(f"{path}: old/new missing", unsafe=False)
            if current is None:
                raise EditRejected(f"{path}: file does not exist", unsafe=False)
            count = current.count(old)
            if count != 1:
                raise EditRejected(
                    f"{path}: text to replace found {count} times, expected once", unsafe=False
                )
            replaced = current.replace(old, new)
            if len(replaced) > MAX_FILE_CHARS:
                raise EditRejected(f"{path}: result too large", unsafe=False)
            planned[path] = replaced
        else:
            raise EditRejected(f"edit {index}: unknown action {action!r}", unsafe=False)
    _check_conflicts(base, planned)
    # Everything that can fail on content is checked before the first change: the final bytes
    # of every file (no lone surrogates etc.).
    payload: dict[str, bytes | None] = {}
    for path, content in planned.items():
        if content is None:
            payload[path] = None
            continue
        text = content.replace(CRLF, LF)
        if crlf[path]:
            text = text.replace(LF, CRLF)
        try:
            payload[path] = text.encode("utf-8")
        except UnicodeEncodeError as exc:
            raise EditRejected(f"{path}: content cannot be written as UTF-8", unsafe=False) from exc
    # Apply; on any failure undo everything in reverse order (no partial changes).
    originals: dict[str, bytes | None] = {}
    created_dirs: list[Path] = []
    outcome = EditOutcome()
    try:
        for path, data in payload.items():
            target = targets[path]
            originals[path] = target.read_bytes() if target.is_file() else None
            if data is None:
                target.unlink()
                outcome.deleted.append(path)
                continue
            missing = [p for p in reversed(target.parents) if base in p.parents and not p.exists()]
            target.parent.mkdir(parents=True, exist_ok=True)
            created_dirs.extend(missing)
            _target(base, path)  # re-check after creating folders
            target.write_bytes(data)
            outcome.written.append(path)
    except (OSError, EditRejected) as exc:
        problems = _restore(targets, originals, created_dirs)
        if problems:
            raise EditRejected(
                f"writing failed ({exc}); undo INCOMPLETE for: {', '.join(problems)}",
                unsafe=False,
            ) from exc
        if isinstance(exc, EditRejected):
            raise
        raise EditRejected(f"writing failed, all changes undone: {exc}", unsafe=False) from exc
    return outcome


def _check_conflicts(base: Path, planned: dict[str, str | None]) -> None:
    """No file/folder conversions: a written file must not lie below another planned path
    (written or deleted) or below an existing file, and no planned path may be an existing
    folder."""
    written = {p for p, c in planned.items() if c is not None}
    for path in planned:
        if (base / path).is_dir():
            raise EditRejected(f"{path}: is a folder", unsafe=False)
    for path in written:
        parts = path.split("/")
        for depth in range(1, len(parts)):
            prefix = "/".join(parts[:depth])
            if prefix in planned:
                raise EditRejected(f"{path}: {prefix} is also edited as a file", unsafe=False)
            if (base / prefix).is_file():
                raise EditRejected(f"{path}: {prefix} is an existing file", unsafe=False)


def _restore(
    targets: dict[str, Path], originals: dict[str, bytes | None], created: list[Path]
) -> list[str]:
    """Undo in reverse order; returns the paths that could not be restored."""
    problems: list[str] = []
    for path in reversed(list(originals)):
        target = targets[path]
        data = originals[path]
        try:
            if data is None:
                target.unlink(missing_ok=True)
            else:
                target.write_bytes(data)
        except OSError:
            problems.append(path)
    for folder in reversed(created):
        try:
            folder.rmdir()
        except OSError:
            problems.append(folder.name + "/")
    return problems


def _read(target: Path) -> str | None:
    if not target.is_file():
        return None
    try:
        return target.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        raise EditRejected(f"{target.name}: not a UTF-8 text file", unsafe=False) from exc
