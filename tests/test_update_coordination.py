"""Concurrency regressions: real ASGI requests and operating-system processes."""

from __future__ import annotations

import asyncio
import subprocess
import sys
from contextlib import closing, contextmanager
from pathlib import Path

import pytest

from aido.config import AidoConfig, AidoPaths
from aido.storage import StorageError, initialize_database
from aido.updater.install import Installation
from aido.updater.launcher import CoordinationError, Launcher
from aido.updater.service import UpdateError, UpdateService
from aido.web.app import create_app

from engine_helpers import make_env, own_sources_env


@pytest.mark.loopback
def test_admitted_slow_request_prevents_update_reservation(tmp_path: Path) -> None:
    env = make_env(tmp_path / "e")
    paths = AidoPaths(config_dir=tmp_path, data_dir=env.orchestrator.data_dir)
    root = tmp_path / "install"
    Installation(root).save({"current": "v1.0.0"})
    updater = UpdateService(
        env.orchestrator,
        AidoConfig(),
        paths,
        None,
        env={"AIDO_INSTALL_ROOT": str(root), "AIDO_LAUNCHED_VERSION": "v1.0.0"},
    )
    app = create_app(
        config=AidoConfig(), paths=paths, database=env.store.database, orchestrator=env.orchestrator
    )

    async def scenario() -> None:
        admitted, deliver = asyncio.Event(), asyncio.Event()
        sent = []
        body_sent = False

        async def receive():
            nonlocal body_sent
            if body_sent:
                await asyncio.Event().wait()
            admitted.set()
            await deliver.wait()
            body_sent = True
            return {
                "type": "http.request",
                "body": b'{"title":"accepted input"}',
                "more_body": False,
            }

        async def send(message):
            sent.append(message)

        task = asyncio.create_task(
            app(
                {
                    "type": "http",
                    "asgi": {"version": "3.0"},
                    "http_version": "1.1",
                    "method": "POST",
                    "scheme": "http",
                    "path": f"/api/projects/{env.project_id}/tasks",
                    "query_string": b"",
                    "headers": [
                        (b"host", b"127.0.0.1:8000"),
                        (b"content-type", b"application/json"),
                    ],
                    "client": ("127.0.0.1", 1),
                    "server": ("127.0.0.1", 8000),
                },
                receive,
                send,
            )
        )
        try:
            await asyncio.wait_for(admitted.wait(), 5)
            with pytest.raises(UpdateError):
                updater._reserve()
        finally:
            deliver.set()
            await asyncio.wait_for(task, 5)
        assert next(m["status"] for m in sent if m["type"] == "http.response.start") == 201
        assert env.store.list_tasks(env.project_id)[0].title == "accepted input"
        updater._reserve()
        updater._abort(Installation(root))

    asyncio.run(scenario())


def test_standalone_cli_cannot_recover_plans_during_update(tmp_path: Path, monkeypatch) -> None:
    import typer

    import aido.cli as cli

    env = make_env(tmp_path / "e")
    paths = AidoPaths(config_dir=tmp_path, data_dir=env.orchestrator.data_dir)
    root = tmp_path / "install"
    Installation(root).save({"current": "v1.0.0"})
    updater = UpdateService(
        env.orchestrator,
        AidoConfig(),
        paths,
        None,
        env={"AIDO_INSTALL_ROOT": str(root), "AIDO_LAUNCHED_VERSION": "v1.0.0"},
    )
    updater._reserve()
    monkeypatch.setattr(cli, "default_paths", lambda: paths)
    monkeypatch.setattr(cli, "load_config", lambda: AidoConfig())
    started = []
    monkeypatch.setattr(cli.SchedulerService, "start", lambda self: started.append(True))
    monkeypatch.setattr(cli.SchedulerService, "stop", lambda self: None)

    def stop(_seconds):
        raise KeyboardInterrupt

    monkeypatch.setattr(cli.time, "sleep", stop)
    try:
        with pytest.raises(typer.Exit):
            cli.scheduler()
        assert started == []
    finally:
        updater._abort(Installation(root))


