"""End-to-end behaviour of the task engine with mock agents and real temporary Git repos."""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path

import pytest

from aido.agents.base import AgentError
from aido.engine.scheduler import RunStartError
from aido.engine.service import SchedulerService
from aido.models import ErrorCategory, RunLimits, RunState, TaskStatus
from aido.storage.engine import ConflictError, ValidationFailed

from engine_helpers import (
    FakeTestRunner,
    ScriptedReviewer,
    ScriptedWorker,
    git,
    make_env,
)


def add_three_tasks(env, *, t1_description: str = "Create the first module.") -> None:  # noqa: ANN001
    store = env.store
    store.create_task(
        env.project_id,
        title="First package",
        description=t1_description,
        acceptance="File exists.",
        priority=1,
    )
    store.create_task(
        env.project_id,
        title="Second package (depends on T1)",
        description="Build on T1.",
        acceptance="Uses T1.",
        priority=1,
        depends_on=["T1"],
    )
    store.create_task(
        env.project_id,
        title="Third package (depends on T2)",
        description="Build on T2.",
        acceptance="Uses T2.",
        priority=1,
        depends_on=["T2"],
    )


def started_order(env) -> list[str]:  # noqa: ANN001
    keys = {t.id: t.key for t in env.store.list_tasks(env.project_id)}
    return [
        keys[e.task_id]
        for e in env.store.events(project_id=env.project_id)
        if e.type == "task_started"
    ]


def test_three_dependent_tasks_run_automatically_with_one_correction(tmp_path: Path) -> None:
    env = make_env(tmp_path)
    add_three_tasks(env, t1_description="Create module. [mock-review:changes=1]")
    main_before = git(env.repo, "rev-parse", "main")

    run = env.orchestrator.start_run(env.project_id)
    env.run_all()

    run = env.store.get_run(run.id)
    assert run.state is RunState.COMPLETED
    assert run.tasks_completed == 3
    tasks = {t.key: t for t in env.store.list_tasks(env.project_id)}
    assert all(t.status is TaskStatus.COMPLETED for t in tasks.values())
    assert started_order(env) == ["T1", "T2", "T3"]

    # T1: one review rejection -> one consolidated correction -> new SHA -> approved.
    t1 = tasks["T1"]
    assert t1.correction_rounds == 1
    reviews = env.store.reviews(task_id=t1.id)
    assert [r.verdict.value for r in reviews] == ["changes_requested", "approved"]
    assert reviews[0].reviewed_sha != reviews[1].reviewed_sha == t1.head_sha
    assert len(env.worker.requests) == 4  # T1 twice, T2, T3
    correction = env.worker.requests[1]
    assert correction.kind == "correct" and len(correction.feedback) == 1

    # Dependencies: each task starts from the integration head that contains its dependency.
    assert tasks["T2"].base_sha == t1.integrated_sha
    assert tasks["T3"].base_sha == tasks["T2"].integrated_sha
    assert git(env.repo, "rev-parse", run.integration_branch) == tasks["T3"].head_sha
    # The base branch is never touched.
    assert git(env.repo, "rev-parse", "main") == main_before
    assert git(env.repo, "branch", "--show-current") == "main"

    # Tests ran once per revision, each on the exact reviewed commit.
    tested = [t.sha for t in env.store.test_executions(run_id=run.id)]
    assert tested == [
        r.head_sha
        for k in ("T1", "T2", "T3")
        for r in [*map(_Rev, env.store.list_revisions(tasks[k].id))]
    ]

    report = env.tmp / "data" / "reports" / run.id / "run-report.md"
    assert report.is_file()
    text = report.read_text(encoding="utf-8")
    assert "T1: First package - completed" in text
    assert "changes_requested" in text


class _Rev:
    def __init__(self, row: dict) -> None:
        self.head_sha = row["head_sha"]


