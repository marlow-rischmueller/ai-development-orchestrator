"""SQLite persistence for tasks and their events (one connection per operation)."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from taskhub.models import Status, Task, check_transition

SCHEMA_VERSION = 1
SCHEMA = """
CREATE TABLE IF NOT EXISTS tasks (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    priority INTEGER NOT NULL,
    status TEXT NOT NULL,
    depends_on TEXT NOT NULL,
    attempts INTEGER NOT NULL DEFAULT 0,
    last_error TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS retry_after (
    task_id TEXT PRIMARY KEY,
    not_before REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    task_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    detail TEXT NOT NULL DEFAULT ''
);
"""


class NotFound(KeyError):
    """No task with this id."""


class Conflict(RuntimeError):
    """The task changed meanwhile or already exists."""


class Store:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        conn = self._connect()
        try:
            conn.executescript(SCHEMA)
            conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
        finally:
            conn.close()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, timeout=10, isolation_level=None)
        conn.row_factory = sqlite3.Row
        return conn

    @contextmanager
    def _tx(self) -> Iterator[sqlite3.Connection]:
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            yield conn
            conn.execute("COMMIT")
        except BaseException:
            conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()

    def add(self, task: Task) -> Task:
        try:
            with self._tx() as conn:
                conn.execute(
                    "INSERT INTO tasks (id, title, priority, status, depends_on, attempts, "
                    "last_error) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (
                        task.id,
                        task.title,
                        task.priority,
                        task.status.value,
                        json.dumps(task.depends_on),
                        task.attempts,
                        task.last_error,
                    ),
                )
                _event(conn, task.id, "created")
        except sqlite3.IntegrityError as exc:
            raise Conflict(f"task {task.id} exists") from exc
        return task

    def get(self, task_id: str) -> Task:
        conn = self._connect()
        try:
            row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
        finally:
            conn.close()
        if row is None:
            raise NotFound(task_id)
        return _task(row)

    def all(self) -> list[Task]:
        """All tasks, lowest priority number first, then by id."""
        conn = self._connect()
        try:
            rows = conn.execute("SELECT * FROM tasks ORDER BY priority, id").fetchall()
        finally:
            conn.close()
        return [_task(r) for r in rows]

    def transition(self, task_id: str, old: Status, new: Status, *, error: str = "") -> Task:
        """Compare-and-set: change the status only if it is still ``old``."""
        check_transition(old, new)
        with self._tx() as conn:
            changed = conn.execute(
                "UPDATE tasks SET status = ?, last_error = ?, "
                "attempts = attempts + ? WHERE id = ? AND status = ?",
                (new.value, error, 1 if new is Status.RUNNING else 0, task_id, old.value),
            ).rowcount
            if not changed:
                exists = conn.execute("SELECT 1 FROM tasks WHERE id = ?", (task_id,)).fetchone()
                if exists is None:
                    raise NotFound(task_id)
                raise Conflict(f"task {task_id} is no longer {old}")
            _event(conn, task_id, f"status:{new.value}", error)
        return self.get(task_id)

    def requeue_later(self, task_id: str, not_before: float) -> Task:
        """FAILED -> QUEUED, not to be started before ``not_before`` (one transaction)."""
        with self._tx() as conn:
            changed = conn.execute(
                "UPDATE tasks SET status = ? WHERE id = ? AND status = ?",
                (Status.QUEUED.value, task_id, Status.FAILED.value),
            ).rowcount
            if not changed:
                raise Conflict(f"task {task_id} is not failed")
            conn.execute(
                "INSERT OR REPLACE INTO retry_after (task_id, not_before) VALUES (?, ?)",
                (task_id, not_before),
            )
            _event(conn, task_id, f"status:{Status.QUEUED.value}", f"retry after {not_before}")
        return self.get(task_id)

    def not_before(self) -> dict[str, float]:
        conn = self._connect()
        try:
            rows = conn.execute("SELECT task_id, not_before FROM retry_after").fetchall()
        finally:
            conn.close()
        return {r["task_id"]: r["not_before"] for r in rows}

    def delete(self, task_id: str) -> None:
        with self._tx() as conn:
            if not conn.execute("DELETE FROM tasks WHERE id = ?", (task_id,)).rowcount:
                raise NotFound(task_id)
            _event(conn, task_id, "deleted")

    def events(self, task_id: str | None = None) -> list[dict[str, object]]:
        conn = self._connect()
        try:
            if task_id is None:
                rows = conn.execute("SELECT * FROM events ORDER BY id").fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM events WHERE task_id = ? ORDER BY id", (task_id,)
                ).fetchall()
        finally:
            conn.close()
        return [dict(r) for r in rows]


def _event(conn: sqlite3.Connection, task_id: str, kind: str, detail: str = "") -> None:
    conn.execute(
        "INSERT INTO events (task_id, kind, detail) VALUES (?, ?, ?)", (task_id, kind, detail)
    )


def _task(row: sqlite3.Row) -> Task:
    return Task(
        id=row["id"],
        title=row["title"],
        priority=row["priority"],
        status=Status(row["status"]),
        depends_on=json.loads(row["depends_on"]),
        attempts=row["attempts"],
        last_error=row["last_error"],
    )