@contextmanager
def child(code: str, *args: str):
    process = subprocess.Popen(  # noqa: S603 - fixed test program, no real agents
        # Bypass Windows venv redirectors: terminate the actual lock holder, not its wrapper.
        [getattr(sys, "_base_executable", sys.executable), "-u", "-c", code, *args],
        env=own_sources_env(),
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        yield process
    finally:
        if process.poll() is None:
            process.kill()
        process.communicate(timeout=10)


def ready(process) -> str:
    # readline itself must not be able to hang the test when a child fails before its signal.
    import queue
    import threading

    result = queue.Queue()
    threading.Thread(target=lambda: result.put(process.stdout.readline()), daemon=True).start()
    line = result.get(timeout=10).strip()
    assert line == "ready", line
    return line


def test_os_leases_are_shared_exclusive_and_released_on_process_death(tmp_path: Path) -> None:
    database = initialize_database(tmp_path / "data")
    code = """
import sys
from pathlib import Path
from aido.updater.launcher import DataGate
with DataGate(Path(sys.argv[1])).operation():
    print('ready', flush=True)
    sys.stdin.readline()
"""
    with child(code, str(database.path.parent)) as process:
        ready(process)
        with (
            database.gate.operation(),
            pytest.raises(CoordinationError),
            database.gate.lock(exclusive=True),
        ):
            pass
        process.kill()  # real forced termination, no explicit release by child
        process.wait(10)
        import time

        deadline = time.monotonic() + 3
        while True:
            try:
                with database.gate.lock(exclusive=True):
                    break
            except CoordinationError:
                if time.monotonic() >= deadline:
                    raise
                time.sleep(0.02)  # Windows can finish lock cleanup after process termination


def test_crash_keeps_barrier_and_launcher_reopens_abandoned_preparation(tmp_path: Path) -> None:
    database = initialize_database(tmp_path / "data")
    root = tmp_path / "install"
    Installation(root).save({"current": "v1", "coordination_dir": str(database.path.parent)})
    code = """
import sys
from pathlib import Path
from aido.updater.launcher import DataGate
gate = DataGate(Path(sys.argv[1]))
with gate.lock(exclusive=True):
    gate.close(Path(sys.argv[2]))
    print('ready', flush=True)
    sys.stdin.readline()
"""
    with child(code, str(database.path.parent), str(root)) as process:
        ready(process)
        process.kill()
        process.wait(10)
    with pytest.raises(StorageError, match="gesperrt"):
        initialize_database(database.path.parent)
    with pytest.raises(CoordinationError, match="gesperrt"), database.gate.operation():
        pass
    Launcher(root)._open_data()
    with database.gate.operation():
        pass


def test_generation_fences_old_process_after_switch_and_restart(tmp_path: Path) -> None:
    database = initialize_database(tmp_path / "data")
    root = tmp_path / "install"
    Installation(root).save({"current": "v1"})
    launcher = Launcher(root)
    launcher._close_data(database.path.parent, advance=True)
    launcher._open_data()
    with pytest.raises(StorageError, match="neu starten"), database.connect():
        pass
    fresh = initialize_database(database.path.parent)
    with fresh.connect() as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] > 0


