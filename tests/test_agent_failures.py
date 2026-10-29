"""Unexpected adapter failures stay bounded and leave no call recorded as running.

An exception that is not an ``AgentError`` (an adapter bug, a file-system problem) used to
leave the agent call ``running`` and let the next tick start the agent again, without any
retry limit.
"""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path
from typing import Any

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
