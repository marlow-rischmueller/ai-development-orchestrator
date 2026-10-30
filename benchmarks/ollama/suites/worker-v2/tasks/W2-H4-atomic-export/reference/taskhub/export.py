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

from taskhub.api import task_out
from taskhub.models import Status, Task
from taskhub.store import Conflict, Store

FORMAT = "taskhub-export"
VERSION = 1


class ExportError(ValueError):
    """The export file is damaged, of another format, or cannot be imported."""


def checksum(tasks: list[dict[str, Any]]) -> str:
    canonical = json.dumps(tasks, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def export_json(store: Store, path: Path) -> int:
    tasks = [task_out(t) for t in store.all()]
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


def _task(item: Any) -> Task:
    if not isinstance(item, dict):
        raise ExportError("task entry is not an object")
    try:
        return Task(
            str(item["id"]),
            str(item["title"]),
            int(item["priority"]),
            Status(item["status"]),
            [str(d) for d in item["depends_on"]],
            int(item["attempts"]),
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise ExportError(f"invalid task entry: {exc}") from exc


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