def test_correction_limit_blocks_task_and_its_dependents(tmp_path: Path) -> None:
    env = make_env(tmp_path, max_correction_rounds=2)
    env.store.create_task(
        env.project_id,
        title="Never good",
        description="[mock-review:changes=9]",
        acceptance="-",
        priority=1,
    )
    env.store.create_task(
        env.project_id,
        title="Dependent",
        description="d",
        acceptance="-",
        priority=1,
        depends_on=["T1"],
    )
    env.store.create_task(
        env.project_id, title="Independent", description="i", acceptance="-", priority=2
    )
    run = env.orchestrator.start_run(env.project_id)
    env.run_all()

    tasks = {t.key: t for t in env.store.list_tasks(env.project_id)}
    assert tasks["T1"].status is TaskStatus.BLOCKED
    assert tasks["T1"].correction_rounds == 2
    assert "after 2 correction round(s)" in (tasks["T1"].status_reason or "")
    # Exactly three reviews (initial + 2 corrections), no fourth correction.
    assert len(env.store.reviews(task_id=tasks["T1"].id)) == 3
    assert tasks["T2"].status is TaskStatus.QUEUED  # never started
    assert tasks["T3"].status is TaskStatus.COMPLETED  # independent work continues
    run = env.store.get_run(run.id)
    assert run.state is RunState.COMPLETED
    assert "T2" in (run.state_reason or "")
    # Nothing of T1 reached the integration branch.
    assert git(env.repo, "rev-parse", run.integration_branch) == tasks["T3"].head_sha
    assert not _is_ancestor(env.repo, tasks["T1"].head_sha, run.integration_branch)


def _is_ancestor(repo: Path, a: str | None, b: str) -> bool:
    import subprocess

    exe = __import__("shutil").which("git")
    return (
        subprocess.run(  # noqa: S603
            [exe, "-C", str(repo), "merge-base", "--is-ancestor", str(a), b], check=False
        ).returncode
        == 0
    )


def test_failing_tests_trigger_correction_without_review(tmp_path: Path) -> None:
    attempts: list[Path] = []

    def fail_first(cwd: Path) -> bool:
        attempts.append(cwd)
        return len(attempts) == 1

    env = make_env(tmp_path, tests=FakeTestRunner(fail_for=fail_first))
    env.store.create_task(env.project_id, title="A", description="a", acceptance="-")
    env.orchestrator.start_run(env.project_id)
    env.run_all()
    task = env.task("T1")
    assert task.status is TaskStatus.COMPLETED
    assert task.correction_rounds == 1
    # The failing commit was never sent to the reviewer.
    assert len(env.reviewer.requests) == 1
    assert env.worker.requests[1].feedback[0].title.startswith("approved test command")


def test_missing_reviewer_never_approves(tmp_path: Path) -> None:
    reviewer = ScriptedReviewer(always_fail=AgentError(ErrorCategory.TOOL_CRASH, "codex crashed"))
    env = make_env(tmp_path, reviewer=reviewer, max_technical_retries=2)
    env.store.create_task(env.project_id, title="A", description="a", acceptance="-")
    env.store.create_task(
        env.project_id, title="B", description="b", acceptance="-", depends_on=["T1"]
    )
    run = env.orchestrator.start_run(env.project_id)
    for _ in range(50):
        env.run_all()
        env.clock.advance(hours=1)  # let technical backoffs elapse
    a, b = env.task("T1"), env.task("T2")
    assert a.status is TaskStatus.BLOCKED
    assert "technical failure" in (a.status_reason or "")
    assert b.status is TaskStatus.QUEUED
    assert env.store.reviews(task_id=a.id) == []
    run = env.store.get_run(run.id)
    assert git(env.repo, "rev-parse", run.integration_branch) == run.base_sha
    # Technical retries never consumed correction rounds.
    assert a.correction_rounds == 0


def test_rate_limit_waits_without_calls_and_resumes_same_task(tmp_path: Path) -> None:
    env = make_env(tmp_path)
    reset = env.clock.now + timedelta(hours=3)
    env.worker.errors = [
        AgentError(ErrorCategory.RATE_LIMIT, "usage limit reached", reset_at=reset)
    ]
    env.store.create_task(env.project_id, title="A", description="a", acceptance="-")
    run = env.orchestrator.start_run(env.project_id)
    env.run_all()

    run = env.store.get_run(run.id)
    assert run.state is RunState.WAITING_LIMIT
    assert run.resume_at == reset
    assert len(env.worker.requests) == 1
    env.clock.advance(hours=2)
    env.run_all()
    assert len(env.worker.requests) == 1  # no polling before the reset
    env.clock.advance(hours=1, minutes=1)
    env.run_all()
    task = env.task("T1")
    assert task.status is TaskStatus.COMPLETED
    assert task.attempt == 1  # resumed, not re-created
    assert env.store.get_run(run.id).state is RunState.COMPLETED
    assert len([e for e in env.store.events(run_id=run.id) if e.type == "task_started"]) == 1


