"""Persistent registry of local Git projects."""

from __future__ import annotations

import sqlite3
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from aido.storage.database import Database, StorageError


class DuplicateProjectError(StorageError):
    """Raised when a working tree is already registered."""


@dataclass(frozen=True)
class Project:
    id: str
    name: str
    local_path: Path
    created_at: datetime


class ProjectStore:
    """Reads and writes project records; touches only the AIDO database."""

    def __init__(self, database: Database) -> None:
        self._database = database

    def list(self) -> list[Project]:
        with self._database.connect() as conn:
            try:
                rows = conn.execute(
                    "SELECT id, name, local_path, created_at FROM projects "
                    "ORDER BY name COLLATE NOCASE, created_at"
                ).fetchall()
            except sqlite3.Error as exc:
                raise StorageError(f"cannot read projects: {exc}") from exc
        return [_from_row(row) for row in rows]

    def add(self, name: str, local_path: Path, now: datetime | None = None) -> Project:
        project = Project(
            id=uuid.uuid4().hex,
            name=name,
            local_path=local_path,
            created_at=(now or datetime.now(UTC)).replace(microsecond=0),
        )
        with self._database.connect() as conn:
            try:
                conn.execute(
                    "INSERT INTO projects (id, name, local_path, created_at) VALUES (?, ?, ?, ?)",
                    (
                        project.id,
                        project.name,
                        str(project.local_path),
                        project.created_at.isoformat(),
                    ),
                )
            except sqlite3.IntegrityError as exc:
                if _is_duplicate_path(exc):
                    raise DuplicateProjectError("this repository is already registered") from exc
                raise StorageError(f"cannot save project: {exc}") from exc
            except sqlite3.Error as exc:
                raise StorageError(f"cannot save project: {exc}") from exc
        return project


def _is_duplicate_path(exc: sqlite3.IntegrityError) -> bool:
    """Only the UNIQUE constraint on ``projects.local_path`` means "already registered"."""
    return (
        exc.sqlite_errorcode == sqlite3.SQLITE_CONSTRAINT_UNIQUE
        and str(exc) == "UNIQUE constraint failed: projects.local_path"
    )


def _from_row(row: sqlite3.Row) -> Project:
    return Project(
        id=row["id"],
        name=row["name"],
        local_path=Path(row["local_path"]),
        created_at=datetime.fromisoformat(row["created_at"]),
    )
