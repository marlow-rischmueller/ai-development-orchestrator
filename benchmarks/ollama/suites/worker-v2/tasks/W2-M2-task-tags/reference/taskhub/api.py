"""Request handlers: plain dicts in, (status code, body) out."""

from __future__ import annotations

import re
from typing import Any

from taskhub.models import Status, Task
from taskhub.store import Conflict, Store

ID_PATTERN = re.compile(r"[a-z0-9][a-z0-9-]{0,39}")
TAG_PATTERN = re.compile(r"[a-z0-9-]{1,20}")
MAX_TAGS = 10


def task_out(task: Task) -> dict[str, Any]:
    return {
        "id": task.id,
        "title": task.title,
        "priority": task.priority,
        "status": task.status.value,
        "depends_on": list(task.depends_on),
        "attempts": task.attempts,
        "tags": list(task.tags),
    }


def normalize_tags(value: object) -> list[str] | None:
    """Sorted, unique, lower-case tags; None if the value is not acceptable."""
    if not isinstance(value, list) or not all(isinstance(t, str) for t in value):
        return None
    tags = sorted({t.strip().lower() for t in value})
    if len(tags) > MAX_TAGS or not all(TAG_PATTERN.fullmatch(t) for t in tags):
        return None
    return tags


def create_task(store: Store, payload: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    task_id = payload.get("id")
    title = payload.get("title")
    if not isinstance(task_id, str) or not ID_PATTERN.fullmatch(task_id):
        return 400, {"error": "invalid id"}
    if not isinstance(title, str) or not title.strip():
        return 400, {"error": "title required"}
    priority = payload.get("priority", 100)
    if not isinstance(priority, int) or isinstance(priority, bool):
        return 400, {"error": "priority must be an integer"}
    depends_on = payload.get("depends_on", [])
    if not isinstance(depends_on, list) or not all(isinstance(d, str) for d in depends_on):
        return 400, {"error": "depends_on must be a list of ids"}
    tags = normalize_tags(payload.get("tags", []))
    if tags is None:
        return 400, {"error": f"tags: at most {MAX_TAGS} of [a-z0-9-], 1-20 characters"}
    known = {t.id for t in store.all()}
    missing = [d for d in depends_on if d not in known]
    if missing:
        return 400, {"error": f"unknown dependencies: {', '.join(missing)}"}
    try:
        task = store.add(Task(task_id, title.strip(), priority, depends_on=depends_on, tags=tags))
    except Conflict:
        return 409, {"error": "task exists"}
    return 201, task_out(task)


def get_task(store: Store, task_id: str) -> tuple[int, dict[str, Any]]:
    return 200, task_out(store.get(task_id))


def list_tasks(
    store: Store,
    *,
    status: str | None = None,
    limit: int = 50,
    offset: int = 0,
    tag: str | None = None,
) -> tuple[int, dict[str, Any]]:
    tasks = store.all()
    if status is not None:
        try:
            wanted = Status(status)
        except ValueError:
            return 400, {"error": "unknown status"}
        tasks = [t for t in tasks if t.status is wanted]
    if tag is not None:
        tasks = [t for t in tasks if tag.strip().lower() in t.tags]
    page = tasks[offset : offset + limit]
    return 200, {"tasks": [task_out(t) for t in page], "total": len(tasks)}
