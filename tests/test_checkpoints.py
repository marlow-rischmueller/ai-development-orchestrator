"""Verified checkpoints, loss-free restoring of the integration branch, undo of a completion."""

from __future__ import annotations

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


def test_undo_finalize_keeps_local_changes_of_a_checked_out_target(tmp_path: Path) -> None:
    env, run = three_tasks(tmp_path)
    finalize_run(env.orchestrator, run.id)  # main is checked out in the project folder
    (env.repo / "README.md").write_text("local edit\n", encoding="utf-8")
    with pytest.raises(RestoreError, match="ungespeicherte"):
        checkpoints.undo_finalize(env.orchestrator, run.id, confirm=True)
    assert (env.repo / "README.md").read_text(encoding="utf-8") == "local edit\n"
    git(env.repo, "checkout", "--", "README.md")
    checkpoints.undo_finalize(env.orchestrator, run.id, confirm=True)
    assert git(env.repo, "rev-parse", "HEAD") == run.base_sha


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
