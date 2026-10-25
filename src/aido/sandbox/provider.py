"""The sandbox as the orchestrator sees it: verified status plus a test runner."""

from __future__ import annotations

import threading
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Protocol

from aido.sandbox.backend import CodexSandbox
from aido.sandbox.verify import SandboxVerification, verify_sandbox

MAX_VERIFICATION_AGE = timedelta(hours=6)


class SandboxStore(Protocol):
    def add_sandbox_check(
        self, backend: str, ok: bool, summary: str, details: dict[str, Any], checked_at: datetime
    ) -> None: ...

    def latest_sandbox_check(self, backend: str) -> dict[str, Any] | None: ...


class SandboxProvider:
    """Verifies the sandbox on demand and caches the result in the database."""

    def __init__(
        self,
        store: SandboxStore,
        work_dir: Path,
        sandbox: CodexSandbox | None = None,
        *,
        verifier: Callable[[CodexSandbox, Path], SandboxVerification] = verify_sandbox,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        max_age: timedelta = MAX_VERIFICATION_AGE,
    ) -> None:
        self.store = store
        self.work_dir = work_dir
        self.sandbox = sandbox or CodexSandbox()
        self._verifier = verifier
        self._clock = clock
        self._max_age = max_age
        self._lock = threading.Lock()

    @property
    def name(self) -> str:
        return self.sandbox.name

    def latest(self) -> dict[str, Any] | None:
        return self.store.latest_sandbox_check(self.sandbox.name)

    def verify_now(self) -> dict[str, Any]:
        with self._lock:
            self.work_dir.mkdir(parents=True, exist_ok=True)
            result = self._verifier(self.sandbox, self.work_dir)
            details = result.to_json()
            self.store.add_sandbox_check(
                self.sandbox.name, result.ok, result.summary, details, result.checked_at
            )
        latest = self.latest()
        assert latest is not None  # noqa: S101 - just written
        return latest

    def ensure_verified(self) -> dict[str, Any]:
        """The latest verification, renewed when it is old or failed."""
        latest = self.latest()
        if (
            latest is None
            or not latest["ok"]
            or self._clock() - latest["checked_at"] > self._max_age
        ):
            latest = self.verify_now()
        return latest
