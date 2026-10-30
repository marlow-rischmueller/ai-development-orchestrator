"""Named leases (locks with an expiry) stored next to the tasks."""

from __future__ import annotations

import sqlite3
from pathlib import Path


class LeaseStore:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        conn = self._connect()
        try:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS leases (name TEXT PRIMARY KEY, owner TEXT NOT NULL, "
                "expires_at REAL NOT NULL)"
            )
        finally:
            conn.close()

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.path, timeout=10, isolation_level=None)

    def acquire(self, name: str, owner: str, ttl: float, now: float) -> bool:
        """Take the lease ``name`` for ``ttl`` seconds unless someone else holds it."""
        conn = self._connect()
        try:
            row = conn.execute("SELECT expires_at FROM leases WHERE name = ?", (name,)).fetchone()
            if row is not None and row[0] > now:
                return False
            conn.execute(
                "INSERT OR REPLACE INTO leases (name, owner, expires_at) VALUES (?, ?, ?)",
                (name, owner, now + ttl),
            )
            return True
        finally:
            conn.close()

    def release(self, name: str) -> None:
        conn = self._connect()
        try:
            conn.execute("DELETE FROM leases WHERE name = ?", (name,))
        finally:
            conn.close()
