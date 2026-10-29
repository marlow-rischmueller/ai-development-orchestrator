"""User messages to tasks, planning requests, bulk task creation and Git finalizations.

Part of :class:`aido.storage.engine.EngineStore` (a mixin using its transactions and event
journal).
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from collections.abc import Mapping, Sequence
from datetime import datetime
from typing import Any

from aido.models import Task, TaskStatus
from aido.storage.store_base import (
    MAX_TEXT,
    ConflictError,
    EventIn,
    NotFoundError,
    ValidationFailed,
    _db_value,
    _filters,
    _find_cycle,
    _ts,
    utcnow,
)


class PlanAndMessageRecords:
    """Messages, plans, bulk task creation and finalizations (mixin of ``EngineStore``)."""

    def add_message(
        self, task_id: str, text: str, *, kind: str = "note", now: datetime | None = None
    ) -> dict[str, Any]:
        now = now or utcnow()
        message_id = uuid.uuid4().hex
        with self._tx() as conn:
            row = conn.execute(
                "SELECT project_id, key, run_id FROM tasks WHERE id = ?", (task_id,)
            ).fetchone()
            if row is None:
                raise NotFoundError("task not found")
            conn.execute(
                "INSERT INTO task_messages (id, task_id, author, kind, text, status, created_at) "
                "VALUES (?, ?, 'user', ?, ?, 'pending', ?)",
                (message_id, task_id, kind, text[:MAX_TEXT], _ts(now)),
            )
            self._insert_event(
                conn,
                row["project_id"],
                row["run_id"],
                task_id,
                EventIn(
                    "user_message",
                    f"{row['key']}: message from the user ({kind})",
                    payload={"kind": kind, "text": text[:500]},
                ),
                now,
            )
        return self.messages(task_id=task_id, message_id=message_id)[0]

    def messages(
        self,
        *,
        task_id: str | None = None,
        status: str | None = None,
        message_id: str | None = None,
    ) -> list[dict[str, Any]]:
        clauses, params = _filters(task_id=task_id, status=status, id=message_id)
        with self._read() as conn:
            rows = conn.execute(
                f"SELECT * FROM task_messages{clauses} ORDER BY created_at, rowid",  # noqa: S608
                params,
            ).fetchall()
        return [dict(row) for row in rows]

    def mark_message(
        self, message_id: str, status: str, call_id: str | None, now: datetime | None = None
    ) -> bool:
        """Move a pending message to ``status``; False if it was not pending any more."""
        with self._tx() as conn:
            cursor = conn.execute(
                "UPDATE task_messages SET status = ?, delivered_call_id = ?, delivered_at = ? "
                "WHERE id = ? AND status = 'pending'",
                (status, call_id, _ts(now or utcnow()), message_id),
            )
        return cursor.rowcount == 1

    def return_messages(self, call_id: str) -> None:
        """A failed or cancelled call did not really deliver its messages; queue them again."""
        with self._tx() as conn:
            conn.execute(
                "UPDATE task_messages SET status = 'pending', delivered_call_id = NULL, "
                "delivered_at = NULL WHERE delivered_call_id = ? AND status IN "
                "('delivered_with_call', 'delivered_live')",
                (call_id,),
            )

    def create_plan(
        self,
        project_id: str,
        *,
        request_text: str,
        context_text: str,
        harness: str,
        model: str | None,
        effort: str | None,
        status: str = "running",
        resume_at: datetime | None = None,
        error: str | None = None,
        routing: Mapping[str, Any] | None = None,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        now = now or utcnow()
        plan_id = uuid.uuid4().hex[:12]
        with self._tx() as conn:
            if not conn.execute("SELECT 1 FROM projects WHERE id = ?", (project_id,)).fetchone():
                raise NotFoundError("project not found")
            if conn.execute(
                "SELECT 1 FROM plans WHERE project_id = ? AND status IN ('running', "
                "'waiting_limit')",
                (project_id,),
            ).fetchone():
                raise ConflictError("a plan is already being created for this project")
            conn.execute(
                "INSERT INTO plans (id, project_id, status, request_text, context_text, harness, "
                "requested_model, effort, created_at, updated_at, resume_at, error, "
                "routing_json) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    plan_id,
                    project_id,
                    status,
                    request_text[:MAX_TEXT],
                    context_text[:MAX_TEXT],
                    harness,
                    model,
                    effort,
                    _ts(now),
                    _ts(now),
                    _ts(resume_at) if resume_at else None,
                    error,
                    json.dumps(dict(routing), ensure_ascii=False) if routing else None,
                ),
            )
        return self.get_plan(plan_id)

    def due_plans(self, now: datetime | None = None) -> list[dict[str, Any]]:
        """Plans waiting for a usage reset whose resume time has come."""
        with self._read() as conn:
            rows = conn.execute(
                "SELECT * FROM plans WHERE status = 'waiting_limit' AND resume_at <= ? "
                "ORDER BY created_at",
                (_ts(now or utcnow()),),
            ).fetchall()
        return [_plan_from_row(row) for row in rows]

    def get_plan(self, plan_id: str) -> dict[str, Any]:
        with self._read() as conn:
            row = conn.execute("SELECT * FROM plans WHERE id = ?", (plan_id,)).fetchone()
        if row is None:
            raise NotFoundError("plan not found")
        return _plan_from_row(row)

    def list_plans(self, project_id: str, limit: int = 20) -> list[dict[str, Any]]:
        with self._read() as conn:
            rows = conn.execute(
                "SELECT * FROM plans WHERE project_id = ? ORDER BY created_at DESC, rowid DESC "
                "LIMIT ?",
                (project_id, limit),
            ).fetchall()
        return [_plan_from_row(row) for row in rows]

    def update_plan(
        self,
        plan_id: str,
        *,
        expected_status: str | Sequence[str] | None = None,
        now: datetime | None = None,
        **fields: Any,
    ) -> dict[str, Any]:
        allowed = {
            "status",
            "result",
            "error",
            "session_id",
            "stream_path",
            "usage",
            "applied_keys",
            "finished_at",
            "resume_at",
        }
        unknown = set(fields) - allowed
        if unknown:
            raise ValueError(f"unknown plan fields: {sorted(unknown)}")
        updates: dict[str, Any] = {}
        for name, value in fields.items():
            if name in ("result", "usage", "applied_keys"):
                updates[f"{name}_json"] = None if value is None else json.dumps(value)
            else:
                updates[name] = _db_value(value)
        now = now or utcnow()
        with self._tx() as conn:
            row = conn.execute("SELECT status FROM plans WHERE id = ?", (plan_id,)).fetchone()
            if row is None:
                raise NotFoundError("plan not found")
            if expected_status is not None:
                expected = (
                    (expected_status,) if isinstance(expected_status, str) else expected_status
                )
                if row["status"] not in expected:
                    raise ConflictError(f"plan is {row['status']}")
            columns = ", ".join(f"{name} = ?" for name in updates)
            conn.execute(
                f"UPDATE plans SET {columns}, updated_at = ? WHERE id = ?",  # noqa: S608 - allowlisted
                (*updates.values(), _ts(now), plan_id),
            )
        return self.get_plan(plan_id)

    def interrupt_running_plans(self, now: datetime | None = None) -> int:
        with self._tx() as conn:
            cursor = conn.execute(
                "UPDATE plans SET status = 'failed', error = 'interrupted by an AIDO restart; "
                "start the planning again', finished_at = ?, updated_at = ? "
                "WHERE status = 'running'",
                (_ts(now or utcnow()), _ts(now or utcnow())),
            )
        return cursor.rowcount

    def create_tasks_bulk(
        self, project_id: str, items: Sequence[Mapping[str, Any]], now: datetime | None = None
    ) -> list[Task]:
        """Create several tasks in one transaction; all or nothing.

        Each item has title, description, acceptance, priority and ``depends_on``
        entries that are either ``("ref", <index into items>)`` or
        ``("task", <existing task id or key>)``.
        """
        now = now or utcnow()
        created: list[str] = []
        with self._tx() as conn:
            if not conn.execute("SELECT 1 FROM projects WHERE id = ?", (project_id,)).fetchone():
                raise NotFoundError("project not found")
            number = conn.execute(
                "SELECT COUNT(*) FROM tasks WHERE project_id = ?", (project_id,)
            ).fetchone()[0]
            position = conn.execute(
                "SELECT COALESCE(MAX(position), 0) FROM tasks WHERE project_id = ?",
                (project_id,),
            ).fetchone()[0]
            for item in items:
                task_id = uuid.uuid4().hex
                number += 1
                key = f"T{number}"
                while conn.execute(
                    "SELECT 1 FROM tasks WHERE project_id = ? AND key = ?", (project_id, key)
                ).fetchone():
                    number += 1
                    key = f"T{number}"
                position += 1
                conn.execute(
                    "INSERT INTO tasks (id, project_id, key, title, description, acceptance, "
                    "priority, position, status, locked, created_at, updated_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        task_id,
                        project_id,
                        key,
                        item["title"],
                        item.get("description", ""),
                        item.get("acceptance", ""),
                        int(item.get("priority", 100)),
                        position,
                        TaskStatus.QUEUED.value,
                        int(bool(item.get("locked", False))),
                        _ts(now),
                        _ts(now),
                    ),
                )
                created.append(task_id)
            for task_id, item in zip(created, items, strict=True):
                deps: list[str] = []
                for kind, ref in item.get("depends_on", ()):
                    if kind == "ref":
                        dep = created[int(ref)]
                    else:
                        found = self._resolve_dependencies(conn, project_id, [str(ref)])
                        dep = found[0]
                    if dep != task_id and dep not in deps:
                        deps.append(dep)
                for dep in deps:
                    conn.execute(
                        "INSERT INTO task_dependencies (task_id, depends_on_task_id) VALUES (?, ?)",
                        (task_id, dep),
                    )
            cycle = _find_cycle(self._dependency_map(conn, project_id))
            if cycle:
                raise ValidationFailed("dependency cycle: " + " -> ".join(self._keys(conn, cycle)))
            keys = self._keys(conn, created)
            self._insert_event(
                conn,
                project_id,
                None,
                None,
                EventIn("tasks_imported", f"{len(created)} task(s) created: {', '.join(keys)}"),
                now,
            )
        return [self.get_task(task_id) for task_id in created]

    def add_finalization(
        self,
        run_id: str,
        *,
        target_branch: str,
        from_sha: str | None,
        to_sha: str,
        method: str,
        status: str,
        detail: str,
        now: datetime | None = None,
    ) -> None:
        with self._tx() as conn:
            row = conn.execute("SELECT project_id FROM runs WHERE id = ?", (run_id,)).fetchone()
            if row is None:
                raise NotFoundError("run not found")
            conn.execute(
                "INSERT INTO finalizations (id, run_id, target_branch, from_sha, to_sha, method, "
                "status, detail, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    uuid.uuid4().hex,
                    run_id,
                    target_branch,
                    from_sha,
                    to_sha,
                    method,
                    status,
                    detail[:2000],
                    _ts(now or utcnow()),
                ),
            )
            self._insert_event(
                conn,
                row["project_id"],
                run_id,
                None,
                EventIn(
                    "finalized" if status == "done" else "finalize_failed",
                    f"{target_branch}: {detail}",
                    payload={
                        "target_branch": target_branch,
                        "from_sha": from_sha,
                        "to_sha": to_sha,
                        "method": method,
                        "status": status,
                    },
                ),
                now,
            )

    def finalizations(self, run_id: str | None = None) -> list[dict[str, Any]]:
        clauses, params = _filters(run_id=run_id)
        with self._read() as conn:
            rows = conn.execute(
                f"SELECT * FROM finalizations{clauses} ORDER BY created_at, rowid",  # noqa: S608
                params,
            ).fetchall()
        return [dict(row) for row in rows]


def _plan_from_row(row: sqlite3.Row) -> dict[str, Any]:
    data = dict(row)
    for name in ("result", "usage", "applied_keys", "routing"):
        raw = data.pop(f"{name}_json")
        data[name] = json.loads(raw) if raw else None
    return data