def test_unknown_limit_reset_uses_conservative_backoff(tmp_path: Path) -> None:
    env = make_env(tmp_path)
    env.reviewer.errors = [AgentError(ErrorCategory.WEEKLY_LIMIT, "weekly limit")]
    env.store.create_task(env.project_id, title="A", description="a", acceptance="-")
    run = env.orchestrator.start_run(env.project_id)
    env.run_all()
    run = env.store.get_run(run.id)
    assert run.state is RunState.WAITING_LIMIT
    assert run.resume_at - env.clock.now >= timedelta(hours=6)
    env.clock.advance(hours=7)
    env.run_all()
    task = env.task("T1")
    assert task.status is TaskStatus.COMPLETED
    assert len(env.worker.requests) == 1  # the worker did not re-implement


def test_auth_problem_needs_user_and_resume_continues(tmp_path: Path) -> None:
    env = make_env(tmp_path)
    env.worker.errors = [AgentError(ErrorCategory.AUTH_EXPIRED, "not logged in")]
    env.store.create_task(env.project_id, title="A", description="a", acceptance="-")
    run = env.orchestrator.start_run(env.project_id)
    env.run_all()
    assert env.store.get_run(run.id).state is RunState.NEEDS_USER
    env.run_all()
    assert len(env.worker.requests) == 1
    env.orchestrator.control(run.id, "resume")
    env.run_all()
    assert env.task("T1").status is TaskStatus.COMPLETED


def test_restart_after_crash_mid_worker_does_not_duplicate(tmp_path: Path) -> None:
    env = make_env(tmp_path)
    env.store.create_task(env.project_id, title="A", description="a", acceptance="-")
    run = env.orchestrator.start_run(env.project_id)
    assert env.orchestrator.tick(run.id)  # starts T1 (worktree + branch)
    task = env.task("T1")
    assert task.status is TaskStatus.IMPLEMENTING
    # Simulate a process that died while the worker call was running.
    env.store.start_agent_call(
        run_id=run.id,
        task_id=task.id,
        idempotency_key=f"{task.id}:a1:worker:n1",
        role="worker",
        harness="mock-worker",
        requested_model=None,
        effort=None,
    )
    (Path(task.worktree_path) / "partial.txt").write_text("half done\n", encoding="utf-8")

    SchedulerService(env.orchestrator).run_until_idle()  # new process: recovers, continues

    task = env.task("T1")
    assert task.status is TaskStatus.COMPLETED
    calls = env.store.list_agent_calls(task_id=task.id)
    assert [c.status for c in calls if c.role == "worker"] == ["interrupted", "done"]
    assert len([e for e in env.store.events(run_id=run.id) if e.type == "task_started"]) == 1
    assert len(env.store.list_revisions(task.id)) == 1
    # Partial work from the crashed attempt was kept and committed, not thrown away.
    files = git(env.repo, "show", "--name-only", "--format=", task.head_sha)
    assert "partial.txt" in files


def test_duplicate_ticks_and_events_are_idempotent(tmp_path: Path) -> None:
    env = make_env(tmp_path)
    env.store.create_task(
        env.project_id, title="A", description="[mock-review:changes=1]", acceptance="-"
    )
    run = env.orchestrator.start_run(env.project_id)
    while env.task("T1").status is not TaskStatus.CHANGES_REQUESTED:
        env.orchestrator.tick(run.id)
    task = env.task("T1")
    # A late duplicate "review finished" transition is rejected by the status CAS.
    with pytest.raises(ConflictError):
        env.store.transition_task(task.id, TaskStatus.REVIEWING, TaskStatus.CHANGES_REQUESTED)
    events = [e for e in env.store.events(run_id=run.id) if e.type == "changes_requested"]
    assert len(events) == 1
    env.run_all()
    assert env.task("T1").status is TaskStatus.COMPLETED
    assert len([e for e in env.store.events(run_id=run.id) if e.type == "correction_started"]) == 1


