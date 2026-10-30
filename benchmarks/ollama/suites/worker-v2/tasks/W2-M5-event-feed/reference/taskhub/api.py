"""Request handlers: plain dicts in, (status code, body) out."""

from __future__ import annotations

import re
from typing import Any

from taskhub.models import Status, Task
from taskhub.store import Conflict, Store

ID_PATTERN = re.compile(r"[a-z0-9][a-z0-9-]{0,39}")


def task_out(task: Task) -> dict[str, Any]:
    return {
        "id": task.id,
        "title": task.title,
        "priority": task.priority,
        "status": task.status.value,
        "depends_on": list(task.depends_on),
        "attempts": task.attempts,
    }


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
    known = {t.id for t in store.all()}
    missing = [d for d in depends_on if d not in known]
    if missing:
        return 400, {"error": f"unknown dependencies: {', '.join(missing)}"}
    try:
        task = store.add(Task(task_id, title.strip(), priority, depends_on=depends_on))
    except Conflict:
        return 409, {"error": "task exists"}
    return 201, task_out(task)


def get_task(store: Store, task_id: str) -> tuple[int, dict[str, Any]]:
    return 200, task_out(store.get(task_id))


def list_tasks(
    store: Store, *, status: str | None = None, limit: int = 50, offset: int = 0
) -> tuple[int, dict[str, Any]]:
    tasks = store.all()
    if status is not None:
        try:
            wanted = Status(status)
        except ValueError:
            return 400, {"error": "unknown status"}
        tasks = [t for t in tasks if t.status is wanted]
    page = tasks[offset : offset + limit]
    return 200, {"tasks": [task_out(t) for t in page], "total": len(tasks)}


def _whole(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def list_events(
    store: Store, *, since: int = 0, kind: str | None = None, limit: int = 100
) -> tuple[int, dict[str, Any]]:
    """Events after ``since`` (oldest first); ``kind`` ending in ``:`` matches a prefix."""
    if not _whole(since) or since < 0:
        return 400, {"error": "since must be an integer >= 0"}
    if not _whole(limit) or not 1 <= limit <= 500:
        return 400, {"error": "limit must be an integer from 1 to 500"}
    if kind is not None and (not isinstance(kind, str) or not kind or len(kind) > 40):
        return 400, {"error": "invalid kind"}
    events = store.events_since(since, kind, limit)
    return 200, {
        "events": [
            {"id": e["id"], "task_id": e["task_id"], "kind": e["kind"], "detail": e["detail"]}
            for e in events
        ],
        "next_since": events[-1]["id"] if events else since,
    }
