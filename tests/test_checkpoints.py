"""Verified checkpoints, loss-free restoring of the integration branch, undo of a completion."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

import pytest

from aido.engine import checkpoints
from aido.engine.checkpoints import RestoreError
from aido.engine.finalize import finalize_run
from aido.models import RunState, TaskStatus

from engine_helpers import git, make_env


def three_tasks(tmp_path: Path):  # noqa: ANN201
    env = make_env(tmp_path)
    for title in ("A", "B", "C"):
        env.store.create_task(env.project_id, title=title, description=title, acceptance="-")
    run = env.orchestrator.start_run(env.project_id)
    env.run_all()
    run = env.store.get_run(run.id)
    assert run.state is RunState.COMPLETED
    return env, run


def test_checkpoints_list_base_and_each_verified_task(tmp_path: Path) -> None:
    env, run = three_tasks(tmp_path)
    data = checkpoints.overview(env.orchestrator, env.project_id)
    points = data["runs"][0]["checkpoints"]
    assert [p.get("task_key") for p in points] == [None, "T1", "T2", "T3"]
    assert all(p["verified"] for p in points[1:])
    assert points[-1]["current"] and points[-1]["sha"] == run.integration_sha
    assert data["last_verified"]["task_key"] == "T3"
    assert data["runs"][0]["restorable"]


def test_restore_moves_back_keeps_a_backup_and_requeues_the_undone_tasks(tmp_path: Path) -> None:
    env, run = three_tasks(tmp_path)
    points = checkpoints.run_checkpoints(env.orchestrator, run)
    target = points[1]["sha"]  # after T1
    preview = checkpoints.restore_preview(env.orchestrator, run.id, target)
    assert [t["key"] for t in preview["undone_tasks"]] == ["T2", "T3"]
    with pytest.raises(RestoreError, match="bestätigen"):
        checkpoints.restore(env.orchestrator, run.id, target, confirm=False, expected_head="x")
    with pytest.raises(RestoreError, match="geändert"):
        checkpoints.restore(env.orchestrator, run.id, target, confirm=True, expected_head="0" * 40)
    result = checkpoints.restore(
        env.orchestrator, run.id, target, confirm=True, expected_head=preview["from_sha"]
    )
    assert git(env.repo, "rev-parse", run.integration_branch) == target
    assert git(env.repo, "rev-parse", result["backup"]) == run.integration_sha  # nothing lost
    assert env.store.get_run(run.id).integration_sha == target
    for key in ("T2", "T3"):
        task = env.task(key)
        assert task.status is TaskStatus.QUEUED and task.integrated_sha is None
    assert env.task("T1").status is TaskStatus.COMPLETED
    assert git(env.repo, "rev-parse", "main") == run.base_sha  # base untouched
    # A new run continues from the restored checkpoint and redoes T2 and T3 with new evidence.
    run2 = env.orchestrator.start_run(env.project_id)
    assert run2.base_sha == target
    env.run_all()
    assert env.task("T3").status is TaskStatus.COMPLETED
    assert env.task("T3").integrated_sha != points[3]["sha"]


def test_restore_is_refused_for_open_runs_later_runs_and_merged_work(tmp_path: Path) -> None:
    env, run = three_tasks(tmp_path)
    points = checkpoints.run_checkpoints(env.orchestrator, run)
    with pytest.raises(RestoreError, match="kein geprüfter Checkpoint"):
        checkpoints.restore_preview(env.orchestrator, run.id, "f" * 40)
    with pytest.raises(RestoreError, match="bereits auf"):
        checkpoints.restore_preview(env.orchestrator, run.id, run.integration_sha)
    finalize_run(env.orchestrator, run.id)  # main now contains T1..T3
    with pytest.raises(RestoreError, match="bereits in main"):
        checkpoints.restore_preview(env.orchestrator, run.id, points[1]["sha"])
    env.store.create_task(env.project_id, title="D", description="d", acceptance="-")
    later = env.orchestrator.start_run(env.project_id)
    with pytest.raises(RestoreError, match="läuft"):
        checkpoints.restore_preview(env.orchestrator, run.id, points[1]["sha"])
    env.run_all()
    assert env.store.get_run(later.id).state is RunState.COMPLETED
    with pytest.raises(RestoreError, match="zuletzt beendete Run"):
        checkpoints.restore_preview(env.orchestrator, run.id, points[1]["sha"])


def test_restore_is_refused_when_the_branch_changed_outside_aido(tmp_path: Path) -> None:
    env, run = three_tasks(tmp_path)
    points = checkpoints.run_checkpoints(env.orchestrator, run)
    git(env.repo, "branch", "-f", run.integration_branch, points[2]["sha"])
    with pytest.raises(RestoreError, match="außerhalb von AIDO"):
        checkpoints.restore_preview(env.orchestrator, run.id, points[1]["sha"])


def test_undo_finalize_only_while_the_target_is_unchanged(tmp_path: Path) -> None:
    env, run = three_tasks(tmp_path)
    git(env.repo, "checkout", "--quiet", "-b", "work")  # main not checked out
    finalize_run(env.orchestrator, run.id)
    assert git(env.repo, "rev-parse", "main") == run.integration_sha
    result = checkpoints.undo_finalize(env.orchestrator, run.id, confirm=True)
    assert result["to_sha"] == run.base_sha
    assert git(env.repo, "rev-parse", "main") == run.base_sha
    # The verified state is still on the integration branch; completing again works.
    finalize_run(env.orchestrator, run.id)
    git(env.repo, "checkout", "--quiet", "main")
    git(env.repo, "commit", "--allow-empty", "-qm", "user commit")
    with pytest.raises(RestoreError, match="nicht mehr auf dem"):
        checkpoints.undo_finalize(env.orchestrator, run.id, confirm=True)


def test_undo_finalize_refuses_a_checked_out_target_and_keeps_its_files(
    tmp_path: Path,
) -> None:
    env, run = three_tasks(tmp_path)
    finalize_run(env.orchestrator, run.id)  # main is checked out in the project folder
    (env.repo / "README.md").write_text("local edit\n", encoding="utf-8")
    with pytest.raises(RestoreError, match="ausgecheckt"):
        checkpoints.undo_finalize(env.orchestrator, run.id, confirm=True)
    assert (env.repo / "README.md").read_text(encoding="utf-8") == "local edit\n"
    assert git(env.repo, "rev-parse", "main") == run.integration_sha
    git(env.repo, "stash", "--quiet")
    git(env.repo, "checkout", "--quiet", "-b", "elsewhere")
    checkpoints.undo_finalize(env.orchestrator, run.id, confirm=True)
    assert git(env.repo, "rev-parse", "main") == run.base_sha


def test_restore_refuses_a_checked_out_integration_branch(tmp_path: Path) -> None:
    env, run = three_tasks(tmp_path)
    points = checkpoints.run_checkpoints(env.orchestrator, run)
    wt = tmp_path / "look"
    git(env.repo, "worktree", "add", "--quiet", str(wt), run.integration_branch)
    with pytest.raises(RestoreError, match="ausgecheckt"):
        checkpoints.restore_preview(env.orchestrator, run.id, points[1]["sha"])


def test_failed_state_save_moves_the_branch_back(tmp_path: Path) -> None:
    env, run = three_tasks(tmp_path)
    points = checkpoints.run_checkpoints(env.orchestrator, run)

    def broken(*_a, **_k):  # noqa: ANN002, ANN003, ANN202
        raise RuntimeError("database is gone")

    env.store.restore_run_checkpoint = broken  # type: ignore[method-assign]
    with pytest.raises(RestoreError, match="zurückgestellt"):
        checkpoints.restore(
            env.orchestrator,
            run.id,
            points[1]["sha"],
            confirm=True,
            expected_head=run.integration_sha,
        )
    assert git(env.repo, "rev-parse", run.integration_branch) == run.integration_sha
    assert env.task("T3").status is TaskStatus.COMPLETED


def test_crash_between_branch_move_and_state_save_is_finished_on_recover(
    tmp_path: Path,
) -> None:
    env, run = three_tasks(tmp_path)
    points = checkpoints.run_checkpoints(env.orchestrator, run)
    # What a restore leaves behind if the process dies right after moving the branch:
    intent = env.orchestrator.data_dir / "restore-intents" / f"{run.id}.json"
    intent.parent.mkdir(parents=True)
    backup = f"refs/aido/backup/{run.id}/1"
    intent.write_text(
        json.dumps(
            {
                "run_id": run.id,
                "from": run.integration_sha,
                "to": points[1]["sha"],
                "backup": backup,
            }
        ),
        encoding="utf-8",
    )
    git(env.repo, "update-ref", backup, run.integration_sha)
    git(env.repo, "update-ref", f"refs/heads/{run.integration_branch}", points[1]["sha"])
    env.orchestrator.recover()
    assert not intent.exists()
    assert env.store.get_run(run.id).integration_sha == points[1]["sha"]
    assert env.task("T2").status is TaskStatus.QUEUED
    assert env.task("T3").status is TaskStatus.QUEUED
    # Without the backup trace nothing is "repaired": a foreign change stays visible.
    env2, run2 = three_tasks(tmp_path / "second")
    points2 = checkpoints.run_checkpoints(env2.orchestrator, run2)
    git(env2.repo, "update-ref", f"refs/heads/{run2.integration_branch}", points2[1]["sha"])
    env2.orchestrator.recover()
    assert env2.store.get_run(run2.id).integration_sha == run2.integration_sha


def test_heal_ignores_markers_that_point_into_a_users_repository(tmp_path: Path) -> None:
    env = make_env(tmp_path)
    fake = env.orchestrator.data_dir / "worktrees" / env.project_id / "fake"
    fake.mkdir(parents=True)
    (fake / ".git").write_text(f"gitdir: {env.repo / '.git'}\n", encoding="utf-8")
    lock = env.repo / ".git" / "index.lock"
    lock.write_text("", encoding="utf-8")
    old = time.time() - 3600
    os.utime(lock, (old, old))
    env.orchestrator.recover()
    assert lock.exists()
    lock.unlink()


def test_stale_git_lock_in_aido_worktrees_is_removed_on_recover(tmp_path: Path) -> None:
    env = make_env(tmp_path)
    data = env.orchestrator.data_dir
    worktree = data / "worktrees" / env.project_id / "t1"
    git(env.repo, "worktree", "add", "--quiet", "--detach", str(worktree))
    gitdir = Path(
        (worktree / ".git").read_text(encoding="utf-8").strip().removeprefix("gitdir:").strip()
    )
    lock = gitdir / "index.lock"
    lock.write_text("", encoding="utf-8")
    old = time.time() - 3600
    os.utime(lock, (old, old))
    fresh = env.repo / ".git" / "index.lock"  # the user's repository is never touched
    fresh.write_text("", encoding="utf-8")
    os.utime(fresh, (old, old))
    env.orchestrator.recover()
    assert not lock.exists()
    assert fresh.exists()
    fresh.unlink()


def test_a_stale_backup_without_intent_never_authorizes_a_foreign_move(tmp_path: Path) -> None:
    env, run = three_tasks(tmp_path)
    points = checkpoints.run_checkpoints(env.orchestrator, run)
    original = env.store.restore_run_checkpoint

    def broken(*_a, **_k):  # noqa: ANN002, ANN003, ANN202
        raise RuntimeError("database is gone")

    env.store.restore_run_checkpoint = broken  # type: ignore[method-assign]
    with pytest.raises(RestoreError):
        checkpoints.restore(
            env.orchestrator,
            run.id,
            points[1]["sha"],
            confirm=True,
            expected_head=run.integration_sha,
        )
    env.store.restore_run_checkpoint = original  # type: ignore[method-assign]
    # The compensated attempt left a backup ref, but no intent. The user moves the branch:
    git(env.repo, "update-ref", f"refs/heads/{run.integration_branch}", points[2]["sha"])
    env.orchestrator.recover()
    assert env.store.get_run(run.id).integration_sha == run.integration_sha
    assert env.task("T3").status is TaskStatus.COMPLETED


def test_period_report_keeps_the_historical_correction_count(tmp_path: Path) -> None:
    from datetime import UTC, datetime, timedelta

    from aido.engine import handoff

    env = make_env(tmp_path)
    # Keep persisted engine timestamps inside the wall-clock report window,
    # regardless of how old the shared fixture's fixed date has become.
    env.clock.now = datetime.now(UTC)
    env.store.create_task(
        env.project_id, title="A", description="[mock-review:changes=1]", acceptance="-"
    )
    env.store.create_task(env.project_id, title="B", description="b", acceptance="-")
    run = env.orchestrator.start_run(env.project_id)
    env.run_all()
    run = env.store.get_run(run.id)
    points = checkpoints.run_checkpoints(env.orchestrator, run)
    checkpoints.restore(
        env.orchestrator, run.id, points[0]["sha"], confirm=True, expected_head=run.integration_sha
    )
    now = datetime.now(UTC)
    report = handoff.period_report(
        env.orchestrator, env.project_id, now - timedelta(days=2), now + timedelta(minutes=1), "t"
    )
    t1 = next(t for t in report["done"] if t["key"] == "T1")
    assert t1["corrections"] == 1 and t1["restored_later"] and t1["tests"]


def test_a_foreign_commit_on_the_integration_branch_stops_the_next_run(tmp_path: Path) -> None:
    from aido.engine.scheduler import RunStartError

    env, run = three_tasks(tmp_path)
    wt = tmp_path / "foreign"
    git(env.repo, "worktree", "add", "--quiet", str(wt), run.integration_branch)
    git(wt, "commit", "--allow-empty", "-qm", "unreviewed")
    git(env.repo, "worktree", "remove", str(wt))
    env.store.create_task(env.project_id, title="D", description="d", acceptance="-")
    with pytest.raises(RunStartError, match="nicht mehr auf dem geprüften Stand"):
        env.orchestrator.start_run(env.project_id)


def test_completion_keeps_a_worktree_with_changes(tmp_path: Path) -> None:
    env = make_env(tmp_path)
    env.store.create_task(env.project_id, title="A", description="a", acceptance="-")
    env.orchestrator.start_run(env.project_id)
    for _ in range(200):
        task = env.task("T1")
        if task.status is TaskStatus.INTEGRATED:
            break
        env.service().run_until_idle(max_ticks=1)
    task = env.task("T1")
    assert task.status is TaskStatus.INTEGRATED
    worktree = Path(task.worktree_path or "")
    (worktree / "note.txt").write_text("my unsaved notes", encoding="utf-8")
    env.run_all()
    assert env.task("T1").status is TaskStatus.COMPLETED
    assert (worktree / "note.txt").read_text(encoding="utf-8") == "my unsaved notes"
    assert any(e.type == "worktree_kept" for e in env.store.events(task_id=task.id))


def test_task_setup_failures_are_bounded_and_explained(tmp_path: Path) -> None:
    from aido.git.repo import GitError

    env = make_env(tmp_path, max_technical_retries=2)
    env.store.create_task(env.project_id, title="A", description="a", acceptance="-")
    run = env.orchestrator.start_run(env.project_id)

    def broken(*_a, **_k):  # noqa: ANN002, ANN003, ANN202
        raise GitError("git worktree failed (exit 128)", detail="Permission denied")

    env.orchestrator._start_task = broken  # type: ignore[method-assign]  # noqa: SLF001
    for _ in range(10):
        env.run_all()
        env.clock.advance(hours=1)
    task = env.task("T1")
    assert task.status is TaskStatus.BLOCKED and "Permission denied" in (task.status_reason or "")
    retries = [e for e in env.store.events(run_id=run.id) if e.type == "technical_retry"]
    assert len(retries) == 2


def test_completion_keeps_ignored_files_and_removes_clean_worktrees(tmp_path: Path) -> None:
    env = make_env(tmp_path)
    (env.repo / ".gitignore").write_text("*.local\n", encoding="utf-8")
    git(env.repo, "add", ".gitignore")
    git(env.repo, "commit", "-qm", "ignore")
    for title in ("A", "B"):
        env.store.create_task(env.project_id, title=title, description=title, acceptance="-")
    env.orchestrator.start_run(env.project_id)
    for _ in range(300):
        if env.task("T1").status is TaskStatus.INTEGRATED:
            break
        env.service().run_until_idle(max_ticks=1)
    keep = Path(env.task("T1").worktree_path or "")
    (keep / "notes.local").write_text("ignored but mine", encoding="utf-8")
    env.run_all()
    assert (keep / "notes.local").read_text(encoding="utf-8") == "ignored but mine"
    clean = Path(env.task("T2").worktree_path or "")
    assert env.task("T2").status is TaskStatus.COMPLETED and not clean.exists()


def test_filesystem_setup_errors_are_bounded_too(tmp_path: Path) -> None:
    env = make_env(tmp_path, max_technical_retries=1)
    env.store.create_task(env.project_id, title="A", description="a", acceptance="-")
    env.orchestrator.start_run(env.project_id)

    def broken(*_a, **_k):  # noqa: ANN002, ANN003, ANN202
        raise FileExistsError("a file is in the way of data/worktrees")

    env.orchestrator._start_task = broken  # type: ignore[method-assign]  # noqa: SLF001
    for _ in range(6):
        env.run_all()
        env.clock.advance(hours=1)
    task = env.task("T1")
    assert task.status is TaskStatus.BLOCKED and "Dateisystem" in (task.status_reason or "")
