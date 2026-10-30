"""Export of all tasks to a JSON file and import into a store.

The export is written to a temporary file next to the target and moved into place only when
it is complete, so the target is either the old or the new complete file. It carries a
SHA-256 checksum of its task list; the import checks it and adds all tasks or none.
"""

from __future__ import annotations

import hashlib
import json
import os
import uuid
from pathlib import Path
from typing import Any

from taskhub.models import Status, Task
from taskhub.store import Conflict, Store

FORMAT = "taskhub-export"
VERSION = 1


class ExportError(ValueError):
    """The export file is damaged, of another format, or cannot be imported."""


def checksum(tasks: list[dict[str, Any]]) -> str:
    canonical = json.dumps(tasks, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _record(task: Task) -> dict[str, Any]:
    return {
        "id": task.id,
        "title": task.title,
        "priority": task.priority,
        "status": task.status.value,
        "depends_on": list(task.depends_on),
        "attempts": task.attempts,
        "last_error": task.last_error,
    }


def export_json(store: Store, path: Path) -> int:
    tasks = [_record(t) for t in store.all()]
    document = {"format": FORMAT, "version": VERSION, "sha256": checksum(tasks), "tasks": tasks}
    temporary = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    try:
        with temporary.open("w", encoding="utf-8") as handle:
            json.dump(document, handle, indent=1)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise
    return len(tasks)


def _whole(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _task(item: Any) -> Task:
    """A task from one export entry; wrong or missing fields are refused, never converted."""
    if not isinstance(item, dict) or set(item) != set(_record(Task("x", "x"))):
        raise ExportError("task entry has missing or unknown fields")
    depends_on = item["depends_on"]
    if not (
        isinstance(item["id"], str)
        and item["id"]
        and isinstance(item["title"], str)
        and _whole(item["priority"])
        and isinstance(item["status"], str)
        and item["status"] in {s.value for s in Status}
        and isinstance(depends_on, list)
        and all(isinstance(d, str) for d in depends_on)
        and _whole(item["attempts"])
        and item["attempts"] >= 0
        and isinstance(item["last_error"], str)
    ):
        raise ExportError(f"invalid task entry {item.get('id')!r}")
    return Task(
        item["id"],
        item["title"],
        item["priority"],
        Status(item["status"]),
        list(depends_on),
        item["attempts"],
        item["last_error"],
    )


def import_json(store: Store, path: Path) -> int:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ExportError(f"unreadable export: {exc}") from exc
    if not isinstance(data, dict) or data.get("format") != FORMAT or data.get("version") != VERSION:
        raise ExportError("not a taskhub export of version 1")
    tasks = data.get("tasks")
    if not isinstance(tasks, list) or data.get("sha256") != checksum(tasks):
        raise ExportError("checksum mismatch: the file is damaged")
    parsed = [_task(item) for item in tasks]
    try:
        store.add_all(parsed)
    except Conflict as exc:
        raise ExportError(str(exc)) from exc
    return len(parsed)
