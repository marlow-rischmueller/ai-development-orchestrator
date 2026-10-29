"""Unexpected adapter failures stay bounded and leave no call recorded as running.

An exception that is not an ``AgentError`` (an adapter bug, a file-system problem) used to
leave the agent call ``running`` and let the next tick start the agent again, without any
retry limit.
"""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest

from aido.agents.base import ReviewRequest, ReviewResult, WorkerRequest, WorkerResult
from aido.engine.planning import PlanningService
from aido.models import TaskStatus

from engine_helpers import Env, ScriptedReviewer, ScriptedWorker, make_env


class BrokenWorker(ScriptedWorker):
    """Fails with a non-AgentError for the first ``failures`` calls."""

    def __init__(self, failures: int, error: Exception) -> None:
        super().__init__()
        self.failures = failures
        self.error = error

    def implement(self, request: WorkerRequest) -> WorkerResult:
        if len(self.requests) < self.failures:
            self.requests.append(request)
            raise self.error
        return super().implement(request)


class BrokenReviewer(ScriptedReviewer):
    def review(self, request: ReviewRequest) -> ReviewResult:
        self.requests.append(request)
        raise KeyError("verdict")


def _drive(env: Env, run_id: str, key: str, max_ticks: int = 60) -> None:
    """Tick (moving the fake clock past every retry delay) until ``key`` leaves the run."""
    for _ in range(max_ticks):
        if env.task(key).status in (TaskStatus.BLOCKED, TaskStatus.COMPLETED):
            return
        run = env.store.get_run(run_id)
        if run.resume_at is not None and env.clock.now < run.resume_at:
            env.clock.now = run.resume_at + timedelta(seconds=1)
        env.orchestrator.tick(run_id)
    raise AssertionError(f"{key} is still {env.task(key).status}")


def test_an_unexpected_worker_error_is_a_bounded_technical_retry(tmp_path: Path) -> None:
    worker = BrokenWorker(failures=99, error=RuntimeError("adapter bug"))
    env = make_env(tmp_path, worker=worker, max_technical_retries=2)
    env.store.create_task(env.project_id, title="A", description="a", acceptance="-")
    run = env.orchestrator.start_run(env.project_id)

    _drive(env, run.id, "T1")

    task = env.task("T1")
    assert task.status is TaskStatus.BLOCKED
    assert "technical failure after 2 retries" in (task.status_reason or "")
    assert "adapter bug" in (task.status_reason or "")
    assert len(worker.requests) == 3  # first attempt plus exactly two retries
    calls = env.store.list_agent_calls(task_id=task.id)
    assert [c.status for c in calls] == ["failed"] * 3
    assert {c.error_category for c in calls} == {"tool_crash"}
    assert env.store.running_agent_call(task.id) is None


def test_an_unexpected_reviewer_error_is_a_bounded_technical_retry(tmp_path: Path) -> None:
    reviewer = BrokenReviewer()
    env = make_env(tmp_path, reviewer=reviewer, max_technical_retries=1)
    env.store.create_task(env.project_id, title="A", description="a", acceptance="-")
    run = env.orchestrator.start_run(env.project_id)

    _drive(env, run.id, "T1")

    task = env.task("T1")
    assert task.status is TaskStatus.BLOCKED
    assert "technical failure after 1 retries" in (task.status_reason or "")
    assert len(reviewer.requests) == 2
    reviews = [c for c in env.store.list_agent_calls(task_id=task.id) if c.role == "reviewer"]
    assert [c.status for c in reviews] == ["failed", "failed"]
    assert env.store.running_agent_call(task.id) is None
    # No approval can come from a failed review: nothing was integrated.
    assert env.store.get_run(run.id).integration_sha == run.integration_sha


def test_notes_of_a_failed_call_go_to_the_next_call(tmp_path: Path) -> None:
    worker = BrokenWorker(failures=1, error=OSError("disk full"))
    env = make_env(tmp_path, worker=worker)
    task = env.store.create_task(env.project_id, title="A", description="a", acceptance="-")
    env.store.add_message(task.id, "Bitte README nicht ändern")
    run = env.orchestrator.start_run(env.project_id)

    _drive(env, run.id, "T1")

    assert env.task("T1").status is TaskStatus.COMPLETED
    first, second = worker.requests
    assert first.user_notes == ("Bitte README nicht ändern",)
    assert second.user_notes == ("Bitte README nicht ändern",)
    statuses = [m["status"] for m in env.store.messages(task_id=task.id)]
    assert statuses == ["delivered_with_call"]


def test_an_unexpected_planner_error_fails_the_plan(tmp_path: Path) -> None:
    env = make_env(tmp_path)

    class BrokenPlanner:
        harness = "mock-planner"

        def plan(self, request: Any) -> Any:
            raise TypeError("unexpected plan shape")

    env.orchestrator._agents = lambda s: type(  # noqa: SLF001
        "S", (), {"worker": env.worker, "reviewer": env.reviewer, "planner": BrokenPlanner()}
    )()
    plan = PlanningService(env.orchestrator).start(env.project_id, "Baue X", wait=True)

    current = env.store.get_plan(plan["id"])
    assert current["status"] == "failed"
    assert "TypeError" in (current["error"] or "")
    assert current["finished_at"] is not None


