"""Persistence for the task engine: tasks, dependencies, runs and their evidence.

Every state change of a task is a compare-and-set on its current status inside
one ``BEGIN IMMEDIATE`` transaction, together with the events that describe
it. Events carry a unique ``dedup_key`` so a repeated notification of the same
fact (same task, attempt, run and event type) is stored only once.

``EngineStore`` keeps projects, tasks, runs, events, checkpoints and leases
here; its other records live in mixin modules so each file can be reviewed as a
whole: ``evidence`` (agent calls, revisions, tests, reviews, observations) and
``plans_messages`` (messages, plans, bulk creation, finalizations). Errors and
small records come from ``store_base`` and are re-exported here.
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from collections.abc import Iterable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from datetime import datetime, timedelta
from typing import Any

from aido.models import (
    ACTIVE_TASK_STATUSES,
    Event,
    Finding,
    ProjectSettings,
    Run,
    RunControl,
    RunLimits,
    RunState,
    Task,
    TaskStatus,
)
from aido.storage.database import Database, StorageError
from aido.storage.evidence import EvidenceRecords
from aido.storage.plans_messages import PlanAndMessageRecords
from aido.storage.store_base import (
    MAX_TEXT,
    AgentCallRecord,
    ConflictError,
    EventIn,
    NotFoundError,
    ValidationFailed,
    _db_value,
    _dt,
    _filters,
    _find_cycle,
    _transaction,
    _ts,
    utcnow,
)

MAX_TITLE = 200  # kept importable for compatibility; titles are validated in the API/backlog

_TASK_FIELDS = frozenset(
    {
        "title",
        "description",
        "acceptance",
        "priority",
        "position",
        "locked",
        "attempt",
        "correction_rounds",
        "technical_retries",
        "run_id",
        "branch",
        "worktree_path",
        "base_sha",
        "head_sha",
        "integrated_sha",
        "feedback_json",
        "status_reason",
    }
)
_RUN_FIELDS = frozenset(
    {
        "state",
        "control",
        "integration_sha",
        "active_task_id",
        "resume_at",
        "state_reason",
        "tasks_completed",
        "finished_at",
    }
)


class EngineStore(EvidenceRecords, PlanAndMessageRecords):
    """All engine reads and writes; touches only the AIDO database."""

    def __init__(self, database: Database) -> None:
        self._database = database

    @property
    def database(self) -> Database:
        return self._database

    @contextmanager
    def _tx(self) -> Iterator[sqlite3.Connection]:
        with self._database.connect() as conn:
            try:
                with _transaction(conn):
                    yield conn
            except sqlite3.Error as exc:
                raise StorageError(f"database operation failed: {exc}") from exc

    @contextmanager
    def _read(self) -> Iterator[sqlite3.Connection]:
        with self._database.connect() as conn:
            try:
                yield conn
            except sqlite3.Error as exc:
                raise StorageError(f"database read failed: {exc}") from exc

    # --- projects -----------------------------------------------------------

    def project_exists(self, project_id: str) -> bool:
        with self._read() as conn:
            row = conn.execute("SELECT 1 FROM projects WHERE id = ?", (project_id,)).fetchone()
        return row is not None

    def list_project_ids(self) -> list[str]:
        with self._read() as conn:
            return [row["id"] for row in conn.execute("SELECT id FROM projects ORDER BY id")]

    def project_path(self, project_id: str) -> str:
        with self._read() as conn:
            row = conn.execute(
                "SELECT local_path FROM projects WHERE id = ?", (project_id,)
            ).fetchone()
        if row is None:
            raise NotFoundError("project not found")
        return str(row["local_path"])

    def get_settings(self, project_id: str) -> tuple[ProjectSettings, int]:
        with self._read() as conn:
            row = conn.execute(
                "SELECT settings_json, settings_version FROM projects WHERE id = ?", (project_id,)
            ).fetchone()
        if row is None:
            raise NotFoundError("project not found")
        return ProjectSettings.model_validate_json(row["settings_json"]), int(
            row["settings_version"]
        )

    def update_settings(
        self, project_id: str, settings: ProjectSettings, expected_version: int
    ) -> int:
        with self._tx() as conn:
            row = conn.execute(
                "SELECT settings_version FROM projects WHERE id = ?", (project_id,)
            ).fetchone()
            if row is None:
                raise NotFoundError("project not found")
            if int(row["settings_version"]) != expected_version:
                raise ConflictError("settings were changed meanwhile; reload and retry")
            version = expected_version + 1
            conn.execute(
                "UPDATE projects SET settings_json = ?, settings_version = ? WHERE id = ?",
                (settings.model_dump_json(), version, project_id),
            )
            self._insert_event(
                conn,
                project_id,
                None,
                None,
                EventIn("settings_changed", f"project settings updated to version {version}"),
            )
        return version

    # --- tasks --------------------------------------------------------------

    def create_task(
        self,
        project_id: str,
        *,
        title: str,
        description: str,
        acceptance: str,
        priority: int = 100,
        depends_on: Sequence[str] = (),
        locked: bool = False,
        now: datetime | None = None,
    ) -> Task:
        now = now or utcnow()
        task_id = uuid.uuid4().hex
        with self._tx() as conn:
            if not conn.execute("SELECT 1 FROM projects WHERE id = ?", (project_id,)).fetchone():
                raise NotFoundError("project not found")
            dep_ids = self._resolve_dependencies(conn, project_id, depends_on)
            number = conn.execute(
                "SELECT COUNT(*) FROM tasks WHERE project_id = ?", (project_id,)
            ).fetchone()[0]
            key = f"T{number + 1}"
            while conn.execute(
                "SELECT 1 FROM tasks WHERE project_id = ? AND key = ?", (project_id, key)
            ).fetchone():
                number += 1
                key = f"T{number + 1}"
            position = conn.execute(
                "SELECT COALESCE(MAX(position), 0) + 1 FROM tasks WHERE project_id = ?",
                (project_id,),
            ).fetchone()[0]
            conn.execute(
                "INSERT INTO tasks (id, project_id, key, title, description, acceptance, "
                "priority, position, status, locked, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    task_id,
                    project_id,
                    key,
                    title,
                    description,
                    acceptance,
                    priority,
                    position,
                    TaskStatus.QUEUED.value,
                    int(locked),
                    _ts(now),
                    _ts(now),
                ),
            )
            for dep in dep_ids:
                conn.execute(
                    "INSERT INTO task_dependencies (task_id, depends_on_task_id) VALUES (?, ?)",
                    (task_id, dep),
                )
            self._insert_event(
                conn, project_id, None, task_id, EventIn("task_created", f"{key} created: {title}")
            )
        return self.get_task(task_id)

    def update_task(
        self,
        task_id: str,
        *,
        title: str | None = None,
        description: str | None = None,
        acceptance: str | None = None,
        priority: int | None = None,
        position: int | None = None,
        locked: bool | None = None,
        depends_on: Sequence[str] | None = None,
        now: datetime | None = None,
    ) -> Task:
        now = now or utcnow()
        with self._tx() as conn:
            row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
            if row is None:
                raise NotFoundError("task not found")
            content_change = any(v is not None for v in (title, description, acceptance))
            if content_change and TaskStatus(row["status"]) in ACTIVE_TASK_STATUSES:
                raise ConflictError("a task cannot be edited while it is being processed")
            updates: dict[str, Any] = {}
            for name, value in (
                ("title", title),
                ("description", description),
                ("acceptance", acceptance),
                ("priority", priority),
                ("position", position),
            ):
                if value is not None:
                    updates[name] = value
            if locked is not None:
                updates["locked"] = int(locked)
            if depends_on is not None:
                if TaskStatus(row["status"]) in ACTIVE_TASK_STATUSES:
                    raise ConflictError("dependencies cannot change while the task is active")
                dep_ids = self._resolve_dependencies(conn, row["project_id"], depends_on)
                if task_id in dep_ids:
                    raise ValidationFailed("a task cannot depend on itself")
                conn.execute("DELETE FROM task_dependencies WHERE task_id = ?", (task_id,))
                for dep in dep_ids:
                    conn.execute(
                        "INSERT INTO task_dependencies (task_id, depends_on_task_id) VALUES (?, ?)",
                        (task_id, dep),
                    )
                cycle = _find_cycle(self._dependency_map(conn, row["project_id"]))
                if cycle:
                    keys = self._keys(conn, cycle)
                    raise ValidationFailed("dependency cycle: " + " -> ".join(keys))
            if updates:
                self._set_task(conn, task_id, updates, now)
            self._insert_event(
                conn,
                row["project_id"],
                None,
                task_id,
                EventIn("task_updated", f"{row['key']} updated"),
            )
        return self.get_task(task_id)

    def requeue_task(self, task_id: str, now: datetime | None = None) -> Task:
        """Put a blocked or cancelled task back into the queue for a fresh attempt."""
        now = now or utcnow()
        with self._tx() as conn:
            row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
            if row is None:
                raise NotFoundError("task not found")
            if TaskStatus(row["status"]) not in (TaskStatus.BLOCKED, TaskStatus.CANCELLED):
                raise ConflictError("only blocked or cancelled tasks can be re-queued")
            # Branch and SHAs are kept in the history (revisions); a new attempt gets a new branch.
            self._set_task(
                conn,
                task_id,
                {
                    "status": TaskStatus.QUEUED.value,
                    "correction_rounds": 0,
                    "technical_retries": 0,
                    "run_id": None,
                    "branch": None,
                    "worktree_path": None,
                    "base_sha": None,
                    "head_sha": None,
                    "feedback_json": None,
                    "status_reason": "re-queued by user",
                },
                now,
                allow_status=True,
            )
            self._insert_event(
                conn,
                row["project_id"],
                None,
                task_id,
                EventIn("task_requeued", f"{row['key']} re-queued by user"),
            )
        return self.get_task(task_id)

    def restore_run_checkpoint(
        self,
        run_id: str,
        sha: str,
        task_ids: Sequence[str],
        *,
        message: str,
        payload: Mapping[str, Any],
        now: datetime | None = None,
    ) -> None:
        """Record a restored integration checkpoint: run and undone tasks in one transaction."""
        now = now or utcnow()
        with self._tx() as conn:
            row = conn.execute("SELECT project_id FROM runs WHERE id = ?", (run_id,)).fetchone()
            if row is None:
                raise NotFoundError("run not found")
            conn.execute(
                "UPDATE runs SET integration_sha = ?, updated_at = ? WHERE id = ?",
                (sha, _ts(now), run_id),
            )
            for task_id in task_ids:
                self._set_task(
                    conn,
                    task_id,
                    {
                        "status": TaskStatus.QUEUED.value,
                        "correction_rounds": 0,
                        "technical_retries": 0,
                        "run_id": None,
                        "branch": None,
                        "worktree_path": None,
                        "base_sha": None,
                        "head_sha": None,
                        "integrated_sha": None,
                        "feedback_json": None,
                        "status_reason": f"undone by restoring checkpoint {sha[:12]}",
                    },
                    now,
                    allow_status=True,
                )
            self._insert_event(
                conn,
                row["project_id"],
                run_id,
                None,
                EventIn("checkpoint_restored", message, payload=payload),
            )

    def cancel_task(self, task_id: str, now: datetime | None = None) -> Task:
        now = now or utcnow()
        with self._tx() as conn:
            row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
            if row is None:
                raise NotFoundError("task not found")
            if TaskStatus(row["status"]) not in (TaskStatus.QUEUED, TaskStatus.BLOCKED):
                raise ConflictError("only queued or blocked tasks can be cancelled")
            self._set_task(
                conn,
                task_id,
                {"status": TaskStatus.CANCELLED.value, "status_reason": "cancelled by user"},
                now,
                allow_status=True,
            )
            self._insert_event(
                conn,
                row["project_id"],
                None,
                task_id,
                EventIn("task_cancelled", f"{row['key']} cancelled by user"),
            )
        return self.get_task(task_id)

    def get_task(self, task_id: str) -> Task:
        with self._read() as conn:
            row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
            if row is None:
                raise NotFoundError("task not found")
            deps = [
                r[0]
                for r in conn.execute(
                    "SELECT depends_on_task_id FROM task_dependencies WHERE task_id = ? "
                    "ORDER BY depends_on_task_id",
                    (task_id,),
                )
            ]
        return _task_from_row(row, deps)

    def list_tasks(self, project_id: str) -> list[Task]:
        with self._read() as conn:
            rows = conn.execute(
                "SELECT * FROM tasks WHERE project_id = ? ORDER BY priority, position",
                (project_id,),
            ).fetchall()
            deps = self._dependency_map(conn, project_id)
        return [_task_from_row(row, sorted(deps.get(row["id"], ()))) for row in rows]

    def transition_task(
        self,
        task_id: str,
        expected: TaskStatus,
        new: TaskStatus,
        *,
        run_id: str | None = None,
        run_updates: Mapping[str, Any] | None = None,
        events: Iterable[EventIn] = (),
        now: datetime | None = None,
        bind_run: bool = False,
        **fields: Any,
    ) -> Task:
        """Atomically move ``task_id`` from ``expected`` to ``new`` (compare-and-set).

        ``bind_run`` records ``run_id`` on the task (the run that works on it).
        """
        now = now or utcnow()
        with self._tx() as conn:
            row = conn.execute(
                "SELECT project_id, status FROM tasks WHERE id = ?", (task_id,)
            ).fetchone()
            if row is None:
                raise NotFoundError("task not found")
            if row["status"] != expected.value:
                raise ConflictError(
                    f"task status is {row['status']!r}, expected {expected.value!r}"
                )
            updates = dict(fields)
            if "feedback" in updates:
                feedback = updates.pop("feedback")
                updates["feedback_json"] = (
                    None
                    if feedback is None
                    else json.dumps([f.model_dump() for f in feedback], ensure_ascii=False)
                )
            updates["status"] = new.value
            if bind_run and run_id is not None:
                updates["run_id"] = run_id
            self._set_task(conn, task_id, updates, now, allow_status=True)
            if run_id is not None and run_updates:
                self._set_run(conn, run_id, dict(run_updates), now)
            for event in events:
                self._insert_event(conn, row["project_id"], run_id, task_id, event, now)
        return self.get_task(task_id)

    def _set_task(
        self,
        conn: sqlite3.Connection,
        task_id: str,
        updates: Mapping[str, Any],
        now: datetime,
        *,
        allow_status: bool = False,
    ) -> None:
        allowed = _TASK_FIELDS | ({"status"} if allow_status else set())
        unknown = set(updates) - allowed
        if unknown:
            raise ValueError(f"unknown task fields: {sorted(unknown)}")
        columns = ", ".join(f"{name} = ?" for name in updates)
        values = [_db_value(v) for v in updates.values()]
        conn.execute(
            f"UPDATE tasks SET {columns}, updated_at = ? WHERE id = ?",  # noqa: S608 - allowlisted columns
            (*values, _ts(now), task_id),
        )

    def _resolve_dependencies(
        self, conn: sqlite3.Connection, project_id: str, refs: Sequence[str]
    ) -> list[str]:
        """Accept task ids or keys (``T1``) of the same project; return ids."""
        ids: list[str] = []
        for ref in refs:
            ref = ref.strip()
            if not ref:
                continue
            row = conn.execute(
                "SELECT id FROM tasks WHERE project_id = ? AND (id = ? OR key = ?)",
                (project_id, ref, ref.upper()),
            ).fetchone()
            if row is None:
                raise ValidationFailed(f"unknown dependency {ref!r}")
            if row["id"] not in ids:
                ids.append(row["id"])
        return ids

    def _dependency_map(self, conn: sqlite3.Connection, project_id: str) -> dict[str, set[str]]:
        deps: dict[str, set[str]] = {}
        for task_id, dep in conn.execute(
            "SELECT d.task_id, d.depends_on_task_id FROM task_dependencies d "
            "JOIN tasks t ON t.id = d.task_id WHERE t.project_id = ?",
            (project_id,),
        ):
            deps.setdefault(task_id, set()).add(dep)
        return deps

    def _keys(self, conn: sqlite3.Connection, ids: Sequence[str]) -> list[str]:
        keys = []
        for task_id in ids:
            row = conn.execute("SELECT key FROM tasks WHERE id = ?", (task_id,)).fetchone()
            keys.append(row["key"] if row else task_id)
        return keys

    # --- runs ---------------------------------------------------------------

    def create_run(
        self,
        project_id: str,
        *,
        settings: ProjectSettings,
        settings_version: int,
        limits: RunLimits,
        base_branch: str,
        base_sha: str,
        integration_branch: str,
        run_id: str | None = None,
        now: datetime | None = None,
    ) -> Run:
        now = now or utcnow()
        run_id = run_id or uuid.uuid4().hex[:12]
        snapshot = {"settings": settings.model_dump(), "settings_version": settings_version}
        try:
            with self._database.connect() as conn, _transaction(conn):
                conn.execute(
                    "INSERT INTO runs (id, project_id, state, control, settings_json, "
                    "limits_json, base_branch, base_sha, integration_branch, integration_sha, "
                    "started_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        run_id,
                        project_id,
                        RunState.RUNNING.value,
                        RunControl.NONE.value,
                        json.dumps(snapshot),
                        limits.model_dump_json(),
                        base_branch,
                        base_sha,
                        integration_branch,
                        base_sha,
                        _ts(now),
                        _ts(now),
                    ),
                )
                self._insert_event(
                    conn,
                    project_id,
                    run_id,
                    None,
                    EventIn(
                        "run_started",
                        f"run started on {integration_branch} from {base_branch} @ {base_sha}",
                        payload={"base_sha": base_sha, "integration_branch": integration_branch},
                    ),
                    now,
                )
        except sqlite3.IntegrityError as exc:
            if "runs.project_id" in str(exc):
                raise ConflictError("this project already has an open run") from exc
            raise StorageError(f"cannot create run: {exc}") from exc
        except sqlite3.Error as exc:
            raise StorageError(f"cannot create run: {exc}") from exc
        return self.get_run(run_id)

    def get_run(self, run_id: str) -> Run:
        with self._read() as conn:
            row = conn.execute("SELECT * FROM runs WHERE id = ?", (run_id,)).fetchone()
        if row is None:
            raise NotFoundError("run not found")
        return _run_from_row(row)

    def list_runs(self, project_id: str, limit: int = 20) -> list[Run]:
        with self._read() as conn:
            rows = conn.execute(
                "SELECT * FROM runs WHERE project_id = ? ORDER BY started_at DESC, rowid DESC "
                "LIMIT ?",
                (project_id, limit),
            ).fetchall()
        return [_run_from_row(row) for row in rows]

    def open_runs(self) -> list[Run]:
        with self._read() as conn:
            rows = conn.execute(
                "SELECT * FROM runs WHERE finished_at IS NULL ORDER BY started_at"
            ).fetchall()
        return [_run_from_row(row) for row in rows]

    def open_run_for_project(self, project_id: str) -> Run | None:
        with self._read() as conn:
            row = conn.execute(
                "SELECT * FROM runs WHERE project_id = ? AND finished_at IS NULL", (project_id,)
            ).fetchone()
        return None if row is None else _run_from_row(row)

    def last_finished_run(self, project_id: str) -> Run | None:
        with self._read() as conn:
            row = conn.execute(
                "SELECT * FROM runs WHERE project_id = ? AND finished_at IS NOT NULL "
                "ORDER BY finished_at DESC, rowid DESC LIMIT 1",
                (project_id,),
            ).fetchone()
        return None if row is None else _run_from_row(row)

    def update_run(
        self,
        run_id: str,
        *,
        events: Iterable[EventIn] = (),
        expected_state: RunState | None = None,
        now: datetime | None = None,
        **fields: Any,
    ) -> Run:
        now = now or utcnow()
        with self._tx() as conn:
            row = conn.execute(
                "SELECT project_id, state FROM runs WHERE id = ?", (run_id,)
            ).fetchone()
            if row is None:
                raise NotFoundError("run not found")
            if expected_state is not None and row["state"] != expected_state.value:
                raise ConflictError(f"run state is {row['state']!r}")
            if fields:
                self._set_run(conn, run_id, fields, now)
            for event in events:
                self._insert_event(conn, row["project_id"], run_id, None, event, now)
        return self.get_run(run_id)

    def _set_run(
        self, conn: sqlite3.Connection, run_id: str, updates: Mapping[str, Any], now: datetime
    ) -> None:
        unknown = set(updates) - _RUN_FIELDS
        if unknown:
            raise ValueError(f"unknown run fields: {sorted(unknown)}")
        columns = ", ".join(f"{name} = ?" for name in updates)
        values = [_db_value(v) for v in updates.values()]
        conn.execute(
            f"UPDATE runs SET {columns}, updated_at = ? WHERE id = ?",  # noqa: S608 - allowlisted columns
            (*values, _ts(now), run_id),
        )

    # --- agent calls --------------------------------------------------------

    def add_technical_retry(self, task_id: str, now: datetime | None = None) -> None:
        with self._tx() as conn:
            self._set_task(
                conn,
                task_id,
                {
                    "technical_retries": conn.execute(
                        "SELECT technical_retries + 1 FROM tasks WHERE id = ?", (task_id,)
                    ).fetchone()[0]
                },
                now or utcnow(),
            )

    # --- revisions, tests, reviews -----------------------------------------

    # --- sandbox verification ------------------------------------------------

    # --- model availability and quota observations ---------------------------

    # --- user messages to tasks/agents -----------------------------------------

    # --- plans --------------------------------------------------------------------

    # --- bulk task creation (imports, plans) --------------------------------------

    # --- Git finalization ---------------------------------------------------------

    # --- events, checkpoints, leases ----------------------------------------

    def add_event(
        self,
        project_id: str,
        event: EventIn,
        *,
        run_id: str | None = None,
        task_id: str | None = None,
        now: datetime | None = None,
    ) -> bool:
        """Store ``event``; return False if an event with the same dedup key exists."""
        with self._tx() as conn:
            return self._insert_event(conn, project_id, run_id, task_id, event, now)

    def _insert_event(
        self,
        conn: sqlite3.Connection,
        project_id: str,
        run_id: str | None,
        task_id: str | None,
        event: EventIn,
        now: datetime | None = None,
    ) -> bool:
        now = now or utcnow()
        key = event.dedup_key or f"auto:{uuid.uuid4().hex}"
        cursor = conn.execute(
            "INSERT OR IGNORE INTO events (project_id, run_id, task_id, dedup_key, type, message, "
            "payload_json, observed_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                project_id,
                run_id,
                task_id,
                key,
                event.type,
                event.message[:4000],
                json.dumps(dict(event.payload), ensure_ascii=False, default=str),
                _ts(now),
            ),
        )
        return cursor.rowcount == 1

    def events(
        self,
        *,
        project_id: str | None = None,
        run_id: str | None = None,
        task_id: str | None = None,
        after_id: int = 0,
        limit: int = 500,
    ) -> list[Event]:
        clauses, params = _filters(project_id=project_id, run_id=run_id, task_id=task_id)
        clauses += (" AND" if clauses else " WHERE") + " id > ?"
        with self._read() as conn:
            rows = conn.execute(
                f"SELECT * FROM events{clauses} ORDER BY id LIMIT ?",  # noqa: S608
                (*params, after_id, limit),
            ).fetchall()
        return [
            Event(
                id=int(row["id"]),
                project_id=row["project_id"],
                run_id=row["run_id"],
                task_id=row["task_id"],
                type=row["type"],
                message=row["message"],
                payload=json.loads(row["payload_json"]),
                observed_at=_dt(row["observed_at"]),
            )
            for row in rows
        ]

    def add_checkpoint(
        self, run_id: str, payload: Mapping[str, Any], now: datetime | None = None
    ) -> None:
        now = now or utcnow()
        with self._tx() as conn:
            conn.execute(
                "INSERT INTO checkpoints (run_id, payload_json, created_at) VALUES (?, ?, ?)",
                (run_id, json.dumps(dict(payload), default=str), _ts(now)),
            )

    def latest_checkpoint(self, run_id: str) -> dict[str, Any] | None:
        with self._read() as conn:
            row = conn.execute(
                "SELECT payload_json, created_at FROM checkpoints WHERE run_id = ? "
                "ORDER BY id DESC LIMIT 1",
                (run_id,),
            ).fetchone()
        if row is None:
            return None
        return {"created_at": row["created_at"], **json.loads(row["payload_json"])}

    def acquire_lease(
        self, scope: str, owner_id: str, ttl: timedelta, now: datetime | None = None
    ) -> tuple[bool, str | None]:
        """Take or renew ``scope``; return (acquired, previous owner if it had expired)."""
        now = now or utcnow()
        with self._tx() as conn:
            row = conn.execute("SELECT * FROM leases WHERE scope = ?", (scope,)).fetchone()
            previous: str | None = None
            if row is not None and row["owner_id"] != owner_id:
                if datetime.fromisoformat(row["expires_at"]) > now:
                    return False, None
                previous = row["owner_id"]
            conn.execute(
                "INSERT INTO leases (scope, owner_id, expires_at, heartbeat_at) "
                "VALUES (?, ?, ?, ?) ON CONFLICT (scope) DO UPDATE SET owner_id = excluded."
                "owner_id, expires_at = excluded.expires_at, heartbeat_at = excluded.heartbeat_at",
                (scope, owner_id, _ts(now + ttl), _ts(now)),
            )
        return True, previous

    def release_lease(self, scope: str, owner_id: str) -> None:
        with self._tx() as conn:
            conn.execute("DELETE FROM leases WHERE scope = ? AND owner_id = ?", (scope, owner_id))

    def lease_held(self, scope: str, owner_id: str, now: datetime | None = None) -> bool:
        """True if ``owner_id`` holds the unexpired lease ``scope``."""
        info = self.lease_info(scope)
        return (
            info is not None
            and info["owner_id"] == owner_id
            and datetime.fromisoformat(info["expires_at"]) > (now or utcnow())
        )

    def lease_info(self, scope: str) -> dict[str, Any] | None:
        with self._read() as conn:
            row = conn.execute("SELECT * FROM leases WHERE scope = ?", (scope,)).fetchone()
        return None if row is None else dict(row)


def _task_from_row(row: sqlite3.Row, deps: Sequence[str]) -> Task:
    feedback = None
    if row["feedback_json"]:
        feedback = [Finding.model_validate(f) for f in json.loads(row["feedback_json"])]
    return Task(
        id=row["id"],
        project_id=row["project_id"],
        key=row["key"],
        title=row["title"],
        description=row["description"],
        acceptance=row["acceptance"],
        priority=int(row["priority"]),
        position=int(row["position"]),
        status=TaskStatus(row["status"]),
        locked=bool(row["locked"]),
        attempt=int(row["attempt"]),
        correction_rounds=int(row["correction_rounds"]),
        technical_retries=int(row["technical_retries"]),
        run_id=row["run_id"],
        branch=row["branch"],
        worktree_path=row["worktree_path"],
        base_sha=row["base_sha"],
        head_sha=row["head_sha"],
        integrated_sha=row["integrated_sha"],
        feedback=feedback,
        status_reason=row["status_reason"],
        created_at=datetime.fromisoformat(row["created_at"]),
        updated_at=datetime.fromisoformat(row["updated_at"]),
        depends_on=tuple(deps),
    )


def _run_from_row(row: sqlite3.Row) -> Run:
    snapshot = json.loads(row["settings_json"])
    return Run(
        id=row["id"],
        project_id=row["project_id"],
        state=RunState(row["state"]),
        control=RunControl(row["control"]),
        settings=ProjectSettings.model_validate(snapshot["settings"]),
        settings_version=int(snapshot["settings_version"]),
        limits=RunLimits.model_validate_json(row["limits_json"]),
        base_branch=row["base_branch"],
        base_sha=row["base_sha"],
        integration_branch=row["integration_branch"],
        integration_sha=row["integration_sha"],
        active_task_id=row["active_task_id"],
        resume_at=_dt(row["resume_at"]),
        state_reason=row["state_reason"],
        tasks_completed=int(row["tasks_completed"]),
        started_at=datetime.fromisoformat(row["started_at"]),
        updated_at=datetime.fromisoformat(row["updated_at"]),
        finished_at=_dt(row["finished_at"]),
    )


# Names importable from this module before the split into record modules stay importable.
__all__ = [
    "MAX_TEXT",
    "MAX_TITLE",
    "AgentCallRecord",
    "ConflictError",
    "EngineStore",
    "EventIn",
    "NotFoundError",
    "ValidationFailed",
    "utcnow",
]
