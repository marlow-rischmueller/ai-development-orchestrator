"""Background scheduler loop with a database lease.

Exactly one process drives runs: the holder of the ``scheduler`` lease. The
lease expires if the holder dies, so a restarted ``aido serve`` takes over,
marks interrupted agent calls and continues every open run from its
persisted state. A watcher thread renews the lease during long agent calls
and turns a "stop now" request into cancellation of the running process.
"""

from __future__ import annotations

import contextlib
import ctypes
import logging
import os
import socket
import sys
import threading
import time
import uuid
from datetime import timedelta
from typing import Any

from aido.engine.scheduler import Orchestrator
from aido.models import RunControl, RunState
from aido.storage.database import StorageError, data_operation

logger = logging.getLogger("aido.scheduler")

LEASE_SCOPE = "scheduler"
LEASE_TTL = timedelta(seconds=90)
HEARTBEAT_SECONDS = 15.0
STOP_POLL_SECONDS = 2.0
IDLE_SECONDS = 2.0
# SetThreadExecutionState flags: keep the system (not the display) awake while set.
_ES_CONTINUOUS = 0x80000000
_ES_SYSTEM_REQUIRED = 0x00000001


def _set_keep_awake(enabled: bool) -> bool:
    """Ask Windows not to sleep while a run is active; a no-op elsewhere."""
    if sys.platform != "win32":
        return False
    flags = _ES_CONTINUOUS | (_ES_SYSTEM_REQUIRED if enabled else 0)
    try:
        return bool(ctypes.windll.kernel32.SetThreadExecutionState(flags))  # type: ignore[attr-defined]
    except (AttributeError, OSError):
        return False


