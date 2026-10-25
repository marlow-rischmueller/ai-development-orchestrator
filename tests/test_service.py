"""Background scheduler service: thread mode, stop-now cancellation and lease handling."""

from __future__ import annotations

import threading
import time
from datetime import timedelta
from pathlib import Path

from aido.agents.base import AgentError, WorkerRequest, WorkerResult
from aido.engine.service import LEASE_SCOPE, SchedulerService
from aido.models import ErrorCategory, RunState, TaskStatus

from engine_helpers import ScriptedWorker, make_env


class BlockingWorker(ScriptedWorker):
    """Simulates a long agent process that only ends when it is cancelled."""

    def __init__(self) -> None:
        super().__init__()
        self.started = threading.Event()
        self.block = True

    def implement(self, request: WorkerRequest) -> WorkerResult:
        if self.block:
            self.started.set()
            if request.cancel.wait(30):
                raise AgentError(ErrorCategory.CANCELLED, "stopped")
            raise AssertionError("worker was never cancelled")
        return super().implement(request)


def wait_for(predicate, timeout: float = 30.0) -> bool:  # noqa: ANN001
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.1)
    return False


def test_background_service_stop_now_cancels_running_worker(tmp_path: Path) -> None:
    worker = BlockingWorker()
    env = make_env(tmp_path, worker=worker)
    env.store.create_task(env.project_id, title="A", description="a", acceptance="-")
    run = env.orchestrator.start_run(env.project_id)
    service = SchedulerService(env.orchestrator, idle_seconds=0.1)
    service.start()
    try:
        assert worker.started.wait(30)
        env.orchestrator.control(run.id, "stop")
        assert wait_for(lambda: env.store.get_run(run.id).state is RunState.STOPPED)
        assert env.task("T1").status is TaskStatus.IMPLEMENTING
        worker.block = False
        env.orchestrator.control(run.id, "resume")
        service.wake()
        assert wait_for(lambda: env.task("T1").status is TaskStatus.COMPLETED)
        assert wait_for(lambda: env.store.get_run(run.id).state is RunState.COMPLETED)
    finally:
        service.stop()
    calls = [c.status for c in env.store.list_agent_calls(run_id=run.id) if c.role == "worker"]
    assert calls == ["cancelled", "done"]
    assert env.store.lease_info(LEASE_SCOPE) is None  # released on shutdown


def test_second_process_waits_for_live_lease(tmp_path: Path) -> None:
    env = make_env(tmp_path)
    first = SchedulerService(env.orchestrator)
    second = SchedulerService(env.orchestrator)
    assert env.store.acquire_lease(LEASE_SCOPE, first.owner_id, timedelta(seconds=90))[0]
    assert not env.store.acquire_lease(LEASE_SCOPE, second.owner_id, timedelta(seconds=90))[0]
    # An expired lease (dead process) is taken over.
    env.store.acquire_lease(LEASE_SCOPE, first.owner_id, timedelta(seconds=-1))
    acquired, previous = env.store.acquire_lease(
        LEASE_SCOPE, second.owner_id, timedelta(seconds=90)
    )
    assert acquired and previous == first.owner_id
