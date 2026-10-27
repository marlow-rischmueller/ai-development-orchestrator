"""Independent review R1: recover orphaned planners without interrupting live ones."""

from __future__ import annotations

import threading
from pathlib import Path

import pytest

from aido.config import AidoConfig, AidoPaths
from aido.engine.planning import PlanningService
from aido.engine.service import SchedulerService
from aido.storage import StorageError
from aido.storage.engine import ConflictError
from aido.updater.install import Installation
from aido.updater.launcher import Launcher
from aido.updater.service import UpdateService
from aido.web.app import create_app

from engine_helpers import make_env


def running_plan(env):
    return env.store.create_plan(
        env.project_id,
        request_text="plan",
        context_text="",
        harness="mock-planner",
        model=None,
        effort=None,
    )


def test_web_without_scheduler_recovers_orphan_and_unblocks_updates(tmp_path: Path) -> None:
    env = make_env(tmp_path / "e")
    plan = running_plan(env)  # persisted after a simulated prior-process crash
    paths = AidoPaths(config_dir=tmp_path, data_dir=env.orchestrator.data_dir)
    config = AidoConfig(scheduler_enabled=False)
    create_app(
        config=config, paths=paths, database=env.store.database, orchestrator=env.orchestrator
    )
    assert env.store.get_plan(plan["id"])["status"] == "failed"
    assert UpdateService(env.orchestrator, config, paths, None, env={}).blockers() == []
    assert running_plan(env)["id"] != plan["id"]  # no permanently stuck project


def test_cli_start_recovers_orphan_before_starting_scheduler(tmp_path: Path, monkeypatch) -> None:
    import aido.cli as cli

    env = make_env(tmp_path / "e")
    plan = running_plan(env)
    paths = AidoPaths(config_dir=tmp_path, data_dir=env.orchestrator.data_dir)
    monkeypatch.setattr(cli, "default_paths", lambda: paths)
    monkeypatch.setattr(cli, "load_config", lambda: AidoConfig())
    observed = []
    monkeypatch.setattr(
        cli.SchedulerService,
        "start",
        lambda self: observed.append(env.store.get_plan(plan["id"])["status"]),
    )
    monkeypatch.setattr(cli.SchedulerService, "stop", lambda self: None)

    def stop(_seconds):
        raise KeyboardInterrupt

    monkeypatch.setattr(cli.time, "sleep", stop)
    cli.scheduler()
    assert observed == ["failed"]


def test_scheduler_acquisition_does_not_interrupt_live_http_planner(
    tmp_path: Path, monkeypatch
) -> None:
    env = make_env(tmp_path / "e")
    plan = running_plan(env)
    planning = PlanningService(env.orchestrator)
    entered, finish = threading.Event(), threading.Event()

    def work(plan_id, cancel):
        entered.set()
        assert finish.wait(10)
        env.store.update_plan(plan_id, status="ready")

    monkeypatch.setattr(planning, "_run", work)
    planning._launch(plan["id"])  # real lease handoff and real background thread
    service = SchedulerService(env.orchestrator, planning=planning)
    try:
        assert entered.wait(5)
        assert service._acquire()
        assert env.store.get_plan(plan["id"])["status"] == "running"
        with pytest.raises(ConflictError):
            running_plan(env)
        # Explicit startup recovery must also prove that every operation has ended.
        with pytest.raises(StorageError):
            PlanningService(env.orchestrator).recover()
        assert env.store.get_plan(plan["id"])["status"] == "running"
    finally:
        finish.set()
        planning._threads[plan["id"]][0].join(5)
        service.stop()
    assert env.store.get_plan(plan["id"])["status"] == "ready"


def test_unconfirmed_target_does_not_recover_plans_before_confirmation(tmp_path: Path) -> None:
    env = make_env(tmp_path / "e")
    plan = running_plan(env)
    root = tmp_path / "install"
    Installation(root).save({"current": "v1"})
    Launcher(root)._close_data(env.orchestrator.data_dir, advance=False)
    paths = AidoPaths(config_dir=tmp_path, data_dir=env.orchestrator.data_dir)
    create_app(
        config=AidoConfig(scheduler_enabled=False),
        paths=paths,
        database=env.store.database,
        orchestrator=env.orchestrator,
    )
    assert env.store.get_plan(plan["id"])["status"] == "running"
    assert env.store.database.gate.read()["blocked"]
