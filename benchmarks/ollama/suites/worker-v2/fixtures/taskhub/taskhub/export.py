"""Export of all tasks to a JSON file and import into an empty store."""

from __future__ import annotations

import json
from pathlib import Path

from taskhub.api import task_out
from taskhub.models import Status, Task
from taskhub.store import Store


def export_json(store: Store, path: Path) -> int:
    tasks = [task_out(t) for t in store.all()]
    with path.open("w", encoding="utf-8") as handle:
        json.dump({"format": "taskhub-export", "version": 1, "tasks": tasks}, handle, indent=1)
    return len(tasks)


def import_json(store: Store, path: Path) -> int:
    data = json.loads(path.read_text(encoding="utf-8"))
    for item in data["tasks"]:
        store.add(
            Task(
                item["id"],
                item["title"],
                item["priority"],
                Status(item["status"]),
                list(item["depends_on"]),
                item["attempts"],
            )
        )
    return len(data["tasks"])
