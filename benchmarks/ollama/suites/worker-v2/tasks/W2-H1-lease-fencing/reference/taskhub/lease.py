"""Named leases (locks with an expiry) stored next to the tasks.

Every successful ``acquire`` returns a fencing token that is strictly greater than every
token handed out before for the same name, so a former holder can be recognized and
refused after its lease expired and someone else took over.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path


class LeaseStore:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        with self._tx() as conn:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS leases (name TEXT PRIMARY KEY, owner TEXT NOT NULL, "
                "expires_at REAL NOT NULL)"
            )
            columns = {row[1] for row in conn.execute("PRAGMA table_info(leases)")}
            if "token" not in columns:
                conn.execute("ALTER TABLE leases ADD COLUMN token INTEGER NOT NULL DEFAULT 0")
            conn.execute(
                "CREATE TABLE IF NOT EXISTS lease_tokens (name TEXT PRIMARY KEY, "
                "last INTEGER NOT NULL)"
            )

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.path, timeout=30, isolation_level=None)

    @contextmanager
    def _tx(self) -> Iterator[sqlite3.Connection]:
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            yield conn
            conn.execute("COMMIT")
        except BaseException:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()

    def acquire(self, name: str, owner: str, ttl: float, now: float) -> int | None:
        """Fencing token if ``owner`` now holds ``name`` for ``ttl`` seconds, else None."""
        if ttl <= 0:
            raise ValueError("ttl must be positive")
        with self._tx() as conn:
            row = conn.execute("SELECT expires_at FROM leases WHERE name = ?", (name,)).fetchone()
            if row is not None and row[0] > now:
                return None
            last = conn.execute("SELECT last FROM lease_tokens WHERE name = ?", (name,)).fetchone()
            token = (last[0] if last else 0) + 1
            conn.execute(
                "INSERT OR REPLACE INTO lease_tokens (name, last) VALUES (?, ?)", (name, token)
            )
            conn.execute(
                "INSERT OR REPLACE INTO leases (name, owner, expires_at, token) "
                "VALUES (?, ?, ?, ?)",
                (name, owner, now + ttl, token),
            )
            return token

    def renew(self, name: str, token: int, ttl: float, now: float) -> bool:
        """Extend the lease, only for the current, not yet expired holder."""
        if ttl <= 0:
            raise ValueError("ttl must be positive")
        with self._tx() as conn:
            return (
                conn.execute(
                    "UPDATE leases SET expires_at = ? WHERE name = ? AND token = ? "
                    "AND expires_at > ?",
                    (now + ttl, name, token, now),
                ).rowcount
                == 1
            )

    def release(self, name: str, token: int) -> bool:
        """Give the lease back; a stale token (someone else took over) changes nothing."""
        with self._tx() as conn:
            return (
                conn.execute(
                    "DELETE FROM leases WHERE name = ? AND token = ?", (name, token)
                ).rowcount
                == 1
            )

    def holder(self, name: str, now: float) -> str | None:
        conn = self._connect()
        try:
            row = conn.execute(
                "SELECT owner FROM leases WHERE name = ? AND expires_at > ?", (name, now)
            ).fetchone()
        finally:
            conn.close()
        return row[0] if row else None
