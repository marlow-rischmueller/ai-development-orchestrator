"""IR-1: final transfers obey the regular gate, including completed and inherited runs."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from aido.engine.finalize import FinalizeError, cleanup, finalize_run
from aido.engine.github import RemoteError
from aido.models import Finding, Run, RunState, Task, Verdict
from aido.storage import database as database_module
from aido.storage.engine import EngineStore

from engine_helpers import Env, git, make_env


@pytest.fixture(params=[False, pytest.param(True, marks=pytest.mark.git_transport)])
def transfer(request: pytest.FixtureRequest, tmp_path: Path):  # noqa: ANN201
    # Only the remote variants need MSYS2 local Git transport (environment B).
    if request.param:
        from test_github import ready_to_merge, remote_head

        env, run, bare, _gh, service = ready_to_merge(tmp_path)

        def head() -> str | None:
            return remote_head(bare, "main")

        def merge(candidate: Run, *, automatic: bool = False) -> None:
            service.store = env.store
            service.create_or_update_pr(candidate.id, confirm=True)
            service.gh.prs[0]["headRefOid"] = candidate.integration_sha
            service.merge(
                candidate.id,
                confirm=True,
                expected_sha=candidate.integration_sha,
                automatic=automatic,
            )

    else:
        env = make_env(tmp_path)
        env.store.create_task(env.project_id, title="A", description="a", acceptance="- a")
        run = env.orchestrator.start_run(env.project_id)
        env.run_all()
        run = env.store.get_run(run.id)

        def head() -> str | None:
            return git(env.repo, "rev-parse", "main")

        def merge(candidate: Run, *, automatic: bool = False) -> None:
            finalize_run(env.orchestrator, candidate.id, automatic=automatic)

    assert run.state is RunState.COMPLETED
    return env, run, head, merge


def append_review(env: Env, task: Task, **changes: object) -> None:
    old = env.store.reviews(task_id=task.id, sha=task.integrated_sha)[-1]
    values = {
        name: getattr(old, name)
        for name in (
            "task_id",
            "run_id",
            "attempt",
            "reviewer_role",
            "harness",
            "requested_model",
            "observed_model",
            "effort",
            "session_id",
            "reviewed_sha",
            "verdict",
            "summary",
            "findings",
            "profile",
            "settings_version",
            "independence",
            "requested_checks",
            "context_complete",
            "missing_context",
            "coverage",
        )
    }
    values.update(changes)
    env.store.add_review(**values)


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ({"context_complete": None, "coverage": None}, "complete context"),
        ({"context_complete": False}, "complete context"),
        ({"coverage": {"complete": False}}, "complete context"),
        ({"missing_context": ("a.py",)}, "complete context"),
        ({"harness": "foreign-reviewer"}, "not accepted"),
        ({"verdict": Verdict.CHANGES_REQUESTED}, "requested changes"),
        ({"verdict": Verdict.REVIEW_FAILED}, "review_failed"),
        ({"findings": [Finding(severity="high", title="blocking")]}, "requested changes"),
    ],
)
def test_latest_review_must_pass_the_full_gate(transfer, change: dict, reason: str) -> None:  # noqa: ANN001
    env, run, head, merge = transfer
    append_review(env, env.task("T1"), **change)
    before = head()
    with pytest.raises((FinalizeError, RemoteError), match=reason):
        merge(run)
    assert head() == before == run.base_sha
    assert env.store.finalizations(run.id) == []


@pytest.mark.parametrize(
    ("column", "value", "reason"),
    [
        ("reviewer_role", "other", "no reviewer review"),
        ("settings_version", 999, "no reviewer review"),
        ("reviewed_sha", "f" * 40, "no reviewer review"),
    ],
)
def test_unrelated_reviews_do_not_authorize_transfer(transfer, column, value, reason) -> None:  # noqa: ANN001
    env, run, head, merge = transfer
    with env.store.database.connect() as conn:
        conn.execute(f"UPDATE reviews SET {column}=?", (value,))  # noqa: S608 - fixed test cases
    with pytest.raises((FinalizeError, RemoteError), match=reason):
        merge(run)
    assert head() == run.base_sha


@pytest.mark.parametrize(
    "kind", ["missing-test", "failed-test", "mandatory", "requested", "extra-failed"]
)
def test_tests_and_checks_are_required_on_the_integrated_sha(transfer, kind: str) -> None:  # noqa: ANN001
    env, run, head, merge = transfer
    with env.store.database.connect() as conn:
        if kind == "missing-test":
            conn.execute("UPDATE test_executions SET sha=?", (run.base_sha,))
        elif kind == "failed-test":
            conn.execute("UPDATE test_executions SET status='failed'")
        elif kind == "extra-failed":
            conn.execute("UPDATE test_executions SET command_id='extra', status='failed'")
            # Keep a passed primary test, but the existing additional failure must still block.
            record = env.store.test_executions(task_id=env.task("T1").id)[0]
        else:
            settings = run.settings.model_dump()
            settings["extra_check_ids" if kind == "mandatory" else "review_check_ids"] = ["lint"]
            conn.execute(
                "UPDATE runs SET settings_json=? WHERE id=?",
                (
                    json.dumps({"settings": settings, "settings_version": run.settings_version}),
                    run.id,
                ),
            )
    if kind == "extra-failed":
        env.store.add_test_execution(
            task_id=record.task_id,
            run_id=record.run_id,
            sha=record.sha,
            command_id=run.settings.test_command_id,
            argv=record.argv,
            status="passed",
            exit_code=0,
            log_path=None,
            started_at=record.started_at,
            finished_at=record.finished_at,
        )
    if kind == "requested":
        append_review(env, env.task("T1"), requested_checks=("lint",))
    # Later project settings cannot erase requirements frozen in the run.
    settings, version = env.store.get_settings(env.project_id)
    env.store.update_settings(env.project_id, settings, version)
    with pytest.raises((FinalizeError, RemoteError)):
        merge(env.store.get_run(run.id))
    assert head() == run.base_sha


def test_verified_sha_remains_usable_after_task_branch_cleanup_and_project_changes(
    transfer,
) -> None:  # noqa: ANN001
    env, run, head, merge = transfer
    task = env.task("T1")
    assert cleanup(env.orchestrator, env.project_id, [task.branch])[0]["deleted"]
    settings, version = env.store.get_settings(env.project_id)
    env.store.update_settings(
        env.project_id,
        settings.model_copy(update={"agent_mode": "real", "extra_check_ids": ["new-check"]}),
        version,
    )
    # Mutable task head is not the integrated SHA; neither is the now absent branch.
    with env.store.database.connect() as conn:
        conn.execute("UPDATE tasks SET head_sha=? WHERE id=?", (run.base_sha, task.id))
    merge(run)
    assert head() == run.integration_sha


def test_inherited_legacy_review_blocks_until_replaced_by_complete_review(transfer) -> None:  # noqa: ANN001
    env, run1, head, merge = transfer
    env.store.create_task(env.project_id, title="B", description="b", acceptance="- b")
    run2 = env.orchestrator.start_run(env.project_id)
    env.run_all()
    run2 = env.store.get_run(run2.id)
    assert run2.base_sha == run1.integration_sha
    old_task = env.task("T1")
    append_review(env, old_task, context_complete=None, coverage=None)
    with pytest.raises((FinalizeError, RemoteError), match="früheren Runs"):
        merge(run2)
    assert head() == run1.base_sha
    append_review(env, old_task, context_complete=True, coverage={"complete": True})
    merge(run2)
    assert head() == run2.integration_sha


def test_real_v4_to_v5_migration_leaves_old_approvals_unusable(
    transfer, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:  # noqa: ANN001
    env, run, head, merge = transfer
    # Backport this synthetic completed run to a real v4 schema, then run the real migration.
    with monkeypatch.context() as patch:
        patch.setattr(database_module, "MIGRATIONS", database_module.MIGRATIONS[:4])
        patch.setattr(database_module, "SCHEMA_VERSION", 4)
        old = database_module.initialize_database(tmp_path / "v4")
    with env.store.database.connect() as source, old.connect() as dest:
        tables = dest.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        for (table,) in tables:
            if table.startswith("sqlite_"):
                continue
            columns = [r[1] for r in dest.execute(f'PRAGMA table_info("{table}")')]
            names = ", ".join(f'"{name}"' for name in columns)
            # Identifiers are from the migration schema, never user input.
            rows = source.execute(f'SELECT {names} FROM "{table}"').fetchall()  # noqa: S608
            dest.executemany(
                f'INSERT INTO "{table}" ({names}) VALUES ({", ".join("?" for _ in columns)})',  # noqa: S608
                rows,
            )
    migrated = database_module.initialize_database(tmp_path / "v4")
    env.store = EngineStore(migrated)
    env.orchestrator.store = env.store
    review = env.store.reviews(task_id=env.task("T1").id)[-1]
    assert review.context_complete is None and review.coverage is None
    assert not review.fully_covered
    with pytest.raises((FinalizeError, RemoteError), match="complete context"):
        merge(env.store.get_run(run.id))
    assert head() == run.base_sha


def test_automatic_permission_does_not_replace_complete_review(transfer) -> None:  # noqa: ANN001
    env, run, head, merge = transfer
    settings = run.settings.model_dump()
    settings.update(github_auto_merge=True, allow_base_branch_update=True)
    with env.store.database.connect() as conn:
        conn.execute(
            "UPDATE runs SET settings_json=? WHERE id=?",
            (json.dumps({"settings": settings, "settings_version": run.settings_version}), run.id),
        )
    append_review(env, env.task("T1"), context_complete=None, coverage=None)
    with pytest.raises((FinalizeError, RemoteError), match="complete context"):
        merge(env.store.get_run(run.id), automatic=True)
    assert head() == run.base_sha
