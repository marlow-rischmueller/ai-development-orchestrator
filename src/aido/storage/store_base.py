"""Shared basics of the task-engine store: errors, small records and SQL helpers.

Re-exported by :mod:`aido.storage.engine`, which is the module to import from.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from aido.storage.database import StorageError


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


MAX_TEXT = 20_000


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