class SchedulerService:
    def __init__(
        self,
        orchestrator: Orchestrator,
        *,
        idle_seconds: float = IDLE_SECONDS,
        keep_awake: bool = False,
        planning: Any = None,  # aido.engine.planning.PlanningService
    ) -> None:
        self.orchestrator = orchestrator
        self.store = orchestrator.store
        # Started here after a usage reset, so waiting plans continue without the user.
        self.planning = planning
        self._keep_awake = keep_awake
        self.keeping_awake = False
        self.owner_id = f"{socket.gethostname()}:{os.getpid()}:{uuid.uuid4().hex[:8]}"
        self._idle = idle_seconds
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._cancel = threading.Event()
        self._thread: threading.Thread | None = None
        self._watcher: threading.Thread | None = None
        self.holds_lease = False
        self.last_error: str | None = None

    def start(self) -> None:
        self._thread = threading.Thread(target=self._loop, name="aido-scheduler", daemon=True)
        self._watcher = threading.Thread(target=self._watch, name="aido-watch", daemon=True)
        self._thread.start()
        self._watcher.start()

    def wake(self) -> None:
        self._wake.set()

    def stop(self, timeout: float = 30.0) -> None:
        """Stop the loop; a running agent call is cancelled and repeated on next start."""
        self._stop.set()
        self._cancel.set()
        self._wake.set()
        for thread in (self._thread, self._watcher):
            if thread is not None:
                thread.join(timeout)
        if self.holds_lease:
            with contextlib.suppress(StorageError):
                self.orchestrator.store.release_lease(LEASE_SCOPE, self.owner_id)

    def run_until_idle(self, max_ticks: int = 10_000) -> int:
        """Synchronous driver for CLI and tests: tick until nothing changes.

        A heartbeat renews the lease during long steps; losing it to another process raises
        instead of looking like "nothing left to do".
        """
        if not self._acquire():
            raise RuntimeError("another AIDO process holds the scheduler lease")
        stop = threading.Event()
        heartbeat = threading.Thread(
            target=self._watch, args=(stop,), name="aido-watch-sync", daemon=True
        )
        heartbeat.start()
        ticks = 0
        try:
            while ticks < max_ticks and self._tick_all():
                ticks += 1
            # Asked again: a takeover between two checks can end the loop like "idle". A storage
            # error here stays a storage error (it does not prove a takeover).
            if not self.orchestrator.store.lease_held(LEASE_SCOPE, self.owner_id):
                raise RuntimeError("the scheduler lease was taken over by another process")
        finally:
            stop.set()
            heartbeat.join()
            self.orchestrator.store.release_lease(LEASE_SCOPE, self.owner_id)
            self.holds_lease = False
        return ticks

    @data_operation
    def _acquire(self) -> bool:
        store = self.orchestrator.store
        acquired, previous = store.acquire_lease(LEASE_SCOPE, self.owner_id, LEASE_TTL)
        if acquired and not self.holds_lease:
            if previous:
                logger.warning("taking over the scheduler lease from %s", previous)
            # Whatever was "running" belongs to a process that no longer holds the lease.
            self.orchestrator.recover()
        self.holds_lease = acquired
        return acquired

    def lease_is_mine(self) -> bool:
        """True while this service still holds an unexpired scheduler lease.

        A process that was suspended longer than the lease lasts may meanwhile have lost it to
        another AIDO process; from then on it must not take further steps.
        """
        try:
            if self.orchestrator.store.lease_held(LEASE_SCOPE, self.owner_id):
                return True
        except StorageError:
            return False
        if self.holds_lease:
            logger.error("the scheduler lease is no longer held by this process; pausing steps")
            self.holds_lease = False
        return False

    def _renew(self) -> None:
        """Heartbeat; if another process holds the lease now, cancel the running step."""
        acquired, _ = self.orchestrator.store.acquire_lease(LEASE_SCOPE, self.owner_id, LEASE_TTL)
        if not acquired:
            logger.error("lost the scheduler lease to another process; cancelling the running step")
            self.holds_lease = False
            self._cancel.set()

    def _tick_all(self) -> bool:
        progressed = False
        for run in self.orchestrator.store.open_runs():
            if self._stop.is_set():
                break
            self._cancel.clear()
            try:
                if not self.lease_is_mine():
                    break
                progressed |= self.orchestrator.tick(
                    run.id, self._cancel, lease=(LEASE_SCOPE, self.owner_id)
                )
            except StorageError as exc:
                self.last_error = str(exc)
                logger.error("storage error while processing run %s: %s", run.id, exc)
            except Exception as exc:  # keep the scheduler alive; the state stays persisted
                self.last_error = f"{type(exc).__name__}: {exc}"
                logger.exception("unexpected error while processing run %s", run.id)
        return progressed

    def _loop(self) -> None:
        try:
            while not self._stop.is_set():
                try:
                    if not self._acquire():
                        self._stop.wait(5)
                        continue
                    self._update_keep_awake()
                    progressed = self._tick_all()
                    if self.planning is not None:
                        progressed |= bool(self.planning.resume_due())
                except StorageError as exc:
                    self.last_error = str(exc)
                    logger.error("scheduler storage error: %s", exc)
                    progressed = False
                if not progressed:
                    self._wake.wait(self._idle)
                    self._wake.clear()
        finally:
            if self.keeping_awake:
                _set_keep_awake(False)
                self.keeping_awake = False

    def _update_keep_awake(self) -> None:
        if not self._keep_awake:
            return
        busy = any(
            r.state in (RunState.RUNNING, RunState.WAITING_LIMIT, RunState.WAITING_PROVIDER)
            for r in self.orchestrator.store.open_runs()
        )
        if busy != self.keeping_awake:
            self.keeping_awake = _set_keep_awake(busy) and busy

    def _watch(self, stop: threading.Event | None = None) -> None:
        store = self.orchestrator.store
        stop = stop or self._stop
        last_renewal = time.monotonic()  # the lease was just acquired
        while not stop.wait(STOP_POLL_SECONDS):
            try:
                now = time.monotonic()
                if self.holds_lease and now - last_renewal >= HEARTBEAT_SECONDS:
                    self._renew()
                    last_renewal = now
                if any(r.control is RunControl.STOP_NOW for r in store.open_runs()):
                    self._cancel.set()
            except StorageError as exc:
                logger.error("scheduler heartbeat failed: %s", exc)
