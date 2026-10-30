"""Request handlers: plain dicts in, (status code, body) out."""

from __future__ import annotations

import datetime as dt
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
        "due_at": task.due_at,
    }


def valid_date(value: object) -> bool:
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        return False
    try:
        dt.date.fromisoformat(value)
    except ValueError:
        return False
    return True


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
    due_at = payload.get("due_at")
    if due_at is not None and not valid_date(due_at):
        return 400, {"error": "due_at must be a date YYYY-MM-DD"}
    known = {t.id for t in store.all()}
    missing = [d for d in depends_on if d not in known]
    if missing:
        return 400, {"error": f"unknown dependencies: {', '.join(missing)}"}
    try:
        task = store.add(
            Task(task_id, title.strip(), priority, depends_on=depends_on, due_at=due_at)
        )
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
