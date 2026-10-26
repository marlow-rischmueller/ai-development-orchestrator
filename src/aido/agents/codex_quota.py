"""Codex subscription usage without a model call.

The Codex CLI ships an app server (``codex app-server``, JSON-RPC over stdio)
that the Codex IDE integrations use. Its ``account/rateLimits/read`` request
returns the ChatGPT plan's usage windows (5 hours and one week) with the used
percentage and the reset time, exactly as Codex itself shows them. No prompt
is sent and no tokens are used.

AIDO only *reads* these values. It never calls any request that changes the
account (for example consuming a "rate limit reset credit"), and it keeps only
the window numbers - no account id, no credit details.
"""

from __future__ import annotations

import json
import queue
import subprocess
import threading
import time
from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from typing import Any

from aido.agents.process import LaunchError, kill_tree, resolve_command, sanitized_env

READ_METHOD = "account/rateLimits/read"
_WINDOW_NAMES = {300: "five_hour", 10080: "seven_day"}


def window_name(minutes: Any) -> str:
    if isinstance(minutes, int) and minutes in _WINDOW_NAMES:
        return _WINDOW_NAMES[minutes]
    return f"{minutes}_min" if isinstance(minutes, int) else "unknown"


def normalize(result: Mapping[str, Any]) -> dict[str, Any] | None:
    """The ``account/rateLimits/read`` result in AIDO's quota snapshot format."""
    limits = result.get("rateLimits")
    if not isinstance(limits, Mapping):
        return None
    reached = limits.get("rateLimitReachedType")
    blocked = bool(reached) or result.get("ordinaryUsageAllowed") is False
    windows: dict[str, dict[str, Any]] = {}
    for key in ("primary", "secondary"):
        window = limits.get(key)
        if not isinstance(window, Mapping):
            continue
        used = window.get("usedPercent")
        resets = window.get("resetsAt")
        utilization = used / 100 if isinstance(used, int | float) else None
        windows[window_name(window.get("windowDurationMins"))] = {
            "utilization": utilization,
            "status": "rejected" if utilization is not None and utilization >= 1 else "allowed",
            "resets_at": (
                datetime.fromtimestamp(resets, UTC).isoformat()
                if isinstance(resets, int | float)
                else None
            ),
        }
    if not windows:
        return None
    return {
        "status": "rejected" if blocked else "allowed",
        "limit_type": str(reached) if reached else None,
        "plan": limits.get("planType"),
        "windows": windows,
        "source": "codex app-server",
    }


class CodexQuotaReader:
    """Reads Codex usage through ``codex app-server``; caches it for ``max_age`` seconds."""

    def __init__(
        self,
        *,
        command: Callable[[], list[str]] | None = None,
        env: Mapping[str, str] | None = None,
        timeout: float = 20.0,
        max_age: float = 60.0,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        self._command = command or (lambda: resolve_command("codex"))
        self._env = env
        self._timeout = timeout
        self._max_age = max_age
        self._monotonic = monotonic
        self._cached: tuple[float, dict[str, Any] | None] | None = None
        self._lock = threading.Lock()
        self.last_error: str | None = None

    def read(self, *, fresh: bool = False) -> dict[str, Any] | None:
        with self._lock:
            now = self._monotonic()
            if not fresh and self._cached and now - self._cached[0] < self._max_age:
                return self._cached[1]
            try:
                snapshot = self._query()
                self.last_error = None
            except (LaunchError, OSError, ValueError, TimeoutError) as exc:
                snapshot = None
                self.last_error = str(exc)[:300]
            self._cached = (now, snapshot)
            return snapshot

    def _query(self) -> dict[str, Any] | None:
        argv = [*self._command(), "app-server"]
        proc = subprocess.Popen(  # noqa: S603 - fixed argv, no shell
            argv,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            env=sanitized_env(self._env),
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        lines: queue.Queue[bytes] = queue.Queue()

        def pump() -> None:
            assert proc.stdout is not None  # noqa: S101
            for line in proc.stdout:
                lines.put(line)
            lines.put(b"")

        threading.Thread(target=pump, daemon=True).start()
        try:
            assert proc.stdin is not None  # noqa: S101
            for message in (
                {
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "initialize",
                    "params": {"clientInfo": {"name": "aido", "version": "1"}},
                },
                {"jsonrpc": "2.0", "method": "initialized"},
                {"jsonrpc": "2.0", "id": 2, "method": READ_METHOD},
            ):
                proc.stdin.write((json.dumps(message) + "\n").encode())
            proc.stdin.flush()
            deadline = self._monotonic() + self._timeout
            while True:
                remaining = deadline - self._monotonic()
                if remaining <= 0:
                    raise TimeoutError("codex app-server did not answer in time")
                try:
                    line = lines.get(timeout=remaining)
                except queue.Empty as exc:
                    raise TimeoutError("codex app-server did not answer in time") from exc
                if not line:
                    raise ValueError("codex app-server ended without an answer")
                try:
                    message = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if message.get("id") != 2:
                    continue
                if "error" in message:
                    raise ValueError(f"codex app-server: {message['error']}")
                result = message.get("result")
                return normalize(result) if isinstance(result, Mapping) else None
        finally:
            kill_tree(proc)  # type: ignore[arg-type]
