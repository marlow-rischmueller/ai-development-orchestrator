"""Durable, crash-safe storage of a Store as JSON."""

from __future__ import annotations

import contextlib
import json
import os
import tempfile
from pathlib import Path

from minitask.models import Status, Task
from minitask.store import Store

VERSION = 1


class CorruptStateError(Exception):
    """The state file cannot be read as a minitask store."""


def save(store: Store, path: Path) -> None:
    data = {
        "version": VERSION,
        "tasks": [
            {
                "id": t.id,
                "title": t.title,
                "status": t.status.value,
                "depends_on": list(t.depends_on),
                "attempts": t.attempts,
                "priority": t.priority,
            }
            for t in store.all()
        ],
    }
    text = json.dumps(data, ensure_ascii=False, indent=2)
    fd, temp = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(temp)
        raise


def load(path: Path) -> Store:
    store = Store()
    if not path.exists():
        return store
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or data.get("version") != VERSION:
            raise ValueError("unsupported version")
        if not isinstance(data["tasks"], list):
            raise TypeError("tasks must be a list")
        for item in data["tasks"]:
            if not isinstance(item, dict) or not isinstance(item.get("depends_on"), list):
                raise TypeError("every task must be an object with a depends_on list")
            status = Status(item["status"])
            task = Task(
                id=str(item["id"]),
                title=str(item["title"]),
                status=Status.QUEUED if status is Status.RUNNING else status,
                depends_on=[str(d) for d in item["depends_on"]],
                attempts=int(item["attempts"]),
                priority=int(item["priority"]),
            )
            store.add(task)
    except (ValueError, KeyError, TypeError) as exc:
        raise CorruptStateError(f"{path}: {exc}") from exc
    return store