@pytest.mark.parametrize("inherited_launcher_env", [False, True])
def test_real_scheduler_process_refuses_closed_data(
    tmp_path: Path, inherited_launcher_env: bool
) -> None:
    database = initialize_database(tmp_path / "home")
    root = tmp_path / "install"
    Installation(root).save({"current": "v1", "launch": "token", "switching": {"to": "v2"}})
    Launcher(root)._close_data(database.path.parent, advance=False)
    env = own_sources_env()
    env["AIDO_HOME"] = str(tmp_path / "home")
    for key in ("AIDO_INSTALL_ROOT", "AIDO_LAUNCHED_VERSION", "AIDO_LAUNCH_TOKEN"):
        env.pop(key, None)
    if inherited_launcher_env:
        env.update(AIDO_INSTALL_ROOT=str(root), AIDO_LAUNCHED_VERSION="v2")
        env["AIDO_LAUNCH_TOKEN"] = "token"  # noqa: S105 - synthetic test token
    done = subprocess.run(  # noqa: S603
        [sys.executable, "-m", "aido", "scheduler"],
        env=env,
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert done.returncode == 1, done.stdout + done.stderr
    assert "gesperrt" in done.stderr


def test_unreadable_barrier_and_unwithdrawn_restore_fail_closed(tmp_path: Path) -> None:
    database = initialize_database(tmp_path / "data")
    root = tmp_path / "install"
    Installation(root).save({"current": "v1", "pending": {"restore_backup": {"path": "old"}}})
    launcher = Launcher(root)
    launcher._close_data(database.path.parent, advance=False)
    with pytest.raises(CoordinationError):
        launcher._open_data()
    database.gate.path.write_text("{broken", encoding="utf-8")
    with pytest.raises(StorageError), database.connect():
        pass
    with pytest.raises(StorageError):
        initialize_database(database.path.parent)


@pytest.mark.loopback
def test_real_server_switch_parallel_writes_and_failed_migration(tmp_path: Path) -> None:
    """Real uvicorn/HTTP/CLI/SQLite; failure is an injected migration in a child process.

    Installed interpreter selection is replaced with this checkout's Python. No pip, external
    network or model calls. The launcher switch, health, confirmation and rollback are real.
    """
    import json
    import socket
    from concurrent.futures import ThreadPoolExecutor

    import httpx

    from aido import __version__

    env = make_env(tmp_path / "e")
    data = env.orchestrator.data_dir
    root = tmp_path / "install"
    current, target, broken = "v0.0.0", "v" + __version__, "v99.0.0"
    for tag in (current, target, broken):
        folder = root / "versions" / tag
        folder.mkdir(parents=True)
        (folder / "aido-version.json").write_text(
            json.dumps({"coordination_protocol": 1}), encoding="utf-8"
        )
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    config = data / "config.yaml"
    config.write_text(f"port: {port}\nscheduler_enabled: false\n", encoding="utf-8")
    inst = Installation(root)
    inst.save({"current": current})
    processes = []
    log = (tmp_path / "server.log").open("wb")

    class LocalLauncher(Launcher):
        def start(self, tag, token=None):
            child_env = own_sources_env(self.server_env(tag))
            child_env["AIDO_HOME"] = str(data)
            child_env["AIDO_LAUNCH_TOKEN"] = token or ""
            if tag == broken:
                script = (
                    "import os,sqlite3; from pathlib import Path; "
                    "from aido.storage import initialize_database; "
                    "d=initialize_database(Path(os.environ['AIDO_HOME']), "
                    "bootstrap=(Path(os.environ['AIDO_INSTALL_ROOT']),"
                    "os.environ['AIDO_LAUNCH_TOKEN'])); "
                    "c=sqlite3.connect(d.path); c.execute('DELETE FROM tasks'); c.commit(); "
                    "c.close(); raise SystemExit(3)"
                )
                command = [sys.executable, "-c", script]
            else:
                command = [sys.executable, "-m", "aido", "serve"]
            process = subprocess.Popen(command, env=child_env, stdout=log, stderr=log)  # noqa: S603
            processes.append(process)
            return process

        def healthy(self, process, host, port, version):
            ok, reason = super().healthy(process, host, port, version)
            if ok:
                with httpx.Client(base_url=f"http://127.0.0.1:{port}") as client:
                    assert (
                        client.post(
                            f"/api/projects/{env.project_id}/tasks", json={"title": "unsafe"}
                        ).status_code
                        == 409
                    )
                scheduler_env = own_sources_env()
                scheduler_env["AIDO_HOME"] = str(data)
                done = subprocess.run(  # noqa: S603
                    [sys.executable, "-m", "aido", "scheduler"],
                    env=scheduler_env,
                    capture_output=True,
                    timeout=15,
                )
                assert done.returncode == 1
            return ok, reason

    launcher = LocalLauncher(root)
    try:
        inst.request_switch(target, kind="update", data_dir=data, config_file=config, port=port)
        process = launcher.switch()
        assert process is not None
        # Confirmation polling in the old service is allowed one bounded second to catch up.
        import time

        with httpx.Client(base_url=f"http://127.0.0.1:{port}") as client:
            deadline = time.monotonic() + 5
            while True:
                response = client.post(
                    f"/api/projects/{env.project_id}/tasks", json={"title": "accepted"}
                )
                if response.status_code == 201 or time.monotonic() > deadline:
                    break
                time.sleep(0.05)
            assert response.status_code == 201, response.text

            def write(index):
                return client.post(
                    f"/api/projects/{env.project_id}/tasks", json={"title": f"parallel-{index}"}
                ).status_code

            with ThreadPoolExecutor(max_workers=6) as pool:
                assert list(pool.map(write, range(12))) == [201] * 12
        launcher.stop(process)
        inst.request_switch(broken, kind="update", data_dir=data, config_file=config, port=port)
        rolled_back = launcher.switch()
        assert rolled_back is not None
        assert Launcher.healthy(launcher, rolled_back, "127.0.0.1", port, target)[0]
        with httpx.Client(base_url=f"http://127.0.0.1:{port}") as client:
            tasks = client.get(f"/api/projects/{env.project_id}/tasks").json()
            assert len(tasks["tasks"]) == 13
        assert inst.state()["result"] == "rolled_back"
    finally:
        for process in processes:
            launcher.stop(process)
        log.close()


def test_restore_preserves_completed_input_and_fences_old_handles(tmp_path: Path) -> None:
    from aido.storage import ProjectStore

    database = initialize_database(tmp_path / "data")
    ProjectStore(database).add("accepted", tmp_path / "project")
    root = tmp_path / "install"
    Installation(root).save({"current": "v1"})
    launcher = Launcher(root)
    launcher._close_data(database.path.parent, advance=True)
    backup = launcher.snapshot(database.path.parent, None, tmp_path / "backup")
    # Migration failure is injected; the snapshot/restore and generation barrier are real.
    import sqlite3

    with closing(sqlite3.connect(database.path)) as conn, conn:
        conn.execute("DELETE FROM projects")
    launcher.restore(backup, database.path.parent)
    launcher._open_data()
    restored = initialize_database(database.path.parent)
    assert [p.name for p in ProjectStore(restored).list()] == ["accepted"]
    with pytest.raises(StorageError), database.connect():
        pass


def test_already_initialized_scheduler_process_cannot_take_work_after_closure(
    tmp_path: Path,
) -> None:
    env = make_env(tmp_path / "e")
    root = tmp_path / "install"
    Installation(root).save({"current": "v1"})
    code = """
import sys
from pathlib import Path
from aido.config import AidoConfig, AidoPaths
from aido.storage import initialize_database, StorageError
from aido.engine.factory import build_orchestrator
from aido.engine.service import SchedulerService
p = Path(sys.argv[1])
orch = build_orchestrator(AidoConfig(), AidoPaths(config_dir=p,data_dir=p),initialize_database(p))
s = SchedulerService(orch)
print('ready', flush=True)
sys.stdin.readline()
try:
    s._acquire()
except StorageError:
    print('refused', flush=True)
else:
    raise SystemExit(9)
"""
    # This process needs installed dependencies; unlike crash tests it exits cooperatively.
    process = subprocess.Popen(  # noqa: S603
        [sys.executable, "-u", "-c", code, str(env.orchestrator.data_dir)],
        env=own_sources_env(),
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        ready(process)
        Launcher(root)._close_data(env.orchestrator.data_dir, advance=False)
        stdout, stderr = process.communicate("continue\n", timeout=10)
        assert process.returncode == 0 and "refused" in stdout, stderr
        assert env.store.lease_info("scheduler") is None
    finally:
        if process.poll() is None:
            process.kill()
        process.communicate(timeout=10)


def test_read_only_connections_cannot_write_during_reservation(tmp_path: Path) -> None:
    import sqlite3

    database = initialize_database(tmp_path / "data")
    root = tmp_path / "install"
    Installation(root).save({"current": "v1"})
    Launcher(root)._close_data(database.path.parent, advance=False)
    with database.connect() as conn:
        assert conn.execute("SELECT count(*) FROM projects").fetchone()[0] == 0
        with pytest.raises(sqlite3.OperationalError, match="readonly"):
            conn.execute("DELETE FROM projects")


def test_legacy_target_is_refused_before_snapshot_or_start(tmp_path: Path) -> None:
    data = tmp_path / "data"
    initialize_database(data)
    root = tmp_path / "install"
    folder = root / "versions" / "v0"
    folder.mkdir(parents=True)
    (folder / "aido-version.json").write_text("{}", encoding="utf-8")
    inst = Installation(root)
    inst.save({"current": "v1"})
    inst.request_switch("v0", kind="rollback", data_dir=data, config_file=None, port=1)
    assert Launcher(root).switch() is None
    assert "Koordination" in inst.state()["reason"]
    assert "pending" not in inst.data()
    assert not (data / "update-backups").exists()


def test_restarted_launcher_cannot_reopen_a_live_servers_preparation(tmp_path: Path) -> None:
    from aido.updater.launcher import hold_server_lock

    data = tmp_path / "data"
    database = initialize_database(data)
    root = tmp_path / "install"
    inst = Installation(root)
    inst.save({"current": "v1", "launch": "old-start"})
    launcher = Launcher(root)
    launcher._close_data(data, advance=False)
    before = inst.install_file.read_bytes()
    with closing(hold_server_lock(root)):
        assert launcher.run() == 2
        with pytest.raises(OSError):
            launcher.launch("v1")
        with pytest.raises(CoordinationError):
            launcher._open_data(require_no_server=True)
        with pytest.raises(CoordinationError):
            launcher._close_data(data, advance=True)
        assert inst.install_file.read_bytes() == before
        assert database.gate.read()["blocked"]
    launcher._open_data(require_no_server=True)
    assert not database.gate.read()["blocked"]
    assert "launch" not in inst.data()  # a delayed survivor cannot enter after recovery