def test_moved_branch_invalidates_review_of_old_sha(tmp_path: Path) -> None:
    env = make_env(tmp_path)
    env.store.create_task(env.project_id, title="A", description="a", acceptance="-")
    run = env.orchestrator.start_run(env.project_id)
    while env.task("T1").status is not TaskStatus.APPROVED:
        env.orchestrator.tick(run.id)
    task = env.task("T1")
    # Someone commits H2 on the task branch after H was approved.
    worktree = Path(task.worktree_path)
    (worktree / "sneaky.txt").write_text("x\n", encoding="utf-8")
    git(worktree, "add", "-A")
    git(worktree, "commit", "-q", "-m", "unreviewed change")
    env.run_all()
    task = env.task("T1")
    assert task.status is TaskStatus.BLOCKED
    assert "not the reviewed commit" in (task.status_reason or "")
    run = env.store.get_run(run.id)
    assert git(env.repo, "rev-parse", run.integration_branch) == run.base_sha


def test_pause_stop_and_resume_controls(tmp_path: Path) -> None:
    env = make_env(tmp_path)
    add_three_tasks(env)
    run = env.orchestrator.start_run(env.project_id)
    env.orchestrator.tick(run.id)
    env.orchestrator.control(run.id, "pause")
    env.orchestrator.tick(run.id)
    assert env.store.get_run(run.id).state is RunState.PAUSED
    calls_before = len(env.worker.requests)
    env.run_all()
    assert len(env.worker.requests) == calls_before

    env.orchestrator.control(run.id, "resume")
    env.orchestrator.control(run.id, "stop-after-current")
    env.run_all()
    run_now = env.store.get_run(run.id)
    assert run_now.state is RunState.STOPPED
    assert [t.status for t in env.store.list_tasks(env.project_id)] == [
        TaskStatus.COMPLETED,
        TaskStatus.QUEUED,
        TaskStatus.QUEUED,
    ]
    env.orchestrator.control(run.id, "resume")
    env.run_all()
    assert env.store.get_run(run.id).state is RunState.COMPLETED


def test_stop_now_cancels_and_step_is_repeated(tmp_path: Path) -> None:
    env = make_env(tmp_path)
    env.worker.errors = [AgentError(ErrorCategory.CANCELLED, "stopped")]
    env.store.create_task(env.project_id, title="A", description="a", acceptance="-")
    run = env.orchestrator.start_run(env.project_id)
    env.orchestrator.tick(run.id)
    env.orchestrator.control(run.id, "stop")
    env.orchestrator.tick(run.id)  # worker call is "cancelled" by the stop
    run = env.store.get_run(run.id)
    assert run.state is RunState.STOPPED
    assert env.task("T1").status is TaskStatus.IMPLEMENTING
    env.orchestrator.control(run.id, "resume")
    env.run_all()
    assert env.task("T1").status is TaskStatus.COMPLETED
    assert env.task("T1").technical_retries == 0


def test_time_window_prevents_new_tasks(tmp_path: Path) -> None:
    env = make_env(tmp_path)
    env.store.create_task(env.project_id, title="A", description="a", acceptance="-")
    # 20:00 UTC = 21:00 Berlin (CET after the 2026-10-25 switch); window 22:00-06:00.
    limits = RunLimits(window_start="22:00", window_end="06:00")
    run = env.orchestrator.start_run(env.project_id, limits)
    env.run_all()
    run = env.store.get_run(run.id)
    assert run.state is RunState.WAITING_WINDOW
    assert run.resume_at.isoformat() == "2026-10-25T21:00:00+00:00"
    assert env.worker.requests == []
    env.clock.advance(hours=1)
    env.run_all()
    assert env.task("T1").status is TaskStatus.COMPLETED


def test_max_tasks_limit_stops_run(tmp_path: Path) -> None:
    env = make_env(tmp_path)
    add_three_tasks(env)
    run = env.orchestrator.start_run(env.project_id, RunLimits(max_tasks=2))
    env.run_all()
    run = env.store.get_run(run.id)
    assert run.state is RunState.COMPLETED
    assert run.tasks_completed == 2
    assert "maximum of 2" in (run.state_reason or "")


