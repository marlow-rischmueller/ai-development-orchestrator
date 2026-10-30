"""Request handlers: plain dicts in, (status code, body) out."""

from __future__ import annotations

import base64
import binascii
import json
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


def encode_cursor(task: Task) -> str:
    raw = json.dumps([task.priority, task.id]).encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def decode_cursor(cursor: str) -> tuple[int, str] | None:
    if not re.fullmatch(r"[A-Za-z0-9_-]+", cursor):
        return None
    try:
        raw = base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4))
        value = json.loads(raw)
    except (binascii.Error, ValueError, UnicodeDecodeError):
        return None
    if (
        isinstance(value, list)
        and len(value) == 2
        and isinstance(value[0], int)
        and not isinstance(value[0], bool)
        and isinstance(value[1], str)
        and ID_PATTERN.fullmatch(value[1])
        and base64.urlsafe_b64encode(json.dumps(value).encode()).decode().rstrip("=") == cursor
    ):
        return value[0], value[1]
    return None


def list_tasks(
    store: Store,
    *,
    status: str | None = None,
    limit: int = 50,
    offset: int = 0,
    cursor: str | None = None,
) -> tuple[int, dict[str, Any]]:
    if not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= 100:
        return 400, {"error": "limit must be an integer from 1 to 100"}
    if not isinstance(offset, int) or isinstance(offset, bool) or offset < 0:
        return 400, {"error": "offset must be an integer >= 0"}
    wanted = None
    if status is not None:
        try:
            wanted = Status(status)
        except ValueError:
            return 400, {"error": "unknown status"}
    after = None
    if cursor is not None:
        if offset:
            return 400, {"error": "use either cursor or offset"}
        after = decode_cursor(cursor) if isinstance(cursor, str) and cursor else None
        if after is None:
            return 400, {"error": "invalid cursor"}
    total = sum(1 for t in store.all() if wanted is None or t.status is wanted)
    if after is None and offset:
        rows = [t for t in store.all() if wanted is None or t.status is wanted]
        found = rows[offset : offset + limit + 1]
    else:
        found = store.page(after, limit + 1, wanted)
    page, more = found[:limit], len(found) > limit
    return 200, {
        "tasks": [task_out(t) for t in page],
        "total": total,
        "next_cursor": encode_cursor(page[-1]) if more and page else None,
    }
