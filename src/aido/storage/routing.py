"""Storage of routing outcomes, learned routing rules and per-task model exceptions."""

from __future__ import annotations

import json
import sqlite3
import uuid
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from datetime import datetime
from typing import Any

from aido.storage.database import Database, StorageError
from aido.storage.store_base import NotFoundError, _transaction, _ts, utcnow

RULE_STATES = ("active", "superseded", "disabled", "reset")


class RoutingStore:
    def __init__(self, database: Database) -> None:
        self._database = database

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

    # --- per-task exceptions ------------------------------------------------------------

    def task_routing(self, task_id: str) -> dict[str, Any]:
        with self._read() as conn:
            row = conn.execute("SELECT routing_json FROM tasks WHERE id = ?", (task_id,)).fetchone()
        if row is None:
            raise NotFoundError("task not found")
        return json.loads(row["routing_json"]) if row["routing_json"] else {}

    def set_task_routing(self, task_id: str, routing: Mapping[str, Any]) -> dict[str, Any]:
        with self._tx() as conn:
            updated = conn.execute(
                "UPDATE tasks SET routing_json = ?, updated_at = ? WHERE id = ?",
                (json.dumps(dict(routing)) if routing else None, _ts(utcnow()), task_id),
            ).rowcount
        if not updated:
            raise NotFoundError("task not found")
        return dict(routing)

    # --- outcomes -----------------------------------------------------------------------

    def add_outcome(
        self,
        *,
        project_id: str,
        task_id: str,
        run_id: str,
        attempt: int,
        role: str,
        harness: str,
        model: str,
        effort: str,
        level: int | None,
        task_class: str,
        selection: str,
        outcome: str,
        correction_rounds: int,
        tokens: int | None,
        offset: int = 0,
        now: datetime | None = None,
    ) -> bool:
        """Record how a task attempt ended for the model that did it; False if already known."""
        with self._tx() as conn:
            cursor = conn.execute(
                "INSERT OR IGNORE INTO routing_outcomes (project_id, task_id, run_id, attempt, "
                "role, harness, model, effort, level, rule_offset, task_class, selection, "
                "outcome, correction_rounds, tokens, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    project_id,
                    task_id,
                    run_id,
                    attempt,
                    role,
                    harness,
                    model,
                    effort,
                    level,
                    offset,
                    task_class,
                    selection,
                    outcome,
                    correction_rounds,
                    tokens,
                    _ts(now or utcnow()),
                ),
            )
        return cursor.rowcount == 1

    def outcomes(
        self,
        *,
        role: str | None = None,
        harness: str | None = None,
        task_class: str | None = None,
        since_id: int | None = None,
        limit: int = 500,
    ) -> list[dict[str, Any]]:
        clauses, params = [], []
        for column, value in (("role", role), ("harness", harness), ("task_class", task_class)):
            if value is not None:
                clauses.append(f"{column} = ?")
                params.append(value)
        if since_id is not None:
            clauses.append("id > ?")
            params.append(since_id)
        where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
        with self._read() as conn:
            rows = conn.execute(
                f"SELECT * FROM routing_outcomes{where} ORDER BY id DESC LIMIT ?",  # noqa: S608
                (*params, limit),
            ).fetchall()
        return [dict(row) for row in reversed(rows)]

    def last_outcome_id(self) -> int:
        with self._read() as conn:
            row = conn.execute("SELECT MAX(id) AS last FROM routing_outcomes").fetchone()
        return int(row["last"] or 0)

    # --- rules --------------------------------------------------------------------------

    def rules(self, *, status: str | None = None, limit: int = 200) -> list[dict[str, Any]]:
        where, params = ("WHERE status = ?", (status,)) if status else ("", ())
        with self._read() as conn:
            rows = conn.execute(
                f"SELECT * FROM routing_rules {where} ORDER BY created_at DESC, rowid DESC "  # noqa: S608
                "LIMIT ?",
                (*params, limit),
            ).fetchall()
        return [_rule(row) for row in rows]

    def latest_rule(self, role: str, harness: str, task_class: str) -> dict[str, Any] | None:
        """The newest rule record of a class, whatever its state (marks the evidence start)."""
        with self._read() as conn:
            row = conn.execute(
                "SELECT * FROM routing_rules WHERE role = ? AND harness = ? AND task_class = ? "
                "ORDER BY created_at DESC, rowid DESC LIMIT 1",
                (role, harness, task_class),
            ).fetchone()
        return _rule(row) if row else None

    def active_offset(self, role: str, harness: str, task_class: str) -> dict[str, Any] | None:
        with self._read() as conn:
            row = conn.execute(
                "SELECT * FROM routing_rules WHERE role = ? AND harness = ? AND task_class = ? "
                "AND status = 'active' ORDER BY created_at DESC, rowid DESC LIMIT 1",
                (role, harness, task_class),
            ).fetchone()
        return _rule(row) if row else None

    def add_rule(
        self,
        *,
        role: str,
        harness: str,
        task_class: str,
        delta: int,
        origin: str,
        reason: str,
        evidence: Mapping[str, Any],
        now: datetime | None = None,
    ) -> dict[str, Any]:
        """A new active rule for the class; the previous active one is superseded."""
        stamp = _ts(now or utcnow())
        rule_id = uuid.uuid4().hex[:12]
        with self._tx() as conn:
            conn.execute(
                "UPDATE routing_rules SET status = 'superseded', updated_at = ? WHERE role = ? "
                "AND harness = ? AND task_class = ? AND status = 'active'",
                (stamp, role, harness, task_class),
            )
            conn.execute(
                "INSERT INTO routing_rules (id, role, harness, task_class, delta, status, origin, "
                "reason, evidence_json, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, 'active', ?, ?, ?, ?, ?)",
                (
                    rule_id,
                    role,
                    harness,
                    task_class,
                    delta,
                    origin,
                    reason[:1000],
                    json.dumps(dict(evidence), ensure_ascii=False),
                    stamp,
                    stamp,
                ),
            )
            row = conn.execute("SELECT * FROM routing_rules WHERE id = ?", (rule_id,)).fetchone()
        return _rule(row)

    def set_rule_status(self, rule_id: str, status: str, now: datetime | None = None) -> None:
        if status not in RULE_STATES:
            raise ValueError(f"unknown rule state {status}")
        with self._tx() as conn:
            updated = conn.execute(
                "UPDATE routing_rules SET status = ?, updated_at = ? WHERE id = ?",
                (status, _ts(now or utcnow()), rule_id),
            ).rowcount
        if not updated:
            raise NotFoundError("rule not found")


def _rule(row: sqlite3.Row) -> dict[str, Any]:
    data = dict(row)
    data["evidence"] = json.loads(data.pop("evidence_json") or "{}")
    return data