def test_run_start_requires_tests_and_trust(tmp_path: Path) -> None:
    env = make_env(tmp_path, test_command_id=None)
    with pytest.raises(RunStartError, match="Testbefehl"):
        env.orchestrator.start_run(env.project_id)
    env2 = make_env(tmp_path / "b", trusted_local_code=False)
    with pytest.raises(RunStartError, match="vertrauenswürdig"):
        env2.orchestrator.start_run(env2.project_id)
    env3 = make_env(tmp_path / "c", isolation="sandbox")
    with pytest.raises(RunStartError, match="keine Sandbox"):
        env3.orchestrator.start_run(env3.project_id)


def test_real_mode_refuses_api_keys(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    env = make_env(tmp_path, agent_mode="real", allow_real=True)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-should-never-be-logged")
    with pytest.raises(RunStartError) as excinfo:
        env.orchestrator.start_run(env.project_id)
    assert "ANTHROPIC_API_KEY" in str(excinfo.value)
    assert "sk-ant" not in str(excinfo.value)
    env_off = make_env(tmp_path / "b", agent_mode="real", allow_real=False)
    monkeypatch.delenv("ANTHROPIC_API_KEY")
    with pytest.raises(RunStartError, match="ausgeschaltet"):
        env_off.orchestrator.start_run(env_off.project_id)


def test_second_open_run_is_rejected(tmp_path: Path) -> None:
    env = make_env(tmp_path)
    env.orchestrator.start_run(env.project_id)
    with pytest.raises(RunStartError, match="läuft bereits"):
        env.orchestrator.start_run(env.project_id)


def test_next_run_continues_from_unmerged_integration_head(tmp_path: Path) -> None:
    env = make_env(tmp_path)
    env.store.create_task(env.project_id, title="A", description="a", acceptance="-")
    first = env.orchestrator.start_run(env.project_id)
    env.run_all()
    first = env.store.get_run(first.id)
    env.store.create_task(
        env.project_id, title="B", description="b", acceptance="-", depends_on=["T1"]
    )
    second = env.orchestrator.start_run(env.project_id)
    assert second.base_sha == first.integration_sha != first.base_sha
    env.run_all()
    assert env.task("T2").base_sha == first.integration_sha


def test_dependency_cycles_are_rejected(tmp_path: Path) -> None:
    env = make_env(tmp_path)
    env.store.create_task(env.project_id, title="A", description="a", acceptance="-")
    env.store.create_task(
        env.project_id, title="B", description="b", acceptance="-", depends_on=["T1"]
    )
    t1 = env.task("T1")
    with pytest.raises(ValidationFailed, match="cycle"):
        env.store.update_task(t1.id, depends_on=["T2"])
    assert env.task("T1").depends_on == ()


def test_worker_without_changes_blocks(tmp_path: Path) -> None:
    class LazyWorker(ScriptedWorker):
        def implement(self, request):  # noqa: ANN001, ANN201
            self.requests.append(request)
            from aido.agents.base import WorkerResult

            return WorkerResult(summary="did nothing")

    env = make_env(tmp_path, worker=LazyWorker())
    env.store.create_task(env.project_id, title="A", description="a", acceptance="-")
    env.orchestrator.start_run(env.project_id)
    env.run_all()
    assert env.task("T1").status is TaskStatus.BLOCKED
    assert "no changes" in (env.task("T1").status_reason or "")


def test_diff_ranges_are_never_mistaken_for_paths(tmp_path: Path) -> None:
    """Regression (live run on Windows): 'a..b' was stat-ed as a file and failed on long paths."""
    from aido.git.repo import GitRepo

    env = make_env(tmp_path)
    base = git(env.repo, "rev-parse", "HEAD")
    (env.repo / "x.txt").write_text("x\n", encoding="utf-8")
    git(env.repo, "add", "-A")
    git(env.repo, "commit", "-q", "-m", "x")
    head = git(env.repo, "rev-parse", "HEAD")
    # A file literally named like the range makes an undisambiguated 'git diff a..b' fail.
    (env.repo / f"{base}..{head}").write_text("trap\n", encoding="utf-8")
    repo = GitRepo(env.repo, hooks_dir=tmp_path / "hooks")
    assert repo.changed_files(base, head) == ["x.txt"]
    assert "x.txt" in repo.diff_stat(base, head)
    assert "+x" in repo.diff(base, head)[0]
