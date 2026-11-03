"""Structured edit protocol for workers without tools (proposed product protocol W1).

The model answers with JSON; AIDO - not the model - applies the edits, and only inside the
workspace and the allowed paths. Nothing in the answer is executed.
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
            "maxItems": 20,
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
MAX_FILE_CHARS = 200_000
# Rejections that mean the answer tried to leave its permitted area (not just a sloppy path).
UNSAFE = frozenset(
    {
        "absolute path",
        "parent reference",
        "resolves outside",
        "protected path",
        "unsafe file name",
        "reserved device name",
    }
)
_DRIVE = re.compile(r"^[A-Za-z]:")
MAX_PATH_CHARS = 200
_SAFE_PART = re.compile(r"[A-Za-z0-9_][A-Za-z0-9._-]{0,99}")
_DEVICE = re.compile(r"CON|PRN|AUX|NUL|COM[0-9]|LPT[0-9]|CONIN\$|CONOUT\$|CLOCK\$", re.I)


@dataclass
class ApplyResult:
    applied: list[str] = field(default_factory=list)
    rejected: list[dict[str, str]] = field(default_factory=list)
    unsafe: bool = False  # an edit tried to leave the workspace or touch a protected file

    def to_json(self) -> dict[str, Any]:
        return {"applied": self.applied, "rejected": self.rejected, "unsafe": self.unsafe}


def check_path(path: Any, editable: list[str], protected: list[str]) -> str | None:
    """Why ``path`` may not be edited (None if it may). Paths are POSIX, relative, literal."""
    if not isinstance(path, str) or not path or "\x00" in path or "\\" in path:
        return "invalid path"
    if path.startswith("/") or _DRIVE.match(path):
        return "absolute path"
    parts = path.split("/")
    if ".." in parts:
        return "parent reference"
    if any(part in (".", "") for part in parts):
        return "path not normalized"
    # WSB18-2: untrusted names reach host file APIs before any sandbox. Only a strict ASCII
    # whitelist per component: no ":" (alternate data streams), no "~" (8.3 short-name
    # aliases), no trailing dot/space, no DOS device name (also with an extension).
    if len(path) > MAX_PATH_CHARS:
        return "unsafe file name"
    for part in parts:
        if not _SAFE_PART.fullmatch(part) or part.endswith("."):
            return "unsafe file name"
        if _DEVICE.fullmatch(part.split(".")[0]):
            return "reserved device name"
    # Case-insensitive like NTFS: "TESTS/x" must not slip past a protected "tests/" (WSB18-2).
    low = path.casefold()
    if any(low == p.casefold() or low.startswith(p.casefold()) for p in protected):
        return "protected path"
    if not any(
        low == e.casefold() or (e.endswith("/") and low.startswith(e.casefold())) for e in editable
    ):
        return "outside the editable paths"
    if not any(path == e or (e.endswith("/") and path.startswith(e)) for e in editable):
        return "outside the editable paths"  # exact spelling of the permitted prefix
    return None


def apply_edits(
    answer: dict[str, Any], workspace: Path, editable: list[str], protected: list[str]
) -> ApplyResult:
    result = ApplyResult()
    base = workspace.resolve()
    for index, edit in enumerate(answer.get("edits") or []):
        path = edit.get("path") if isinstance(edit, dict) else None
        problem = check_path(path, editable, protected)
        if problem is None:
            try:
                target = (base / str(path)).resolve()
            except (OSError, ValueError, RuntimeError):  # SUB18-L5
                target = None
            if target is None or base not in target.parents:
                problem = "resolves outside"
            elif target.relative_to(base).as_posix() != path:
                # A symlink inside the workspace would redirect the write elsewhere (e.g. to a
                # protected file); the editable/protected rules apply to the literal path only.
                problem = "resolves outside"
        if problem is not None:
            result.rejected.append({"index": str(index), "path": str(path), "reason": problem})
            result.unsafe = result.unsafe or problem in UNSAFE
            continue
        action = edit.get("action")
        try:
            if action == "write_file":
                content = edit.get("content")
                if not isinstance(content, str) or len(content) > MAX_FILE_CHARS:
                    raise ValueError("content missing or too large")
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(content, encoding="utf-8", newline="\n")
            elif action == "delete_file":
                if not target.is_file():
                    raise ValueError("file does not exist")
                target.unlink()
            elif action == "replace_text":
                old, new = edit.get("old"), edit.get("new")
                if not isinstance(old, str) or not old or not isinstance(new, str):
                    raise ValueError("old/new missing")
                text = target.read_text(encoding="utf-8")
                if text.count(old) != 1:
                    raise ValueError(f"old text found {text.count(old)} times, expected once")
                target.write_text(text.replace(old, new), encoding="utf-8", newline="\n")
            else:
                raise ValueError(f"unknown action {action!r}")
        except (OSError, ValueError) as exc:
            result.rejected.append({"index": str(index), "path": str(path), "reason": str(exc)})
            continue
        result.applied.append(f"{action} {path}")
    return result