def test_a_failing_clean_up_does_not_hide_the_call_failure(tmp_path: Path) -> None:
    from aido.storage.database import StorageError

    worker = BrokenWorker(failures=99, error=RuntimeError("adapter bug"))
    env = make_env(tmp_path, worker=worker, max_technical_retries=1)
    env.store.create_task(env.project_id, title="A", description="a", acceptance="-")

    def broken_return(call_id: str) -> None:
        raise StorageError("database is locked")

    env.store.return_messages = broken_return  # type: ignore[method-assign]
    run = env.orchestrator.start_run(env.project_id)

    _drive(env, run.id, "T1")

    task = env.task("T1")
    assert task.status is TaskStatus.BLOCKED
    assert len(worker.requests) == 2
    assert [c.status for c in env.store.list_agent_calls(task_id=task.id)] == ["failed"] * 2


def test_a_call_whose_outcome_was_not_saved_is_a_bounded_retry(tmp_path: Path) -> None:
    from aido.storage.database import StorageError

    worker = BrokenWorker(failures=1, error=RuntimeError("adapter bug"))
    env = make_env(tmp_path, worker=worker)
    env.store.create_task(env.project_id, title="A", description="a", acceptance="-")
    run = env.orchestrator.start_run(env.project_id)
    real_finish = env.store.finish_agent_call
    failures = []

    def finish_once_broken(call_id: str, **fields: Any) -> None:
        if not failures:
            failures.append(call_id)
            raise StorageError("disk I/O error")
        real_finish(call_id, **fields)

    env.store.finish_agent_call = finish_once_broken  # type: ignore[method-assign]
    env.orchestrator.tick(run.id)  # starts T1
    with pytest.raises(StorageError):
        env.orchestrator.tick(run.id)  # the worker fails and its outcome cannot be saved
    assert env.store.running_agent_call(env.task("T1").id) is not None

    _drive(env, run.id, "T1")

    task = env.task("T1")
    assert task.status is TaskStatus.COMPLETED
    assert len(worker.requests) == 2  # no extra start while the orphan was still "running"
    statuses = [c.status for c in env.store.list_agent_calls(task_id=task.id) if c.role == "worker"]
    assert statuses == ["interrupted", "done"]
    assert task.technical_retries == 0  # reset by the successful commit


def test_names_from_before_the_module_split_stay_importable() -> None:
    from aido.engine.scheduler import (  # noqa: F401
        HARNESS_LABELS,
        MAX_PLAUSIBLE_RESET,
        SELF_TEST_COMMAND,
        SELF_TEST_ENV,
        AgentFactory,
        AgentSet,
        Clock,
        GitFactory,
        Orchestrator,
        QualityStop,
        RunStartError,
        _reload_wanted,
        independence,
    )
    from aido.storage.engine import (  # noqa: F401
        MAX_TEXT,
        MAX_TITLE,
        AgentCallRecord,
        ConflictError,
        EngineStore,
        EventIn,
        NotFoundError,
        ValidationFailed,
        utcnow,
    )


def test_an_orphan_that_finished_meanwhile_is_not_overwritten(tmp_path: Path) -> None:
    from aido.storage.engine import ConflictError

    env = make_env(tmp_path)
    task = env.store.create_task(env.project_id, title="A", description="a", acceptance="-")
    run = env.orchestrator.start_run(env.project_id)
    env.orchestrator.tick(run.id)  # starts T1
    call, _ = env.store.start_agent_call(
        run_id=run.id,
        task_id=task.id,
        idempotency_key=f"{task.id}:a1:worker:n1",
        role="worker",
        harness="mock-worker",
        requested_model=None,
        effort=None,
    )
    snapshot = env.store.list_agent_calls(task_id=task.id)  # still says "running"
    env.store.finish_agent_call(call.id, status="done")  # ... but the call finished meanwhile
    with pytest.raises(ConflictError):
        env.orchestrator._close_orphaned_calls(snapshot)  # noqa: SLF001
    assert env.store.get_agent_call(call.id).status == "done"


def test_a_scheduler_that_lost_its_lease_takes_no_further_step(tmp_path: Path) -> None:
    from aido.engine.service import LEASE_SCOPE, LEASE_TTL

    env = make_env(tmp_path)
    env.store.create_task(env.project_id, title="A", description="a", acceptance="-")
    run = env.orchestrator.start_run(env.project_id)
    old = env.service()
    assert old._acquire()  # noqa: SLF001
    assert old.lease_is_mine()
    # The old process is suspended past its lease; another process takes over.
    env.store.acquire_lease(LEASE_SCOPE, old.owner_id, timedelta(seconds=-1))
    acquired, previous = env.store.acquire_lease(LEASE_SCOPE, "other-process", LEASE_TTL)
    assert acquired and previous == old.owner_id

    assert not old._tick_all()  # noqa: SLF001
    assert not old.holds_lease
    assert env.store.get_run(run.id).active_task_id is None  # T1 was not started
    assert env.task("T1").status is TaskStatus.QUEUED
    assert not env.orchestrator.tick(run.id, lease=(LEASE_SCOPE, old.owner_id))


