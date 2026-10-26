"""Persistence for the task engine: tasks, dependencies, runs and their evidence.

Every state change of a task is a compare-and-set on its current status inside
one ``BEGIN IMMEDIATE`` transaction, together with the events that describe
it. Events carry a unique ``dedup_key`` so a repeated notification of the same
fact (same task, attempt, run and event type) is stored only once.
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from collections.abc import Iterable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from aido.models import (
    ACTIVE_TASK_STATUSES,
    Event,
    Finding,
    ProjectSettings,
    ReviewRecord,
    Run,
    RunControl,
    RunLimits,
    RunState,
    Task,
    TaskStatus,
    TestRecord,
    Verdict,
)
from aido.storage.database import Database, StorageError

MAX_TITLE = 200
MAX_TEXT = 20_000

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


class NotFoundError(StorageError):
    """The referenced record does not exist."""


class ConflictError(StorageError):
    """The record changed concurrently or the request contradicts its state."""


class ValidationFailed(StorageError):
    """Input is structurally fine but violates a domain rule (e.g. a dependency cycle)."""


@dataclass(frozen=True)
class EventIn:
    type: str
    message: str
    dedup_key: str | None = None
    payload: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class AgentCallRecord:
    id: str
    run_id: str
    task_id: str
    idempotency_key: str
    role: str
    harness: str
    requested_model: str | None
    observed_model: str | None
    effort: str | None
    session_id: str | None
    status: str
    error_category: str | None
    error_detail: str | None
    exit_code: int | None
    log_path: str | None
    started_at: datetime
    finished_at: datetime | None
    kind: str | None = None
    stream_path: str | None = None
    usage: dict[str, Any] | None = None
    duration_seconds: float | None = None
    routing: dict[str, Any] | None = None  # aido.engine.routing.Decision.to_json()


def utcnow() -> datetime:
    return datetime.now(UTC)


def _ts(value: datetime | None) -> str | None:
    if value is None:
        return None
    return value.astimezone(UTC).isoformat(timespec="seconds")


def _dt(value: str | None) -> datetime | None:
    return None if value is None else datetime.fromisoformat(value)


@contextmanager
def _transaction(conn: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise


class EngineStore:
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

    def start_agent_call(
        self,
        *,
        run_id: str,
        task_id: str,
        idempotency_key: str,
        role: str,
        harness: str,
        requested_model: str | None,
        effort: str | None,
        session_id: str | None = None,
        log_path: str | None = None,
        kind: str | None = None,
        stream_path: str | None = None,
        routing: Mapping[str, Any] | None = None,
        now: datetime | None = None,
    ) -> tuple[AgentCallRecord, bool]:
        """Insert a ``running`` call unless the key exists; return (record, created)."""
        now = now or utcnow()
        with self._tx() as conn:
            existing = conn.execute(
                "SELECT * FROM agent_calls WHERE idempotency_key = ?", (idempotency_key,)
            ).fetchone()
            if existing is not None:
                return _call_from_row(existing), False
            call_id = uuid.uuid4().hex
            conn.execute(
                "INSERT INTO agent_calls (id, run_id, task_id, idempotency_key, role, harness, "
                "requested_model, effort, session_id, status, log_path, started_at, kind, "
                "stream_path, routing_json) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'running', ?, ?, ?, "
                "?, ?)",
                (
                    call_id,
                    run_id,
                    task_id,
                    idempotency_key,
                    role,
                    harness,
                    requested_model,
                    effort,
                    session_id,
                    log_path,
                    _ts(now),
                    kind,
                    stream_path,
                    json.dumps(dict(routing), ensure_ascii=False) if routing else None,
                ),
            )
            row = conn.execute("SELECT * FROM agent_calls WHERE id = ?", (call_id,)).fetchone()
        return _call_from_row(row), True

    def finish_agent_call(
        self,
        call_id: str,
        *,
        status: str,
        observed_model: str | None = None,
        session_id: str | None = None,
        error_category: str | None = None,
        error_detail: str | None = None,
        exit_code: int | None = None,
        usage: Mapping[str, Any] | None = None,
        duration_seconds: float | None = None,
        now: datetime | None = None,
    ) -> None:
        now = now or utcnow()
        with self._tx() as conn:
            conn.execute(
                "UPDATE agent_calls SET status = ?, observed_model = COALESCE(?, observed_model), "
                "session_id = COALESCE(?, session_id), error_category = ?, error_detail = ?, "
                "exit_code = ?, finished_at = ?, usage_json = COALESCE(?, usage_json), "
                "duration_seconds = COALESCE(?, duration_seconds) WHERE id = ?",
                (
                    status,
                    observed_model,
                    session_id,
                    error_category,
                    (error_detail or "")[:2000] or None,
                    exit_code,
                    _ts(now),
                    json.dumps(dict(usage)) if usage else None,
                    duration_seconds,
                    call_id,
                ),
            )

    def get_agent_call(self, call_id: str) -> AgentCallRecord:
        with self._read() as conn:
            row = conn.execute("SELECT * FROM agent_calls WHERE id = ?", (call_id,)).fetchone()
        if row is None:
            raise NotFoundError("agent call not found")
        return _call_from_row(row)

    def running_agent_call(self, task_id: str) -> AgentCallRecord | None:
        with self._read() as conn:
            row = conn.execute(
                "SELECT * FROM agent_calls WHERE task_id = ? AND status = 'running' "
                "ORDER BY started_at DESC, rowid DESC LIMIT 1",
                (task_id,),
            ).fetchone()
        return None if row is None else _call_from_row(row)

    def interrupt_running_calls(self, now: datetime | None = None) -> list[AgentCallRecord]:
        """Mark calls left ``running`` by a dead scheduler as ``interrupted``."""
        now = now or utcnow()
        with self._tx() as conn:
            rows = conn.execute("SELECT * FROM agent_calls WHERE status = 'running'").fetchall()
            conn.execute(
                "UPDATE agent_calls SET status = 'interrupted', error_category = 'tool_crash', "
                "error_detail = 'scheduler stopped while the call was running', finished_at = ? "
                "WHERE status = 'running'",
                (_ts(now),),
            )
        return [_call_from_row(row) for row in rows]

    def list_agent_calls(
        self, run_id: str | None = None, task_id: str | None = None
    ) -> list[AgentCallRecord]:
        clauses, params = _filters(run_id=run_id, task_id=task_id)
        with self._read() as conn:
            rows = conn.execute(
                f"SELECT * FROM agent_calls{clauses} ORDER BY started_at, rowid",  # noqa: S608
                params,
            ).fetchall()
        return [_call_from_row(row) for row in rows]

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

    def add_revision(
        self,
        *,
        task_id: str,
        run_id: str,
        attempt: int,
        kind: str,
        base_sha: str,
        head_sha: str,
        branch: str,
        now: datetime | None = None,
    ) -> None:
        now = now or utcnow()
        with self._tx() as conn:
            conn.execute(
                "INSERT OR IGNORE INTO revisions (id, task_id, run_id, attempt, kind, base_sha, "
                "head_sha, branch, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    uuid.uuid4().hex,
                    task_id,
                    run_id,
                    attempt,
                    kind,
                    base_sha,
                    head_sha,
                    branch,
                    _ts(now),
                ),
            )

    def list_revisions(self, task_id: str) -> list[dict[str, Any]]:
        with self._read() as conn:
            rows = conn.execute(
                "SELECT * FROM revisions WHERE task_id = ? ORDER BY attempt", (task_id,)
            ).fetchall()
        return [dict(row) for row in rows]

    def add_test_execution(
        self,
        *,
        task_id: str,
        run_id: str,
        sha: str,
        command_id: str,
        argv: Sequence[str],
        status: str,
        exit_code: int | None,
        log_path: str | None,
        started_at: datetime,
        finished_at: datetime,
        origin: str = "tests",
        summary: str = "",
    ) -> TestRecord:
        record_id = uuid.uuid4().hex
        with self._tx() as conn:
            conn.execute(
                "INSERT INTO test_executions (id, task_id, run_id, sha, command_id, argv_json, "
                "status, exit_code, log_path, started_at, finished_at, origin, summary) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    record_id,
                    task_id,
                    run_id,
                    sha,
                    command_id,
                    json.dumps(list(argv)),
                    status,
                    exit_code,
                    log_path,
                    _ts(started_at),
                    _ts(finished_at),
                    origin,
                    summary[:2000],
                ),
            )
        return self.test_executions(task_id=task_id, record_id=record_id)[0]

    def test_executions(
        self,
        *,
        task_id: str | None = None,
        run_id: str | None = None,
        sha: str | None = None,
        record_id: str | None = None,
    ) -> list[TestRecord]:
        clauses, params = _filters(task_id=task_id, run_id=run_id, sha=sha, id=record_id)
        with self._read() as conn:
            rows = conn.execute(
                f"SELECT * FROM test_executions{clauses} ORDER BY finished_at, rowid",  # noqa: S608
                params,
            ).fetchall()
        return [_test_from_row(row) for row in rows]

    def add_review(
        self,
        *,
        task_id: str,
        run_id: str,
        attempt: int,
        reviewer_role: str,
        harness: str,
        requested_model: str | None,
        observed_model: str | None,
        effort: str | None,
        session_id: str | None,
        reviewed_sha: str,
        verdict: Verdict,
        summary: str,
        findings: Sequence[Finding],
        profile: str,
        settings_version: int,
        independence: str = "separate-provider",
        requested_checks: Sequence[str] = (),
        context_complete: bool | None = None,
        missing_context: Sequence[str] = (),
        coverage: Mapping[str, Any] | None = None,
        now: datetime | None = None,
    ) -> ReviewRecord:
        now = now or utcnow()
        record_id = uuid.uuid4().hex
        with self._tx() as conn:
            conn.execute(
                "INSERT INTO reviews (id, task_id, run_id, attempt, reviewer_role, harness, "
                "requested_model, observed_model, effort, session_id, reviewed_sha, verdict, "
                "summary, findings_json, profile, settings_version, created_at, independence, "
                "requested_checks_json, context_complete, missing_context_json, coverage_json) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    record_id,
                    task_id,
                    run_id,
                    attempt,
                    reviewer_role,
                    harness,
                    requested_model,
                    observed_model,
                    effort,
                    session_id,
                    reviewed_sha,
                    verdict.value,
                    summary[:MAX_TEXT],
                    json.dumps([f.model_dump() for f in findings], ensure_ascii=False),
                    profile,
                    settings_version,
                    _ts(now),
                    independence,
                    json.dumps(list(requested_checks)),
                    None if context_complete is None else int(context_complete),
                    json.dumps(list(missing_context)[:20], ensure_ascii=False),
                    json.dumps(dict(coverage), ensure_ascii=False) if coverage else None,
                ),
            )
        return self.reviews(record_id=record_id)[0]

    def reviews(
        self,
        *,
        task_id: str | None = None,
        run_id: str | None = None,
        sha: str | None = None,
        record_id: str | None = None,
    ) -> list[ReviewRecord]:
        clauses, params = _filters(task_id=task_id, run_id=run_id, reviewed_sha=sha, id=record_id)
        with self._read() as conn:
            rows = conn.execute(
                f"SELECT * FROM reviews{clauses} ORDER BY created_at, rowid",  # noqa: S608
                params,
            ).fetchall()
        return [_review_from_row(row) for row in rows]

    # --- sandbox verification ------------------------------------------------

    def add_sandbox_check(
        self, backend: str, ok: bool, summary: str, details: Mapping[str, Any], checked_at: datetime
    ) -> None:
        with self._tx() as conn:
            conn.execute(
                "INSERT INTO sandbox_checks (backend, ok, summary, details_json, checked_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (
                    backend,
                    int(ok),
                    summary,
                    json.dumps(dict(details), default=str),
                    _ts(checked_at),
                ),
            )

    def latest_sandbox_check(self, backend: str) -> dict[str, Any] | None:
        with self._read() as conn:
            row = conn.execute(
                "SELECT * FROM sandbox_checks WHERE backend = ? ORDER BY id DESC LIMIT 1",
                (backend,),
            ).fetchone()
        if row is None:
            return None
        return {
            "backend": row["backend"],
            "ok": bool(row["ok"]),
            "summary": row["summary"],
            "details": json.loads(row["details_json"]),
            "checked_at": datetime.fromisoformat(row["checked_at"]),
        }

    # --- model availability and quota observations ---------------------------

    def add_model_check(
        self,
        harness: str,
        model: str,
        effort: str | None,
        ok: bool,
        observed: str | None,
        detail: str,
        now: datetime | None = None,
    ) -> None:
        with self._tx() as conn:
            conn.execute(
                "INSERT INTO model_checks (harness, model, effort, ok, observed_model, detail, "
                "checked_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (harness, model, effort, int(ok), observed, detail[:500], _ts(now or utcnow())),
            )

    def model_evidence(self) -> dict[tuple[str, str], dict[str, Any]]:
        """Per (harness, model): last successful use/check, last failed check."""
        evidence: dict[tuple[str, str], dict[str, Any]] = {}
        with self._read() as conn:
            for row in conn.execute(
                "SELECT harness, requested_model, MAX(finished_at) AS at, "
                "MAX(observed_model) AS observed FROM agent_calls "
                "WHERE status = 'done' AND requested_model IS NOT NULL "
                "AND harness IN ('claude-code', 'codex-cli') GROUP BY harness, requested_model"
            ):
                evidence[(row["harness"], row["requested_model"])] = {
                    "last_ok_at": row["at"],
                    "observed": row["observed"],
                }
            for row in conn.execute("SELECT * FROM model_checks ORDER BY id"):
                entry = evidence.setdefault((row["harness"], row["model"]), {})
                if row["ok"]:
                    if (entry.get("last_ok_at") or "") < row["checked_at"]:
                        entry["last_ok_at"] = row["checked_at"]
                    entry["observed"] = row["observed_model"] or entry.get("observed")
                else:
                    entry["last_failed_at"] = row["checked_at"]
                    entry["detail"] = row["detail"]
        return evidence

    def add_quota_snapshot(
        self, harness: str, data: Mapping[str, Any], now: datetime | None = None
    ) -> None:
        with self._tx() as conn:
            conn.execute(
                "INSERT INTO quota_snapshots (harness, data_json, observed_at) VALUES (?, ?, ?)",
                (harness, json.dumps(dict(data), default=str), _ts(now or utcnow())),
            )
            conn.execute(
                "DELETE FROM quota_snapshots WHERE harness = ? AND id NOT IN (SELECT id FROM "
                "quota_snapshots WHERE harness = ? ORDER BY id DESC LIMIT 50)",
                (harness, harness),
            )

    def latest_quota(self, harness: str) -> dict[str, Any] | None:
        with self._read() as conn:
            row = conn.execute(
                "SELECT data_json, observed_at FROM quota_snapshots WHERE harness = ? "
                "ORDER BY id DESC LIMIT 1",
                (harness,),
            ).fetchone()
        if row is None:
            return None
        return {"observed_at": row["observed_at"], **json.loads(row["data_json"])}

    # --- user messages to tasks/agents -----------------------------------------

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

    # --- plans --------------------------------------------------------------------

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

    # --- bulk task creation (imports, plans) --------------------------------------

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

    # --- Git finalization ---------------------------------------------------------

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

    def lease_info(self, scope: str) -> dict[str, Any] | None:
        with self._read() as conn:
            row = conn.execute("SELECT * FROM leases WHERE scope = ?", (scope,)).fetchone()
        return None if row is None else dict(row)


def _find_cycle(deps: Mapping[str, set[str]]) -> list[str] | None:
    """Return one dependency cycle as a list of ids (first == last), or None."""
    white, grey, black = 0, 1, 2
    color: dict[str, int] = {}
    stack: list[str] = []

    def visit(node: str) -> list[str] | None:
        color[node] = grey
        stack.append(node)
        for nxt in sorted(deps.get(node, ())):
            state = color.get(nxt, white)
            if state == grey:
                return [*stack[stack.index(nxt) :], nxt]
            if state == white:
                found = visit(nxt)
                if found:
                    return found
        stack.pop()
        color[node] = black
        return None

    for start in sorted(deps):
        if color.get(start, white) == white:
            found = visit(start)
            if found:
                return found
    return None


def _filters(**values: str | None) -> tuple[str, tuple[str, ...]]:
    parts = [(f"{name} = ?", value) for name, value in values.items() if value is not None]
    if not parts:
        return "", ()
    return " WHERE " + " AND ".join(p for p, _ in parts), tuple(v for _, v in parts)


def _db_value(value: Any) -> Any:
    if isinstance(value, datetime):
        return _ts(value)
    if isinstance(value, bool):
        return int(value)
    if hasattr(value, "value") and isinstance(value.value, str):  # StrEnum
        return value.value
    return value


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


def _call_from_row(row: sqlite3.Row) -> AgentCallRecord:
    return AgentCallRecord(
        id=row["id"],
        run_id=row["run_id"],
        task_id=row["task_id"],
        idempotency_key=row["idempotency_key"],
        role=row["role"],
        harness=row["harness"],
        requested_model=row["requested_model"],
        observed_model=row["observed_model"],
        effort=row["effort"],
        session_id=row["session_id"],
        status=row["status"],
        error_category=row["error_category"],
        error_detail=row["error_detail"],
        exit_code=row["exit_code"],
        log_path=row["log_path"],
        started_at=datetime.fromisoformat(row["started_at"]),
        finished_at=_dt(row["finished_at"]),
        kind=row["kind"],
        stream_path=row["stream_path"],
        usage=json.loads(row["usage_json"]) if row["usage_json"] else None,
        duration_seconds=row["duration_seconds"],
        routing=json.loads(row["routing_json"]) if row["routing_json"] else None,
    )


def _test_from_row(row: sqlite3.Row) -> TestRecord:
    return TestRecord(
        id=row["id"],
        task_id=row["task_id"],
        run_id=row["run_id"],
        sha=row["sha"],
        command_id=row["command_id"],
        argv=json.loads(row["argv_json"]),
        status=row["status"],
        exit_code=row["exit_code"],
        log_path=row["log_path"],
        started_at=datetime.fromisoformat(row["started_at"]),
        finished_at=datetime.fromisoformat(row["finished_at"]),
        origin=row["origin"],
        summary=row["summary"],
    )


def _review_from_row(row: sqlite3.Row) -> ReviewRecord:
    return ReviewRecord(
        id=row["id"],
        task_id=row["task_id"],
        run_id=row["run_id"],
        attempt=int(row["attempt"]),
        reviewer_role=row["reviewer_role"],
        harness=row["harness"],
        requested_model=row["requested_model"],
        observed_model=row["observed_model"],
        effort=row["effort"],
        session_id=row["session_id"],
        reviewed_sha=row["reviewed_sha"],
        verdict=Verdict(row["verdict"]),
        summary=row["summary"],
        findings=[Finding.model_validate(f) for f in json.loads(row["findings_json"])],
        profile=row["profile"],
        settings_version=int(row["settings_version"]),
        created_at=datetime.fromisoformat(row["created_at"]),
        independence=row["independence"],
        requested_checks=tuple(json.loads(row["requested_checks_json"])),
        context_complete=None if row["context_complete"] is None else bool(row["context_complete"]),
        missing_context=tuple(json.loads(row["missing_context_json"])),
        coverage=json.loads(row["coverage_json"]) if row["coverage_json"] else None,
    )


def _plan_from_row(row: sqlite3.Row) -> dict[str, Any]:
    data = dict(row)
    for name in ("result", "usage", "applied_keys", "routing"):
        raw = data.pop(f"{name}_json")
        data[name] = json.loads(raw) if raw else None
    return data
