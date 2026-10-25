"""Expansion phase: isolation, roles, sessions, messages, questions, planning, import, Git."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from aido.agents.base import AgentError, ReviewRequest, ReviewResult, WorkerRequest, WorkerResult
from aido.engine import backlog
from aido.engine.finalize import (
    FinalizeError,
    auto_finalize,
    cleanup,
    cleanup_candidates,
    finalize_run,
    git_overview,
)
from aido.engine.planning import PlanningService
from aido.engine.scheduler import RunStartError
from aido.models import ErrorCategory, RunState, TaskStatus
from aido.sandbox.provider import SandboxProvider
from aido.sandbox.verify import SandboxVerification

from engine_helpers import FakeTestRunner, ScriptedWorker, git, make_env


def three_tasks(env, **extra: str) -> None:  # noqa: ANN001
    env.store.create_task(
        env.project_id, title="A", description=extra.get("A", "a"), acceptance="-"
    )
    env.store.create_task(
        env.project_id,
        title="B",
        description=extra.get("B", "b"),
        acceptance="-",
        depends_on=["T1"],
    )
    env.store.create_task(
        env.project_id,
        title="C",
        description=extra.get("C", "c"),
        acceptance="-",
        depends_on=["T2"],
    )


# --- isolation ------------------------------------------------------------------------


class FakeSandbox:
    def __init__(self, ok: bool) -> None:
        self.ok = ok
        self.calls = 0

    def verify(self, sandbox, work_dir: Path) -> SandboxVerification:  # noqa: ANN001
        self.calls += 1
        return SandboxVerification(
            "codex-windows-sandbox",
            self.ok,
            datetime.now(UTC).replace(microsecond=0),
            "alle Prüfungen bestanden" if self.ok else "Nicht isoliert: Lesen außerhalb",
        )


def test_isolated_project_runs_tests_only_in_the_sandbox(tmp_path: Path) -> None:
    host, isolated = FakeTestRunner(), FakeTestRunner()
    env = make_env(
        tmp_path, tests=host, sandbox_runner=isolated, isolation="sandbox", trusted_local_code=False
    )
    three_tasks(env)
    run = env.orchestrator.start_run(env.project_id)
    env.run_all()
    assert env.store.get_run(run.id).state is RunState.COMPLETED
    assert len(isolated.calls) == 3 and host.calls == []


def test_unverified_sandbox_blocks_the_start(tmp_path: Path) -> None:
    env = make_env(tmp_path, isolation="sandbox")
    fake = FakeSandbox(ok=False)
    env.orchestrator.sandbox = SandboxProvider(env.store, tmp_path / "probe", verifier=fake.verify)
    env.store.create_task(env.project_id, title="A", description="a", acceptance="-")
    with pytest.raises(RunStartError, match="nicht nachweisbar sicher"):
        env.orchestrator.start_run(env.project_id)
    assert env.store.latest_sandbox_check("codex-windows-sandbox")["ok"] is False
    fake.ok = True
    env.orchestrator.start_run(env.project_id)
    # A fresh, successful verification is cached and not repeated for every check.
    env.orchestrator.sandbox.ensure_verified()
    assert fake.calls == 2


# --- roles and independence -------------------------------------------------------------


class SameHarnessWorker(ScriptedWorker):
    harness = "mock-reviewer"


def test_same_provider_review_is_accepted_but_labelled(tmp_path: Path) -> None:
    env = make_env(tmp_path, worker=SameHarnessWorker())
    env.store.create_task(env.project_id, title="A", description="a", acceptance="-")
    env.orchestrator.start_run(env.project_id)
    env.run_all()
    assert env.task("T1").status is TaskStatus.COMPLETED
    reviews = env.store.reviews(task_id=env.task("T1").id)
    assert [r.independence for r in reviews] == ["same-provider"]


# --- efficiency: session resume and focused re-review -------------------------------------


def test_correction_resumes_the_worker_session_and_rereview_gets_the_increment(
    tmp_path: Path,
) -> None:
    env = make_env(tmp_path)
    env.store.create_task(
        env.project_id, title="A", description="x [mock-review:changes=1]", acceptance="-"
    )
    env.orchestrator.start_run(env.project_id)
    env.run_all()
    task = env.task("T1")
    assert task.status is TaskStatus.COMPLETED and task.correction_rounds == 1
    first, second = env.worker.requests
    assert first.resume_session_id is None
    assert second.kind == "correct" and second.resume_session_id == "mock-session-T1"
    reviews = env.reviewer.requests
    assert reviews[0].incremental_diff is None
    assert reviews[1].previous_sha == reviews[0].sha
    assert "attempt 2" in (reviews[1].incremental_diff or "")


def test_resume_can_be_switched_off(tmp_path: Path) -> None:
    env = make_env(tmp_path, resume_worker_session=False)
    env.store.create_task(
        env.project_id, title="A", description="x [mock-review:changes=1]", acceptance="-"
    )
    env.orchestrator.start_run(env.project_id)
    env.run_all()
    assert [r.resume_session_id for r in env.worker.requests] == [None, None]


# --- user messages and questions ------------------------------------------------------------


def test_pending_message_reaches_the_next_worker_call(tmp_path: Path) -> None:
    env = make_env(tmp_path)
    env.store.create_task(env.project_id, title="A", description="a", acceptance="-")
    task = env.task("T1")
    message = env.store.add_message(task.id, "Bitte deutsche Fehlermeldungen verwenden.")
    env.orchestrator.start_run(env.project_id)
    env.run_all()
    assert env.worker.requests[0].user_notes == ("Bitte deutsche Fehlermeldungen verwenden.",)
    stored = env.store.messages(message_id=message["id"])[0]
    assert stored["status"] == "delivered_with_call" and stored["delivered_call_id"]


def test_message_of_a_failed_call_is_delivered_again(tmp_path: Path) -> None:
    worker = ScriptedWorker([AgentError(ErrorCategory.NETWORK_ERROR, "offline")])
    env = make_env(tmp_path, worker=worker)
    env.store.create_task(env.project_id, title="A", description="a", acceptance="-")
    env.store.add_message(env.task("T1").id, "Hinweis")
    env.orchestrator.start_run(env.project_id)
    env.run_all()
    env.clock.advance(hours=1)
    env.run_all()
    assert [r.user_notes for r in worker.requests] == [("Hinweis",), ("Hinweis",)]
    assert env.task("T1").status is TaskStatus.COMPLETED


def test_worker_question_blocks_until_the_user_answers(tmp_path: Path) -> None:
    env = make_env(tmp_path)
    env.store.create_task(
        env.project_id, title="A", description="a [mock-question]", acceptance="-"
    )
    run = env.orchestrator.start_run(env.project_id)
    env.run_all()
    task = env.task("T1")
    assert task.status is TaskStatus.BLOCKED
    assert task.status_reason.startswith("question: Soll die Ausgabe")
    events = [e for e in env.store.events(task_id=task.id) if e.type == "worker_question"]
    assert events and "Deutsch" in events[0].payload["question"]
    assert env.store.get_run(run.id).state is RunState.COMPLETED
    # The user answers; the task is re-queued and the answer reaches the worker.
    env.store.add_message(task.id, "Deutsch", kind="answer")
    env.store.requeue_task(task.id)
    env.orchestrator.start_run(env.project_id)
    env.run_all()
    assert env.task("T1").status is TaskStatus.COMPLETED
    assert env.worker.requests[-1].user_notes == ("Deutsch",)


# --- limits: reset time from the CLI's own rate-limit report --------------------------------


def test_limit_uses_the_reset_time_reported_in_the_rate_limit_stream(tmp_path: Path) -> None:
    worker = ScriptedWorker([AgentError(ErrorCategory.RATE_LIMIT, "limit reached")])
    env = make_env(tmp_path, worker=worker)
    reset = env.clock.now + timedelta(hours=3, minutes=7)
    env.store.add_quota_snapshot(
        "claude-code",
        {
            "status": "rejected",
            "windows": {"five_hour": {"status": "rejected", "resets_at": reset.isoformat()}},
        },
    )
    env.orchestrator._agents = lambda _s: type(  # noqa: SLF001
        "S", (), {"worker": worker, "reviewer": env.reviewer, "planner": None}
    )()
    env.store.create_task(env.project_id, title="A", description="a", acceptance="-")
    run = env.orchestrator.start_run(env.project_id)
    env.run_all()
    current = env.store.get_run(run.id)
    assert current.state is RunState.WAITING_LIMIT
    assert current.resume_at == reset
    assert "reported" in (current.state_reason or "")


# --- import ---------------------------------------------------------------------------------


def test_template_imports_three_dependent_tasks(tmp_path: Path) -> None:
    env = make_env(tmp_path)
    items, issues = backlog.parse_markdown(backlog.TEMPLATE_MARKDOWN)
    result = backlog.preview(items, issues, [])
    assert result["can_import"], result["issues"]
    assert [r["state"] for r in result["tasks"]] == ["bereit", "wartet auf T1", "wartet auf T2"]
    created = env.store.create_tasks_bulk(env.project_id, backlog.bulk_items(result))
    assert [t.key for t in created] == ["T1", "T2", "T3"]
    ready = env.orchestrator.ready_task_ids(env.project_id)
    assert ready == {created[0].id}
    assert env.task("T2").depends_on == (created[0].id,)
    # Importing again creates nothing new and says why.
    again = backlog.preview(
        *backlog.parse_markdown(backlog.TEMPLATE_MARKDOWN), env.store.list_tasks(env.project_id)
    )
    assert again["create_count"] == 0 and again["skip_count"] == 3 and not again["can_import"]


def test_json_template_and_errors_are_explained() -> None:
    items, issues = backlog.parse_json(backlog.TEMPLATE_JSON)
    assert not issues and backlog.preview(items, issues, [])["can_import"]
    _, issues = backlog.parse_json('[{"title": "x", "prio": 3}]')
    assert "unbekannte Schlüssel 'prio'" in issues[0].message
    assert "Erlaubt sind" in issues[0].message
    _, issues = backlog.parse_json("{not json")
    assert issues[0].message.startswith("Kein gültiges JSON") and issues[0].line == 1
    items, issues = backlog.parse_markdown("## A\nAbhängig von: fehlt\n")
    result = backlog.preview(items, issues, [])
    assert not result["can_import"]
    assert any("Abhängigkeit 'fehlt'" in i["message"] for i in result["issues"])
    items, issues = backlog.parse_markdown(
        "## A\nRef: a\nAbhängig von: b\n## B\nRef: b\nAbhängig von: a\n"
    )
    assert any("Zyklische" in i["message"] for i in backlog.preview(items, issues, [])["issues"])
    _, issues = backlog.parse_markdown("## A\nPriorität: hoch\n")
    assert "keine ganze Zahl" in issues[0].message


def test_failed_bulk_import_creates_nothing(tmp_path: Path) -> None:
    env = make_env(tmp_path)
    with pytest.raises(Exception, match="unknown dependency"):
        env.store.create_tasks_bulk(
            env.project_id,
            [{"title": "A"}, {"title": "B", "depends_on": [("task", "T99")]}],
        )
    assert env.store.list_tasks(env.project_id) == []


# --- planning -----------------------------------------------------------------------------


def test_mock_plan_is_reviewed_edited_and_applied(tmp_path: Path) -> None:
    env = make_env(tmp_path)
    service = PlanningService(env.orchestrator)
    plan = service.start(env.project_id, "Login bauen\nProfilseite\nAbmelden", wait=True)
    assert plan["status"] == "ready", plan
    tasks: list[dict[str, Any]] = plan["result"]["tasks"]
    assert [t["depends_on"] for t in tasks] == [[], ["P1"], ["P2"]]
    tasks[2]["title"] = "Abmelden mit Bestätigung"
    tasks[2]["depends_on"] = ["P1"]  # the user decides it only needs the login
    preview = service.preview(plan["id"], tasks)
    assert [r["state"] for r in preview["tasks"]] == ["bereit", "wartet auf T1", "wartet auf T1"]
    applied = service.apply(plan["id"], tasks)
    assert applied["created"] == ["T1", "T2", "T3"]
    assert env.task("T3").title == "Abmelden mit Bestätigung"
    assert env.store.get_plan(plan["id"])["status"] == "applied"
    with pytest.raises(Exception, match="applied"):
        service.apply(plan["id"])


# --- Git completion and clean-up --------------------------------------------------------------


def finished_run(env) -> str:  # noqa: ANN001
    three_tasks(env)
    run = env.orchestrator.start_run(env.project_id)
    env.run_all()
    assert env.store.get_run(run.id).state is RunState.COMPLETED
    return run.id


def test_finalize_fast_forwards_main_only_on_request(tmp_path: Path) -> None:
    env = make_env(tmp_path)
    run_id = finished_run(env)
    run = env.store.get_run(run_id)
    main_before = git(env.repo, "rev-parse", "main")
    overview = git_overview(env.orchestrator, env.project_id)
    state = next(r for r in overview["runs"] if r["run_id"] == run_id)
    assert state["status"] == "ready" and state["ahead"] == 3
    assert git(env.repo, "rev-parse", "main") == main_before  # nothing happens by itself
    with pytest.raises(FinalizeError, match="nicht erlaubt"):
        finalize_run(env.orchestrator, run_id, automatic=True)
    result = finalize_run(env.orchestrator, run_id)
    assert result["to_sha"] == run.integration_sha
    assert git(env.repo, "rev-parse", "main") == run.integration_sha
    # main is checked out in the user's worktree: its files were updated, nothing is dirty.
    assert git(env.repo, "status", "--porcelain") == ""
    assert (env.repo / "aido-mock" / "T3.md").is_file()
    state = next(r for r in git_overview(env.orchestrator, env.project_id)["runs"])
    assert state["status"] == "merged"


def test_finalize_refuses_dirty_worktree_and_diverged_target(tmp_path: Path) -> None:
    env = make_env(tmp_path)
    run_id = finished_run(env)
    (env.repo / "README.md").write_text("local edit\n", encoding="utf-8")
    with pytest.raises(FinalizeError, match="ungespeicherte"):
        finalize_run(env.orchestrator, run_id)
    git(env.repo, "commit", "-qam", "user commit on main")
    with pytest.raises(FinalizeError, match="ungeprüften Code"):
        finalize_run(env.orchestrator, run_id)


def test_auto_finalize_into_a_separate_target_branch(tmp_path: Path) -> None:
    env = make_env(tmp_path, merge_mode="target", target_branch="develop")
    env.orchestrator.on_run_finished = lambda run: auto_finalize(env.orchestrator, run)
    run_id = finished_run(env)
    run = env.store.get_run(run_id)
    assert git(env.repo, "rev-parse", "develop") == run.integration_sha
    assert git(env.repo, "rev-parse", "main") == run.base_sha
    done = env.store.finalizations(run_id)
    assert [f["status"] for f in done] == ["done"]


def test_auto_finalize_into_main_needs_the_extra_permission(tmp_path: Path) -> None:
    env = make_env(tmp_path, merge_mode="target")
    env.orchestrator.on_run_finished = lambda run: auto_finalize(env.orchestrator, run)
    run_id = finished_run(env)
    run = env.store.get_run(run_id)
    assert git(env.repo, "rev-parse", "main") == run.base_sha
    assert [f["status"] for f in env.store.finalizations(run_id)] == ["skipped"]


def test_cleanup_deletes_only_integrated_aido_branches(tmp_path: Path) -> None:
    env = make_env(tmp_path)
    three_tasks(env)
    env.store.create_task(
        env.project_id, title="X", description="x [mock-review:changes=3]", acceptance="-"
    )
    run = env.orchestrator.start_run(env.project_id)
    env.run_all()
    run_id = run.id
    candidates = {c["branch"]: c for c in cleanup_candidates(env.orchestrator, env.project_id)}
    integrated = [b for b, c in candidates.items() if c["kind"] == "task" and c["cleanable"]]
    assert len(integrated) == 3
    blocked = env.task("T4").branch  # "X": blocked after exhausting the correction rounds
    assert candidates[blocked]["cleanable"] is False
    run = env.store.get_run(run_id)
    assert candidates[run.integration_branch]["cleanable"] is False  # not merged yet
    results = cleanup(env.orchestrator, env.project_id, [*integrated, run.integration_branch])
    assert sum(r["deleted"] for r in results) == 3
    remaining = git(env.repo, "branch", "--list", "aido/*")
    assert run.integration_branch in remaining and blocked in remaining
    assert git(env.repo, "rev-parse", run.integration_branch) == run.integration_sha


def make_worker_result(**kw: Any) -> WorkerResult:
    return WorkerResult(summary="x", **kw)


def make_review(request: ReviewRequest) -> ReviewResult:
    raise NotImplementedError


__all__ = ["WorkerRequest", "make_review", "make_worker_result"]


def test_codex_worker_is_refused_for_isolated_real_projects(tmp_path: Path) -> None:
    env = make_env(
        tmp_path,
        agent_mode="real",
        allow_real=True,
        isolation="sandbox",
        worker_harness="codex-cli",
        worker_effort="high",
    )
    env.store.create_task(env.project_id, title="A", description="a", acceptance="-")
    with pytest.raises(RunStartError, match="nicht vollständig isolieren"):
        env.orchestrator.start_run(env.project_id)


def test_reviewer_without_file_access_gets_the_changed_files(tmp_path: Path) -> None:
    from engine_helpers import ScriptedReviewer

    class NoShellReviewer(ScriptedReviewer):
        harness = "codex-cli"

    reviewer = NoShellReviewer()
    isolated = FakeTestRunner()
    env = make_env(tmp_path, reviewer=reviewer, sandbox_runner=isolated, isolation="sandbox")
    env.store.create_task(env.project_id, title="A", description="a", acceptance="-")
    env.orchestrator.start_run(env.project_id)
    env.run_all()
    request = reviewer.requests[0]
    assert [path for path, _ in request.file_contents] == ["aido-mock/T1.md"]
    assert "attempt 1" in request.file_contents[0][1]