def test_the_heartbeat_cancels_the_running_step_when_the_lease_is_gone(tmp_path: Path) -> None:
    from aido.engine.service import LEASE_SCOPE, LEASE_TTL

    env = make_env(tmp_path)
    old = env.service()
    assert old._acquire()  # noqa: SLF001
    env.store.acquire_lease(LEASE_SCOPE, old.owner_id, timedelta(seconds=-1))
    env.store.acquire_lease(LEASE_SCOPE, "other-process", LEASE_TTL)

    old._renew()  # noqa: SLF001

    assert old._cancel.is_set() and not old.holds_lease  # noqa: SLF001
    assert env.store.lease_info(LEASE_SCOPE)["owner_id"] == "other-process"


def test_a_takeover_during_an_admitted_tick_cannot_touch_the_new_owners_call(
    tmp_path: Path,
) -> None:
    from aido.engine.service import LEASE_SCOPE, LEASE_TTL

    env = make_env(tmp_path)
    task = env.store.create_task(env.project_id, title="A", description="a", acceptance="-")
    run = env.orchestrator.start_run(env.project_id)
    env.orchestrator.tick(run.id)  # starts T1
    old = env.service()
    assert old._acquire()  # noqa: SLF001
    # The call of the new lease holder, already running when the old process resumes.
    call, _ = env.store.start_agent_call(
        run_id=run.id,
        task_id=task.id,
        idempotency_key=f"{task.id}:a1:worker:n1",
        role="worker",
        harness="mock-worker",
        requested_model=None,
        effort=None,
    )
    real_list = env.store.list_agent_calls
    taken = []

    def takeover_then_list(*args: Any, **kwargs: Any) -> Any:
        if not taken:  # the lease moves after the tick was admitted
            taken.append(True)
            env.store.acquire_lease(LEASE_SCOPE, old.owner_id, timedelta(seconds=-1))
            env.store.acquire_lease(LEASE_SCOPE, "new-owner", LEASE_TTL)
        return real_list(*args, **kwargs)

    env.store.list_agent_calls = takeover_then_list  # type: ignore[method-assign]
    old._tick_all()  # noqa: SLF001

    assert env.store.get_agent_call(call.id).status == "running"
    assert env.task("T1").technical_retries == 0
    assert env.store.get_run(run.id).resume_at is None
    assert env.worker.requests == []


def test_the_synchronous_driver_reports_a_lost_lease_instead_of_idling(tmp_path: Path) -> None:
    from aido.engine.service import LEASE_SCOPE, LEASE_TTL

    env = make_env(tmp_path)
    env.store.create_task(env.project_id, title="A", description="a", acceptance="-")
    env.store.create_task(env.project_id, title="B", description="b", acceptance="-")
    env.orchestrator.start_run(env.project_id)
    service = env.service()
    real_implement = env.worker.implement

    def implement_and_lose_the_lease(request: WorkerRequest) -> WorkerResult:
        env.store.acquire_lease(LEASE_SCOPE, service.owner_id, timedelta(seconds=-1))
        env.store.acquire_lease(LEASE_SCOPE, "new-owner", LEASE_TTL)
        return real_implement(request)

    env.worker.implement = implement_and_lose_the_lease  # type: ignore[method-assign]
    with pytest.raises(RuntimeError, match="taken over"):
        service.run_until_idle()
    assert env.store.lease_info(LEASE_SCOPE)["owner_id"] == "new-owner"


def test_a_takeover_that_makes_the_loop_look_idle_is_still_reported(tmp_path: Path) -> None:
    from aido.engine.service import LEASE_SCOPE, LEASE_TTL

    env = make_env(tmp_path)
    env.store.create_task(env.project_id, title="A", description="a", acceptance="-")
    env.orchestrator.start_run(env.project_id)
    service = env.service()

    def refused_after_takeover(*args: Any, **kwargs: Any) -> bool:
        # The lease moves between the service's check and the tick's own check.
        env.store.acquire_lease(LEASE_SCOPE, service.owner_id, timedelta(seconds=-1))
        env.store.acquire_lease(LEASE_SCOPE, "new-owner", LEASE_TTL)
        return False

    env.orchestrator.tick = refused_after_takeover  # type: ignore[method-assign]
    with pytest.raises(RuntimeError, match="taken over"):
        service.run_until_idle()


def test_a_storage_error_at_the_final_lease_check_is_not_called_a_takeover(
    tmp_path: Path,
) -> None:
    from aido.storage.database import StorageError

    env = make_env(tmp_path)  # no open run: the final check is the only ownership read
    service = env.service()

    def unreadable(*args: Any, **kwargs: Any) -> bool:
        raise StorageError("database is locked")

    env.store.lease_held = unreadable  # type: ignore[method-assign]
    with pytest.raises(StorageError, match="locked"):
        service.run_until_idle()
