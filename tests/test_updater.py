"""Updater: which tags count as released, and how the launcher switches and rolls back."""

from __future__ import annotations

import json
import socket
import sqlite3
import subprocess
import sys
import threading
from contextlib import closing
from pathlib import Path

import pytest

from aido.updater.install import Installation
from aido.updater.launcher import Launcher, read_json
from aido.updater.releases import GATE_LINE, Mirror, SourceError, check_source

from engine_helpers import git


def _source(tmp: Path) -> Path:
    repo = tmp / "source"
    (repo / "src" / "aido").mkdir(parents=True)
    git(repo.parent, "init", "-q", "-b", "main", str(repo))
    git(repo, "config", "user.name", "T")
    git(repo, "config", "user.email", "t@example.invalid")
    return repo


def _release(
    repo: Path,
    version: str,
    *,
    gates: bool = True,
    annotated: bool = True,
    code_version: str | None = None,
) -> str:
    (repo / "src" / "aido" / "__init__.py").write_text(
        f'__version__ = "{code_version or version}"\n', encoding="utf-8"
    )
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", f"version {version}")
    sha = git(repo, "rev-parse", "HEAD")
    if annotated:
        message = f"AIDO {version}\n\nNotes for {version}\n"
        if gates:
            message += f"\n{GATE_LINE} commit={sha} A=ok B=ok lint=ok format=ok\n"
        git(repo, "tag", "-a", f"v{version}", "-m", message)
    else:
        git(repo, "tag", f"v{version}")
    return sha


pytestmark_git = pytest.mark.git_transport


@pytest.mark.git_transport
def test_only_gated_annotated_tags_on_the_release_branch_are_offered(tmp_path: Path) -> None:
    repo = _source(tmp_path)
    _release(repo, "0.5.0")
    _release(repo, "0.5.1")
    _release(repo, "0.5.2", gates=False)
    _release(repo, "0.5.3", annotated=False)
    _release(repo, "0.5.4", code_version="0.5.9")
    git(repo, "checkout", "-q", "-b", "side")
    _release(repo, "0.6.0")  # gated, but not merged into main
    git(repo, "checkout", "-q", "main")
    mirror = Mirror(tmp_path / "mirror.git", str(repo))
    mirror.fetch()
    releases = {r.tag: r for r in mirror.releases("0.5.0")}
    assert releases["v0.5.1"].trusted
    assert "nicht neuer" in " ".join(releases["v0.5.0"].problems)
    assert "Release-Gate" in " ".join(releases["v0.5.2"].problems)
    assert "annotiert" in " ".join(releases["v0.5.3"].problems)
    assert "Versionsnummer" in " ".join(releases["v0.5.4"].problems)
    assert "Freigabe-Branch" in " ".join(releases["v0.6.0"].problems)
    assert releases["v0.5.1"].notes.startswith("AIDO 0.5.1")
    assert GATE_LINE not in releases["v0.5.1"].notes
    # A gate line for another commit does not count.
    other = releases["v0.5.1"].commit
    git(repo, "tag", "-a", "v0.7.0", "-m", f"x\n{GATE_LINE} commit={other}")
    mirror.fetch()
    assert not next(r for r in mirror.releases("0.5.0") if r.tag == "v0.7.0").trusted


def test_sources_are_restricted() -> None:
    assert check_source("https://github.com/owner/aido.git")
    assert check_source("C:\\Users\\me\\AIDO")
    for bad in ("ext::sh -c evil", "ssh://host/repo", "git@github.com:x/y.git", "file::x", ""):
        with pytest.raises(SourceError):
            check_source(bad)


# --- launcher -----------------------------------------------------------------------------

_FAKE_AIDO = """
import json, os, sys
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

version = Path(__file__).with_name("VERSION").read_text().strip()
if version == "broken":
    # A broken release that still migrates data and settings before it fails.
    import sqlite3
    conn = sqlite3.connect(os.environ["FAKE_DB"])
    conn.execute("INSERT INTO t VALUES ('written by the broken version')")
    conn.commit()
    conn.close()
    Path(os.environ["FAKE_CONFIG"]).write_text("broken: format")
    sys.exit(3)
port = int(os.environ["FAKE_PORT"])

class H(BaseHTTPRequestHandler):
    def do_GET(self):
        body = json.dumps({"status": "ok", "version": version}).encode()
        self.send_response(200); self.end_headers(); self.wfile.write(body)
        if Path(os.environ["FAKE_STOP"]).exists():
            raise SystemExit
    def log_message(self, *a):
        pass

server = HTTPServer(("127.0.0.1", port), H)
server.timeout = 0.5
while not Path(os.environ["FAKE_STOP"]).exists():
    server.handle_request()
"""


def _fake_version(root: Path, tag: str, answer: str) -> None:
    """A minimal 'installed version': a venv whose `python -m aido` serves /api/health."""
    venv = root / "versions" / tag / "venv"
    subprocess.run([sys.executable, "-m", "venv", "--without-pip", str(venv)], check=True)  # noqa: S603
    site = next(venv.rglob("site-packages"))
    pkg = site / "aido"
    pkg.mkdir()
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    (pkg / "__main__.py").write_text(_FAKE_AIDO, encoding="utf-8")
    (pkg / "VERSION").write_text(answer, encoding="utf-8")
    (root / "versions" / tag / "aido-version.json").write_text(
        json.dumps({"tag": tag, "coordination_protocol": 1}), encoding="utf-8"
    )


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@pytest.mark.loopback
def test_launcher_switches_and_rolls_back_with_the_data_snapshot(tmp_path: Path) -> None:
    root, data = tmp_path / "install", tmp_path / "data"
    data.mkdir()
    db = data / "aido.db"
    with closing(sqlite3.connect(db)) as conn, conn:
        conn.execute("CREATE TABLE t (v TEXT)")
        conn.execute("INSERT INTO t VALUES ('before update')")
    _fake_version(root, "v1.0.0", "1.0.0")
    _fake_version(root, "v1.1.0", "1.1.0")
    _fake_version(root, "v1.2.0", "broken")
    inst = Installation(root)
    inst.save({"current": "v1.0.0", "versions": {}})
    port = _free_port()
    stop = tmp_path / "stop"
    config = data / "config.yaml"
    config.write_text("port: 1\n", encoding="utf-8")
    env = {
        **__import__("os").environ,
        "FAKE_PORT": str(port),
        "FAKE_STOP": str(stop),
        "FAKE_DB": str(db),
        "FAKE_CONFIG": str(config),
    }
    launcher = Launcher(root, env=env)

    inst.request_switch("v1.1.0", kind="update", data_dir=data, config_file=config, port=port)
    process = launcher.switch()
    assert process is not None
    state = read_json(root / "update-state.json")
    assert state["result"] == "succeeded" and inst.data()["current"] == "v1.1.0"
    assert inst.data()["previous"] == "v1.0.0"
    assert Path(state["backup"], "aido.db").is_file()
    stop.touch()
    _poke(port)
    process.wait(10)
    stop.unlink()

    # The new version changes data, then the next version fails: back to v1.1.0 and its data.
    with closing(sqlite3.connect(db)) as conn, conn:
        conn.execute("INSERT INTO t VALUES ('made with 1.1.0')")
    inst.request_switch("v1.2.0", kind="update", data_dir=data, config_file=config, port=port)
    process = launcher.switch()
    assert process is not None
    state = read_json(root / "update-state.json")
    assert state["result"] == "rolled_back" and "exit code 3" in state["reason"]
    assert inst.data()["current"] == "v1.1.0" and inst.data()["failed"] == "v1.2.0"
    assert inst.data()["previous"] == "v1.0.0"  # never the failed version
    with closing(sqlite3.connect(db)) as conn, conn:
        rows = [r[0] for r in conn.execute("SELECT v FROM t")]
    assert rows == ["before update", "made with 1.1.0"]  # the broken version's write is gone
    assert config.read_text(encoding="utf-8") == "port: 1\n"  # settings restored too
    backups = inst.data()["backups"]
    assert [(b["from_version"], b["to_version"]) for b in backups] == [
        ("v1.0.0", "v1.1.0"),
        ("v1.1.0", "v1.2.0"),
    ]
    assert "switching" not in inst.data()
    stop.touch()
    _poke(port)
    process.wait(10)


def _poke(port: int) -> None:
    import urllib.request
    from contextlib import suppress

    def wake() -> None:
        # Best-effort wakeup of a fixture server that may already have closed its listener.
        with (
            suppress(OSError),
            urllib.request.urlopen(  # noqa: S310 - test loopback server
                f"http://127.0.0.1:{port}/api/health", timeout=2
            ),
        ):
            pass

    threading.Thread(
        target=wake,
        daemon=True,
    ).start()


def test_switch_needs_a_complete_version(tmp_path: Path) -> None:
    inst = Installation(tmp_path)
    (tmp_path / "versions" / "v2.0.0").mkdir(parents=True)  # no aido-version.json
    with pytest.raises(SourceError):
        inst.request_switch("v2.0.0", kind="update", data_dir=tmp_path, config_file=None, port=1)


def test_update_api_refuses_outside_the_stable_installation(make_client) -> None:  # noqa: ANN001
    client = make_client()
    status = client.get("/api/update").json()
    assert status["managed"] is False and "Entwicklungsordner" in status["managed_problem"]
    assert client.post("/api/update/check").status_code == 409
    refused = client.post("/api/update/install", json={"tag": "v9.9.9", "confirm": True})
    assert refused.status_code == 409
    assert (
        client.post("/api/update/install", json={"tag": "main", "confirm": True}).status_code == 422
    )
    assert client.post("/api/update/rollback", json={"confirm": False}).status_code == 422


class _Done:
    returncode = 0
    pid = 0

    def wait(self, *_a: object) -> int:
        return 0

    def poll(self) -> int:
        return 0


def _data(tmp: Path) -> Path:
    data = tmp / "data"
    data.mkdir()
    with closing(sqlite3.connect(data / "aido.db")) as conn, conn:
        conn.execute("CREATE TABLE t (v TEXT)")
        conn.execute("INSERT INTO t VALUES ('snapshot')")
    return data


def test_an_interrupted_switch_is_rolled_back_at_the_next_start(tmp_path: Path) -> None:
    root, data = tmp_path / "install", _data(tmp_path)
    started: list[str] = []

    class Quiet(Launcher):
        def start(self, tag, token=None):  # noqa: ANN001, ANN202 - test double
            started.append(tag)
            return _Done()

    backup = Launcher.snapshot(data, None, data / "update-backups" / "b1")
    with closing(sqlite3.connect(data / "aido.db")) as conn, conn:
        conn.execute("INSERT INTO t VALUES ('written by the new version before the crash')")
    inst = Installation(root)
    inst.save(
        {
            "current": "v1.0.0",
            "switching": {
                "from": "v1.0.0",
                "to": "v1.1.0",
                "backup": backup,
                "data_dir": str(data),
            },
        }
    )
    assert Quiet(root).run() == 0
    assert started == ["v1.0.0"]
    state = read_json(root / "update-state.json")
    assert state["result"] == "rolled_back" and "interrupted" in state["reason"]
    assert inst.data()["current"] == "v1.0.0" and "switching" not in inst.data()
    with closing(sqlite3.connect(data / "aido.db")) as conn:
        assert [r[0] for r in conn.execute("SELECT v FROM t")] == ["snapshot"]


def test_a_failed_snapshot_switches_nothing(tmp_path: Path) -> None:
    root, data = tmp_path / "install", _data(tmp_path)
    _ = root.mkdir(), (root / "versions" / "v2.0.0").mkdir(parents=True)
    (root / "versions" / "v2.0.0" / "aido-version.json").write_text(
        '{"coordination_protocol": 1}', encoding="utf-8"
    )
    inst = Installation(root)
    inst.save({"current": "v1.0.0"})
    inst.request_switch("v2.0.0", kind="update", data_dir=data, config_file=None, port=1)

    class FullDisk(Launcher):
        @staticmethod
        def snapshot(*_a: object):  # noqa: ANN205 - test double
            raise OSError(28, "No space left on device")

    assert FullDisk(root).switch() is None
    state = read_json(root / "update-state.json")
    assert state["result"] == "failed" and "Datensicherung" in state["reason"]
    assert inst.data()["current"] == "v1.0.0" and "pending" not in inst.data()


def test_gate_record_needs_every_gate_for_exactly_this_commit() -> None:
    from aido.updater.releases import _gates_ok

    sha = "a" * 40
    ok = f"{GATE_LINE} commit={sha} A=ok B=ok lint=ok format=ok at=x"
    assert _gates_ok(ok, sha)
    assert not _gates_ok(f"{GATE_LINE} commit={sha}", sha)
    assert not _gates_ok(ok.replace("B=ok", "B=FAILED"), sha)
    assert not _gates_ok(ok.replace("format=ok ", ""), sha)
    assert not _gates_ok(ok.replace(sha, sha + "b"), sha)
    assert not _gates_ok(ok, "b" * 40)


def test_maintenance_blocks_new_runs_steps_and_plans(tmp_path: Path) -> None:
    from aido.engine.planning import PlanningService
    from aido.engine.scheduler import RunStartError
    from aido.storage.engine import ValidationFailed

    from engine_helpers import make_env

    env = make_env(tmp_path)
    env.store.create_task(env.project_id, title="A", description="", acceptance="- a")
    run = env.orchestrator.start_run(env.project_id)
    env.orchestrator.maintenance = "Ein AIDO-Update wird vorbereitet."
    assert env.orchestrator.tick(run.id) is False
    with pytest.raises(RunStartError, match="Update"):
        env.orchestrator.start_run(env.project_id)
    with pytest.raises(ValidationFailed, match="Update"):
        PlanningService(env.orchestrator).start(env.project_id, "x")


def test_rollback_uses_the_backup_bound_to_the_versions(tmp_path: Path) -> None:
    from aido.config import AidoConfig, AidoPaths
    from aido.updater.service import UpdateError, UpdateService

    from engine_helpers import make_env

    env = make_env(tmp_path / "e")
    root = tmp_path / "install"
    for tag in ("v1.0.0", "v2.0.0"):
        (root / "versions" / tag).mkdir(parents=True)
        (root / "versions" / tag / "aido-version.json").write_text(
            '{"coordination_protocol": 1}', encoding="utf-8"
        )
    good, later = tmp_path / "b-v1-v2", tmp_path / "b-v2-v3"
    good.mkdir()
    later.mkdir()
    inst = Installation(root)
    inst.save(
        {
            "current": "v2.0.0",
            "previous": "v1.0.0",
            "versions": {"v1.0.0": {"schema": 1}, "v2.0.0": {"schema": 6}},
            "backups": [
                {"path": str(good), "from_version": "v1.0.0", "to_version": "v2.0.0", "schema": 1},
                {"path": str(later), "from_version": "v2.0.0", "to_version": "v3.0.0", "schema": 6},
            ],
        }
    )
    paths = AidoPaths(config_dir=tmp_path / "home", data_dir=tmp_path / "home")
    service = UpdateService(
        env.orchestrator,
        AidoConfig(),
        paths,
        None,
        env={"AIDO_INSTALL_ROOT": str(root), "AIDO_LAUNCHED_VERSION": "v2.0.0"},
    )
    service.managed_problem = lambda: None  # type: ignore[method-assign]
    with pytest.raises(UpdateError, match="ausdrücklich bestätigen"):
        service.rollback(confirm_restore=False)
    assert env.orchestrator.maintenance is None  # a refused rollback releases the lock
    service.rollback(confirm_restore=True)
    pending = inst.data()["pending"]
    assert pending["to"] == "v1.0.0" and pending["restore_backup"]["path"] == str(good)


def test_interrupted_switch_waits_while_a_server_still_answers(tmp_path: Path, monkeypatch) -> None:  # noqa: ANN001
    import aido.updater.launcher as launcher_module

    root, data = tmp_path / "install", _data(tmp_path)
    backup = Launcher.snapshot(data, None, data / "update-backups" / "b1")
    started: list[str] = []

    class Quiet(Launcher):
        def start(self, tag, token=None):  # noqa: ANN001, ANN202 - test double
            started.append(tag)
            return _Done()

    switching = {
        "from": "v1.0.0",
        "to": "v1.1.0",
        "backup": backup,
        "data_dir": str(data),
        "host": "127.0.0.1",
        "port": 1,
    }
    Installation(root).save({"current": "v1.0.0", "switching": switching})
    monkeypatch.setattr(launcher_module, "port_answers", lambda host, port: True)
    assert Quiet(root).run() == 2  # nothing restored, nothing killed, nothing started
    assert started == [] and "switching" in Installation(root).data()
    monkeypatch.setattr(launcher_module, "port_answers", lambda host, port: False)
    assert Quiet(root).run() == 0
    assert started == ["v1.0.0"] and "switching" not in Installation(root).data()


def test_schema_rollback_checks_the_address_of_the_restored_config(
    tmp_path: Path, monkeypatch
) -> None:  # noqa: ANN001
    import aido.updater.launcher as launcher_module

    from engine_helpers import own_sources_env

    monkeypatch.setattr(launcher_module, "version_python", lambda root, tag: Path(sys.executable))
    root, data = tmp_path / "install", _data(tmp_path)
    (root / "versions" / "v1.0.0").mkdir(parents=True)
    (root / "versions" / "v1.0.0" / "aido-version.json").write_text(
        '{"coordination_protocol": 1}', encoding="utf-8"
    )
    seen: list[tuple[str, int]] = []

    class Probe(Launcher):
        def server_env(self, tag):  # noqa: ANN001, ANN202 - this checkout plays the old version
            env = own_sources_env(super().server_env(tag))
            return {k: v for k, v in env.items() if k not in ("AIDO_HOST", "AIDO_PORT")}

        def start(self, tag, token=None):  # noqa: ANN001, ANN202 - test double
            return _Done()

        def healthy(self, process, host, port, version):  # noqa: ANN001, ANN202
            seen.append((host, port))
            return True, "ok"

    old = Launcher.snapshot(data, None, data / "update-backups" / "old")
    old.update({"host": "127.0.0.1", "port": 8000})
    inst = Installation(root)
    inst.save({"current": "v2.0.0"})
    inst.request_switch(
        "v1.0.0", kind="rollback", data_dir=data, config_file=None, port=8001, restore_backup=old
    )
    Probe(root).switch()
    assert seen == [("127.0.0.1", 8000)]
    assert inst.data()["current"] == "v1.0.0"


def test_prepared_version_brings_its_launcher(tmp_path: Path) -> None:
    root = tmp_path / "install"
    new = root / "versions" / "v3.0.0" / "src" / "src" / "aido" / "updater"
    new.mkdir(parents=True)
    (new / "launcher.py").write_text("# new launcher\n", encoding="utf-8")
    (root / "launcher.py").write_text("# old launcher\n", encoding="utf-8")
    Installation(root).install_launcher_from("v3.0.0")
    assert (root / "launcher.py").read_text(encoding="utf-8") == "# new launcher\n"


def test_a_plan_started_during_preparation_cancels_the_switch(tmp_path: Path) -> None:
    from aido.config import AidoConfig, AidoPaths
    from aido.updater.service import UpdateService

    from engine_helpers import make_env

    env = make_env(tmp_path)
    service = UpdateService(
        env.orchestrator,
        AidoConfig(),
        AidoPaths(config_dir=tmp_path, data_dir=tmp_path),
        None,
        env={},
    )
    assert service._work_in_flight() is False  # noqa: SLF001
    env.store.create_plan(
        env.project_id,
        request_text="x",
        context_text="",
        harness="mock-planner",
        model=None,
        effort=None,
    )
    assert service._work_in_flight() is True  # noqa: SLF001


def test_server_lock_is_exclusive_and_released_with_the_holder(tmp_path: Path) -> None:
    from aido.updater.launcher import hold_server_lock, server_lock_free

    assert server_lock_free(tmp_path)
    handle = hold_server_lock(tmp_path)
    assert not server_lock_free(tmp_path)
    with pytest.raises(OSError):
        hold_server_lock(tmp_path)
    handle.close()
    assert server_lock_free(tmp_path)


def test_interrupted_switch_is_not_restored_while_a_server_holds_the_lock(
    tmp_path: Path, monkeypatch
) -> None:  # noqa: ANN001
    import aido.updater.launcher as launcher_module

    monkeypatch.setattr(launcher_module, "RECOVERY_WAIT", 0.0)
    monkeypatch.setattr(launcher_module, "port_answers", lambda host, port: False)
    root, data = tmp_path / "install", _data(tmp_path)
    backup = Launcher.snapshot(data, None, data / "update-backups" / "b1")
    root.mkdir(exist_ok=True)
    Installation(root).save(
        {
            "current": "v1.0.0",
            "switching": {
                "from": "v1.0.0",
                "to": "v1.1.0",
                "backup": backup,
                "data_dir": str(data),
                "port": 1,
            },
        }
    )
    held = launcher_module.hold_server_lock(root)  # the surviving new server, still importing
    try:
        assert Launcher(root).run() == 2
        assert "switching" in Installation(root).data()
    finally:
        held.close()


def test_a_renewed_launcher_takes_over_the_switch(tmp_path: Path, monkeypatch) -> None:  # noqa: ANN001
    import subprocess as sp

    root = tmp_path / "install"
    root.mkdir()
    (root / "launcher.py").write_text("# old\n", encoding="utf-8")
    calls: list[list[str]] = []

    class Restarting(Launcher):
        def start(self, tag, token=None):  # noqa: ANN001, ANN202 - test double
            class Exit75(_Done):
                def wait(self, *_a: object) -> int:
                    return 75

            return Exit75()

    Installation(root).save({"current": "v1.0.0"})
    launcher = Restarting(root)
    (root / "launcher.py").write_text("# new launcher from the update\n", encoding="utf-8")
    monkeypatch.setattr(sp, "call", lambda argv, env=None: calls.append(argv) or 0)
    assert launcher.run() == 0
    assert calls and calls[0][-1].endswith("launcher.py")


def test_health_check_follows_the_effective_port(tmp_path: Path) -> None:
    root, data = tmp_path / "install", _data(tmp_path)
    (root / "versions" / "v2.0.0").mkdir(parents=True)
    (root / "versions" / "v2.0.0" / "aido-version.json").write_text(
        '{"coordination_protocol": 1}', encoding="utf-8"
    )
    seen: list[int] = []

    class Probe(Launcher):
        def start(self, tag, token=None):  # noqa: ANN001, ANN202 - test double
            return _Done()

        def healthy(self, process, host, port, version):  # noqa: ANN001, ANN202
            seen.append(port)
            return True, "ok"

    inst = Installation(root)
    inst.save({"current": "v1.0.0"})
    inst.request_switch("v2.0.0", kind="update", data_dir=data, config_file=None, port=8000)
    Probe(root, env={"AIDO_PORT": "8001"}).switch()
    assert seen == [8001]


def test_unrecorded_restore_starts_no_server(tmp_path: Path, monkeypatch) -> None:  # noqa: ANN001
    """A restore that cannot be recorded must not be followed by a server taking new work."""
    import aido.updater.launcher as launcher_module

    root, data = tmp_path / "install", _data(tmp_path)
    backup = Launcher.snapshot(data, None, data / "update-backups" / "b1")
    started: list[str] = []

    class Quiet(Launcher):
        def start(self, tag, token=None):  # noqa: ANN001, ANN202 - test double
            started.append(tag)
            return _Done()

    Installation(root).save(
        {
            "current": "v1.0.0",
            "switching": {
                "from": "v1.0.0",
                "to": "v1.1.0",
                "backup": backup,
                "data_dir": str(data),
                "port": 1,
            },
        }
    )
    monkeypatch.setattr(launcher_module, "RECOVERY_WAIT", 0.0)
    monkeypatch.setattr(launcher_module, "port_answers", lambda host, port: False)

    def full_disk(*_a: object) -> None:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(launcher_module, "write_json", full_disk)
    assert Quiet(root).run() == 3
    assert started == []
    with closing(sqlite3.connect(data / "aido.db")) as conn:
        assert [r[0] for r in conn.execute("SELECT v FROM t")] == ["snapshot"]


def test_an_undeterminable_restored_address_switches_nothing(tmp_path: Path, monkeypatch) -> None:  # noqa: ANN001
    """Re-check C1 finding 2: a probe timeout must not bring back a guessed port."""
    import aido.updater.launcher as launcher_module

    calls: list[Path] = []

    def timed_out(python: Path, config_file: Path, env: dict[str, str]) -> None:
        calls.append(config_file)

    monkeypatch.setattr(launcher_module, "effective_address", timed_out)
    root, data = tmp_path / "install", _data(tmp_path)
    (root / "versions" / "v1.0.0").mkdir(parents=True)
    (root / "versions" / "v1.0.0" / "aido-version.json").write_text(
        '{"coordination_protocol": 1}', encoding="utf-8"
    )
    config = data / "config.yaml"
    config.write_text('"port": 8001\n', encoding="utf-8")
    old = Launcher.snapshot(data, config, data / "update-backups" / "old")
    with closing(sqlite3.connect(data / "aido.db")) as conn, conn:
        conn.execute("INSERT INTO t VALUES ('work after the update')")
    started: list[str] = []

    class Quiet(Launcher):
        def start(self, tag, token=None):  # noqa: ANN001, ANN202 - test double
            started.append(tag)
            return _Done()

    inst = Installation(root)
    inst.save({"current": "v2.0.0", "previous": "v1.0.0"})
    inst.request_switch(
        "v1.0.0", kind="rollback", data_dir=data, config_file=config, port=8000, restore_backup=old
    )
    assert Quiet(root).switch() is None  # the caller starts the running version again
    assert len(calls) == 2 and started == []
    assert inst.data()["current"] == "v2.0.0" and "pending" not in inst.data()
    assert "switching" not in inst.data() and "backups" not in inst.data()
    state = read_json(root / "update-state.json")
    assert state["result"] == "failed" and "nicht ermittelbar" in state["reason"]
    with closing(sqlite3.connect(data / "aido.db")) as conn:  # nothing restored
        assert [r[0] for r in conn.execute("SELECT v FROM t")] == [
            "snapshot",
            "work after the update",
        ]


def test_only_one_launcher_runs_per_installation(tmp_path: Path, monkeypatch) -> None:  # noqa: ANN001
    """Re-check C1 finding 1: a second launcher must not write an outdated install.json."""
    import aido.updater.launcher as launcher_module
    from aido.updater.launcher import hold_launcher_lock

    monkeypatch.setattr(launcher_module, "LAUNCHER_LOCK_WAIT", 0.0)
    root = tmp_path / "install"
    Installation(root).save({"current": "v1.0.0", "launch": "first"})
    before = (root / "install.json").read_bytes()
    started: list[str] = []

    class Quiet(Launcher):
        def start(self, tag, token=None):  # noqa: ANN001, ANN202 - test double
            started.append(tag)
            return _Done()

    first = hold_launcher_lock(root)
    try:
        assert Quiet(root).run() == 4  # e.g. a double click while AIDO runs
        assert started == [] and (root / "install.json").read_bytes() == before
    finally:
        first.close()
    assert Quiet(root).run() == 0 and started == ["v1.0.0"]
    again = hold_launcher_lock(root, wait=0.0)  # released when the launcher ended
    assert again is not None
    again.close()


def test_a_renewed_launcher_gets_the_lock_of_its_parent(tmp_path: Path, monkeypatch) -> None:  # noqa: ANN001
    import subprocess as sp

    from aido.updater.launcher import hold_launcher_lock

    root = tmp_path / "install"
    root.mkdir()
    (root / "launcher.py").write_text("# old\n", encoding="utf-8")
    free_in_child: list[bool] = []

    class Restarting(Launcher):
        def start(self, tag, token=None):  # noqa: ANN001, ANN202 - test double
            class Exit75(_Done):
                def wait(self, *_a: object) -> int:
                    return 75

            return Exit75()

    def child(argv, env=None):  # noqa: ANN001, ANN202 - stands in for the new launcher
        handle = hold_launcher_lock(root, wait=0.0)
        free_in_child.append(handle is not None)
        if handle is not None:
            handle.close()
        return 0

    Installation(root).save({"current": "v1.0.0"})
    launcher = Restarting(root)
    (root / "launcher.py").write_text("# new launcher from the update\n", encoding="utf-8")
    monkeypatch.setattr(sp, "call", child)
    assert launcher.run() == 0
    assert free_in_child == [True]


def test_aborted_switch_keeps_the_lock_if_it_cannot_be_withdrawn(tmp_path: Path) -> None:
    from aido.config import AidoConfig, AidoPaths
    from aido.updater.service import UpdateService

    from engine_helpers import make_env

    env = make_env(tmp_path)
    service = UpdateService(
        env.orchestrator,
        AidoConfig(),
        AidoPaths(config_dir=tmp_path, data_dir=tmp_path),
        None,
        env={},
    )

    class Stuck:
        def cancel_switch(self) -> None:
            raise OSError("install.json locked")

    service._reserve()  # noqa: SLF001
    service._abort(Stuck())  # noqa: SLF001
    assert env.orchestrator.maintenance and "neu starten" in env.orchestrator.maintenance

    class Fine:
        def cancel_switch(self) -> None:
            pass

    service._abort(Fine())  # noqa: SLF001
    assert env.orchestrator.maintenance is None


def test_waiting_plans_do_not_resume_during_maintenance(tmp_path: Path) -> None:
    from aido.engine.planning import PlanningService

    from engine_helpers import make_env

    env = make_env(tmp_path)
    plan = env.store.create_plan(
        env.project_id,
        request_text="x",
        context_text="",
        harness="mock-planner",
        model=None,
        effort=None,
        status="waiting_limit",
        resume_at=env.clock.now,
    )
    env.orchestrator.maintenance = "Ein AIDO-Update wird vorbereitet."
    assert PlanningService(env.orchestrator).resume_due() == 0
    assert env.store.get_plan(plan["id"])["status"] == "waiting_limit"


def test_the_target_of_a_running_switch_counts_as_managed(tmp_path: Path) -> None:
    from aido.config import AidoConfig, AidoPaths
    from aido.updater.service import UpdateService

    from engine_helpers import make_env

    env = make_env(tmp_path / "e")
    root = tmp_path / "install"
    Installation(root).save({"current": "v1.0.0", "switching": {"from": "v1.0.0", "to": "v1.1.0"}})
    service = UpdateService(
        env.orchestrator,
        AidoConfig(),
        AidoPaths(config_dir=tmp_path, data_dir=tmp_path),
        None,
        env={"AIDO_INSTALL_ROOT": str(root), "AIDO_LAUNCHED_VERSION": "v1.1.0"},
    )
    problem = service.managed_problem()
    assert problem is None or "install.json" not in problem  # only the interpreter check remains
    _confirm(root, "v1.1.0", env.orchestrator)


def _interrupted(root: Path, data: Path, launch: str = "switch-token") -> None:
    backup = Launcher.snapshot(data, None, data / "update-backups" / "b1")
    root.mkdir(exist_ok=True)
    Installation(root).save(
        {
            "current": "v1.0.0",
            "launch": launch,  # the start of the new server the dead launcher recorded
            "switching": {
                "from": "v1.0.0",
                "to": "v1.1.0",
                "backup": backup,
                "data_dir": str(data),
                "port": 1,
            },
        }
    )


def test_a_late_server_of_an_interrupted_switch_finds_its_start_withdrawn(
    tmp_path: Path, monkeypatch
) -> None:  # noqa: ANN001
    """Final review item 1: a survivor that takes the lock only after the grace period."""
    import aido.updater.launcher as launcher_module
    from aido.updater.launcher import launch_allowed

    monkeypatch.setattr(launcher_module, "RECOVERY_GRACE", 0.0)
    monkeypatch.setattr(launcher_module, "RECOVERY_WAIT", 0.0)
    monkeypatch.setattr(launcher_module, "port_answers", lambda host, port: False)
    root, data = tmp_path / "install", _data(tmp_path)
    _interrupted(root, data)
    assert launch_allowed(root, "switch-token")  # before the recovery it may still run
    started: list[tuple[str, str | None]] = []

    class Quiet(Launcher):
        def start(self, tag, token=None):  # noqa: ANN001, ANN202 - test double
            started.append((tag, token))
            return _Done()

    assert Quiet(root).run() == 0
    assert [tag for tag, _ in started] == ["v1.0.0"]
    restored = started[0][1]
    assert restored and restored != "switch-token"
    # The survivor gets the lock only now: its start is withdrawn, the restored one is not.
    assert not launch_allowed(root, "switch-token")
    assert launch_allowed(root, restored)


def test_starts_are_withdrawn_before_survivors_are_looked_for(tmp_path: Path, monkeypatch) -> None:  # noqa: ANN001
    import aido.updater.launcher as launcher_module
    from aido.updater.launcher import launch_allowed

    monkeypatch.setattr(launcher_module, "RECOVERY_GRACE", 0.0)
    monkeypatch.setattr(launcher_module, "RECOVERY_WAIT", 0.0)
    monkeypatch.setattr(launcher_module, "port_answers", lambda host, port: True)
    root, data = tmp_path / "install", _data(tmp_path)
    _interrupted(root, data)
    assert Launcher(root).run() == 2  # a server still answers: the user is asked
    assert not launch_allowed(root, "switch-token")  # but no late start can join it any more
    assert "switching" in Installation(root).data()


def test_withdrawing_needs_a_writable_install_json(tmp_path: Path, monkeypatch) -> None:  # noqa: ANN001
    import aido.updater.launcher as launcher_module

    root, data = tmp_path / "install", _data(tmp_path)
    _interrupted(root, data)
    with closing(sqlite3.connect(data / "aido.db")) as conn, conn:
        conn.execute("INSERT INTO t VALUES ('new work')")

    def full_disk(*_a: object) -> None:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(launcher_module, "write_json", full_disk)
    assert Launcher(root).run() == 3  # nothing restored, nothing started
    with closing(sqlite3.connect(data / "aido.db")) as conn:
        assert [r[0] for r in conn.execute("SELECT v FROM t")] == ["snapshot", "new work"]


def test_every_started_server_gets_the_recorded_token(tmp_path: Path) -> None:
    from aido.updater.launcher import launch_allowed

    root, data = tmp_path / "install", _data(tmp_path)
    (root / "versions" / "v2.0.0").mkdir(parents=True)
    (root / "versions" / "v2.0.0" / "aido-version.json").write_text(
        '{"coordination_protocol": 1}', encoding="utf-8"
    )
    tokens: list[str | None] = []

    class Probe(Launcher):
        def start(self, tag, token=None):  # noqa: ANN001, ANN202 - test double
            tokens.append(token)
            return _Done()

        def healthy(self, process, host, port, version):  # noqa: ANN001, ANN202
            return True, "ok"

    inst = Installation(root)
    inst.save({"current": "v1.0.0"})
    Probe(root).launch("v1.0.0")
    inst.request_switch("v2.0.0", kind="update", data_dir=data, config_file=None, port=8000)
    Probe(root).switch()
    assert len(tokens) == 2 and tokens[0] != tokens[1]
    assert launch_allowed(root, tokens[1]) and not launch_allowed(root, tokens[0])
    assert inst.data()["current"] == "v2.0.0"


def test_an_unreadable_install_json_is_not_overwritten_by_a_start(tmp_path: Path) -> None:
    from aido.updater.launcher import RecoveryError

    root = tmp_path / "install"
    root.mkdir()
    (root / "install.json").write_text("{broken", encoding="utf-8")
    tokens: list[str | None] = []

    class Quiet(Launcher):
        def start(self, tag, token=None):  # noqa: ANN001, ANN202 - test double
            tokens.append(token)
            return _Done()

    with pytest.raises(RecoveryError):
        Quiet(root).launch("v1.0.0")
    assert tokens == []  # cannot prove there is no restore intent: no unchecked start
    assert (root / "install.json").read_text(encoding="utf-8") == "{broken"


def test_the_restored_address_follows_the_versions_own_yaml_reading(tmp_path: Path) -> None:
    """Final review item 8 / NEU-4: valid but unusual YAML for host/port."""
    from aido.updater.launcher import effective_address

    from engine_helpers import own_sources_env

    env = own_sources_env()
    env.pop("AIDO_HOST", None)
    env.pop("AIDO_PORT", None)
    config = tmp_path / "config.yaml"
    for text in ("port : 8001\n", '"port": 8001\n', "{port: 8001, host: '127.0.0.1'}\n"):
        config.write_text(text, encoding="utf-8")
        assert effective_address(Path(sys.executable), config, env) == {
            "host": "127.0.0.1",
            "port": 8001,
        }, text
    missing = effective_address(Path(sys.executable), tmp_path / "missing.yaml", env)
    assert missing == {"host": "127.0.0.1", "port": 8000}
    assert effective_address(Path(sys.executable), config, {**env, "AIDO_PORT": "8002"}) == {
        "host": "127.0.0.1",
        "port": 8002,
    }
    config.write_text("port: [\n", encoding="utf-8")  # unreadable for that version
    assert effective_address(Path(sys.executable), config, env) is None
    assert effective_address(tmp_path / "no-python.exe", config, env) is None


def test_schema_rollback_health_checks_the_address_the_old_version_reads(
    tmp_path: Path, monkeypatch
) -> None:  # noqa: ANN001
    import aido.updater.launcher as launcher_module

    from engine_helpers import own_sources_env

    monkeypatch.setattr(launcher_module, "version_python", lambda root, tag: Path(sys.executable))
    root, data = tmp_path / "install", _data(tmp_path)
    (root / "versions" / "v1.0.0").mkdir(parents=True)
    (root / "versions" / "v1.0.0" / "aido-version.json").write_text(
        '{"coordination_protocol": 1}', encoding="utf-8"
    )
    config = data / "config.yaml"
    config.write_text('"port": 8001\n', encoding="utf-8")
    old = Launcher.snapshot(data, config, data / "update-backups" / "old")
    seen: list[tuple[str, int]] = []

    class Probe(Launcher):
        def server_env(self, tag):  # noqa: ANN001, ANN202 - this checkout plays the old version
            return own_sources_env(super().server_env(tag))

        def start(self, tag, token=None):  # noqa: ANN001, ANN202 - test double
            return _Done()

        def healthy(self, process, host, port, version):  # noqa: ANN001, ANN202
            seen.append((host, port))
            return True, "ok"

    inst = Installation(root)
    inst.save({"current": "v2.0.0"})
    inst.request_switch(
        "v1.0.0", kind="rollback", data_dir=data, config_file=config, port=8000, restore_backup=old
    )
    env = {k: v for k, v in __import__("os").environ.items() if k not in ("AIDO_HOST", "AIDO_PORT")}
    Probe(root, env=env).switch()
    assert seen == [("127.0.0.1", 8001)]  # the old line parser read 8000 here
    assert inst.data()["current"] == "v1.0.0"


def test_no_update_or_rollback_while_the_launcher_has_not_confirmed_the_switch(
    tmp_path: Path,
) -> None:
    from aido.config import AidoConfig, AidoPaths
    from aido.updater.service import UpdateError, UpdateService

    from engine_helpers import make_env

    env = make_env(tmp_path / "e")
    root = tmp_path / "install"
    inst = Installation(root)
    inst.save({"current": "v1.0.0", "switching": {"from": "v1.0.0", "to": "v1.1.0"}})
    service = UpdateService(
        env.orchestrator,
        AidoConfig(),
        AidoPaths(config_dir=tmp_path, data_dir=tmp_path),
        None,
        env={"AIDO_INSTALL_ROOT": str(root), "AIDO_LAUNCHED_VERSION": "v1.1.0"},
    )
    assert any("Versionswechsel" in b for b in service.blockers())
    with pytest.raises(UpdateError, match="Versionswechsel"):
        service._reserve()  # noqa: SLF001
    assert env.orchestrator.maintenance == UpdateService.UNCONFIRMED  # not the reservation's
    _confirm(root, "v1.1.0", env.orchestrator)
    assert service.blockers() == []


@pytest.mark.parametrize("failure", ["address", "snapshot", "record"])
def test_a_pending_data_restore_that_cannot_be_withdrawn_starts_no_server(
    tmp_path: Path, monkeypatch, failure: str
) -> None:  # noqa: ANN001
    """Re-check C2: otherwise the next start would erase the work taken in meanwhile."""
    import aido.updater.launcher as launcher_module

    monkeypatch.setattr(launcher_module, "LAUNCHER_LOCK_WAIT", 0.0)
    root, data = tmp_path / "install", _data(tmp_path)
    (root / "versions" / "v1.0.0").mkdir(parents=True)
    (root / "versions" / "v1.0.0" / "aido-version.json").write_text(
        '{"coordination_protocol": 1}', encoding="utf-8"
    )
    old = Launcher.snapshot(data, None, data / "update-backups" / "old")
    inst = Installation(root)
    inst.save({"current": "v2.0.0", "previous": "v1.0.0"})
    inst.request_switch(
        "v1.0.0", kind="rollback", data_dir=data, config_file=None, port=8000, restore_backup=old
    )
    started: list[str] = []
    real_write = launcher_module.write_json

    def install_json_locked(path: Path, payload: dict) -> None:  # noqa: ANN001
        if path.name == "install.json" and "pending" not in payload:
            raise PermissionError(13, "locked by another program")
        real_write(path, payload)

    class Quiet(Launcher):
        def start(self, tag, token=None):  # noqa: ANN001, ANN202 - test double
            started.append(tag)
            return _Done()

        def restored_address(self, tag, backup):  # noqa: ANN001, ANN202
            return None if failure == "address" else {"host": "127.0.0.1", "port": 8000}

        @staticmethod
        def snapshot(*a: object):  # noqa: ANN205 - test double
            if failure == "snapshot":
                raise OSError(28, "No space left on device")
            return Launcher.snapshot(*a)  # "record": the switch record cannot be written

    monkeypatch.setattr(launcher_module, "write_json", install_json_locked)
    assert Quiet(root).run() == 3
    assert started == []
    assert inst.data()["pending"]["restore_backup"]["path"] == old["path"]  # still visible


def test_a_plain_update_that_cannot_be_withdrawn_keeps_data_closed(
    tmp_path: Path, monkeypatch
) -> None:  # noqa: ANN001
    import aido.updater.launcher as launcher_module

    monkeypatch.setattr(launcher_module, "LAUNCHER_LOCK_WAIT", 0.0)
    root, data = tmp_path / "install", _data(tmp_path)
    (root / "versions" / "v2.0.0").mkdir(parents=True)
    (root / "versions" / "v2.0.0" / "aido-version.json").write_text(
        '{"coordination_protocol": 1}', encoding="utf-8"
    )
    inst = Installation(root)
    inst.save({"current": "v1.0.0"})
    inst.request_switch("v2.0.0", kind="update", data_dir=data, config_file=None, port=8000)
    started: list[str] = []
    real_write = launcher_module.write_json

    def install_json_locked(path: Path, payload: dict) -> None:  # noqa: ANN001
        if path.name == "install.json" and "pending" not in payload:
            raise PermissionError(13, "locked by another program")
        real_write(path, payload)

    class FullDisk(Launcher):
        def start(self, tag, token=None):  # noqa: ANN001, ANN202 - test double
            started.append(tag)
            return _Done()

        @staticmethod
        def snapshot(*_a: object):  # noqa: ANN205 - test double
            raise OSError(28, "No space left on device")

    monkeypatch.setattr(launcher_module, "write_json", install_json_locked)
    assert FullDisk(root).run() == 3
    assert started == []  # all pending operations now keep the common barrier closed


class _Alive:
    """A started server process that runs until it is stopped."""

    pid = 0
    returncode = None

    def __init__(self) -> None:
        self.stopped = False

    def poll(self) -> int | None:
        return 0 if self.stopped else None

    def terminate(self) -> None:
        self.stopped = True
        self.returncode = 1

    kill = terminate

    def wait(self, *_a: object) -> int:
        return 1


def test_an_unconfirmed_switch_stops_the_new_server(tmp_path: Path, monkeypatch) -> None:  # noqa: ANN001
    """Re-check C3 finding 1: the recorded switch would later erase the work it takes."""
    import aido.updater.launcher as launcher_module

    monkeypatch.setattr(launcher_module, "LAUNCHER_LOCK_WAIT", 0.0)
    monkeypatch.setattr(launcher_module.time, "sleep", lambda _s: None)
    root, data = tmp_path / "install", _data(tmp_path)
    (root / "versions" / "v2.0.0").mkdir(parents=True)
    (root / "versions" / "v2.0.0" / "aido-version.json").write_text(
        '{"coordination_protocol": 1}', encoding="utf-8"
    )
    inst = Installation(root)
    inst.save({"current": "v1.0.0"})
    inst.request_switch("v2.0.0", kind="update", data_dir=data, config_file=None, port=8000)
    servers: list[_Alive] = []
    real_write = launcher_module.write_json

    def confirmation_fails(path: Path, payload: dict) -> None:  # noqa: ANN001
        if path.name == "install.json" and payload.get("current") == "v2.0.0":
            raise PermissionError(13, "locked by another program")
        real_write(path, payload)

    class Probe(Launcher):
        def start(self, tag, token=None):  # noqa: ANN001, ANN202 - test double
            servers.append(_Alive())
            return servers[-1]

        def healthy(self, process, host, port, version):  # noqa: ANN001, ANN202
            return True, "ok"

    monkeypatch.setattr(launcher_module, "write_json", confirmation_fails)
    assert Probe(root).run() == 3
    assert len(servers) == 1 and servers[0].stopped  # no unconfirmed server keeps running
    assert inst.data()["current"] == "v1.0.0" and inst.data()["switching"]["to"] == "v2.0.0"


@pytest.mark.parametrize("failures", [2, 99])
def test_a_read_error_never_looks_like_nothing_pending(
    tmp_path: Path, monkeypatch, failures: int
) -> None:  # noqa: ANN001
    """Re-check C3 finding 2: a transient read error must not skip a recorded switch."""
    import aido.updater.launcher as launcher_module

    monkeypatch.setattr(launcher_module, "LAUNCHER_LOCK_WAIT", 0.0)
    monkeypatch.setattr(launcher_module, "RECOVERY_GRACE", 0.0)
    monkeypatch.setattr(launcher_module, "RECOVERY_WAIT", 0.0)
    monkeypatch.setattr(launcher_module, "port_answers", lambda host, port: False)
    monkeypatch.setattr(launcher_module.time, "sleep", lambda _s: None)
    root, data = tmp_path / "install", _data(tmp_path)
    _interrupted(root, data)
    before = (root / "install.json").read_bytes()
    with closing(sqlite3.connect(data / "aido.db")) as conn, conn:
        conn.execute("INSERT INTO t VALUES ('written by the new version before the crash')")
    real_read = Path.read_text
    calls = {"n": 0}

    def flaky(self: Path, *a: object, **k: object) -> str:
        if self.name == "install.json" and calls["n"] < failures:
            calls["n"] += 1
            raise PermissionError(13, "being replaced")
        return real_read(self, *a, **k)

    monkeypatch.setattr(Path, "read_text", flaky)
    started: list[str] = []

    class Quiet(Launcher):
        def start(self, tag, token=None):  # noqa: ANN001, ANN202 - test double
            started.append(tag)
            return _Done()

    if failures == 99:  # stays unreadable: nothing starts, nothing is overwritten
        assert Quiet(root).run() == 3
        assert started == []
        monkeypatch.setattr(Path, "read_text", real_read)
        assert (root / "install.json").read_bytes() == before
        return
    assert Quiet(root).run() == 0
    assert started == ["v1.0.0"]  # the interrupted switch was rolled back, not skipped
    assert "switching" not in Installation(root).data()
    with closing(sqlite3.connect(data / "aido.db")) as conn:
        assert [r[0] for r in conn.execute("SELECT v FROM t")] == ["snapshot"]


def _confirm(root: Path, version: str, orchestrator: object) -> None:
    """What the launcher writes after the health check; the server's barrier then lifts."""
    import time as time_module

    Installation(root).save({"current": version, "previous": "v1.0.0"})
    deadline = time_module.monotonic() + 10
    while orchestrator.maintenance is not None and time_module.monotonic() < deadline:  # type: ignore[attr-defined]
        time_module.sleep(0.05)
    assert orchestrator.maintenance is None  # type: ignore[attr-defined]


def _target_service(tmp_path: Path, install: dict):  # noqa: ANN202
    from aido.config import AidoConfig, AidoPaths
    from aido.updater.service import UpdateService

    from engine_helpers import make_env

    env = make_env(tmp_path / "e")
    root = tmp_path / "install"
    Installation(root).save(install)
    service = UpdateService(
        env.orchestrator,
        AidoConfig(),
        AidoPaths(config_dir=tmp_path, data_dir=tmp_path),
        None,
        env={"AIDO_INSTALL_ROOT": str(root), "AIDO_LAUNCHED_VERSION": "v1.1.0"},
    )
    return env, root, service


def test_the_unconfirmed_target_takes_no_work_until_the_launcher_confirms(
    tmp_path: Path, monkeypatch
) -> None:  # noqa: ANN001
    """Overall review finding 1: work taken before the confirmation could be rolled back."""
    from aido.engine.planning import PlanningService
    from aido.engine.scheduler import RunStartError
    from aido.updater.service import UpdateService

    monkeypatch.setattr(UpdateService, "CONFIRM_POLL", 0.02)
    env, root, _ = _target_service(
        tmp_path, {"current": "v1.0.0", "switching": {"from": "v1.0.0", "to": "v1.1.0"}}
    )
    assert env.orchestrator.maintenance == UpdateService.UNCONFIRMED
    with pytest.raises(RunStartError):
        env.orchestrator.start_run(env.project_id)
    plan = env.store.create_plan(
        env.project_id,
        request_text="x",
        context_text="",
        harness="mock-planner",
        model=None,
        effort=None,
        status="waiting_limit",
        resume_at=env.clock.now,
    )
    assert PlanningService(env.orchestrator).resume_due() == 0
    assert env.store.get_plan(plan["id"])["status"] == "waiting_limit"
    _confirm(root, "v1.1.0", env.orchestrator)  # the barrier lifts by itself


def test_a_target_that_was_not_confirmed_keeps_the_barrier(tmp_path: Path, monkeypatch) -> None:  # noqa: ANN001
    import time as time_module

    from aido.updater.service import UpdateService

    monkeypatch.setattr(UpdateService, "CONFIRM_POLL", 0.02)
    env, root, _ = _target_service(
        tmp_path, {"current": "v1.0.0", "switching": {"from": "v1.0.0", "to": "v1.1.0"}}
    )
    Installation(root).save({"current": "v1.0.0", "failed": "v1.1.0"})  # rolled back instead
    time_module.sleep(0.3)
    assert env.orchestrator.maintenance == UpdateService.UNCONFIRMED
    _confirm(root, "v1.1.0", env.orchestrator)  # (ends the waiting thread of this test)


def test_an_ordinary_start_has_no_barrier(tmp_path: Path) -> None:
    env, _, _ = _target_service(tmp_path, {"current": "v1.1.0"})
    assert env.orchestrator.maintenance is None


def test_a_withdrawal_that_cannot_read_install_json_keeps_the_maintenance_lock(
    tmp_path: Path, monkeypatch
) -> None:  # noqa: ANN001
    """Overall review finding 2: an unread file only seemed withdrawn."""
    import aido.updater.launcher as launcher_module

    monkeypatch.setattr(launcher_module.time, "sleep", lambda _s: None)
    env, root, service = _target_service(tmp_path, {"current": "v1.1.0"})
    old = {"path": str(tmp_path), "schema": 5}
    inst = Installation(root)
    (root / "versions" / "v1.0.0").mkdir(parents=True)
    (root / "versions" / "v1.0.0" / "aido-version.json").write_text(
        '{"coordination_protocol": 1}', encoding="utf-8"
    )
    inst.request_switch(
        "v1.0.0", kind="rollback", data_dir=tmp_path, config_file=None, port=1, restore_backup=old
    )
    service._reserve()  # noqa: SLF001
    before = (root / "install.json").read_bytes()
    real_read = Path.read_text

    def unreadable(self: Path, *a: object, **k: object) -> str:
        if self.name == "install.json":
            raise PermissionError(13, "locked by another program")
        return real_read(self, *a, **k)

    monkeypatch.setattr(Path, "read_text", unreadable)
    service._abort(inst)  # noqa: SLF001
    monkeypatch.setattr(Path, "read_text", real_read)
    assert env.orchestrator.maintenance is not None  # no new work under the pending restore
    assert (root / "install.json").read_bytes() == before  # and no stub written over it
    with pytest.raises(OSError):
        monkeypatch.setattr(Path, "read_text", unreadable)
        inst.request_switch("v1.0.0", kind="rollback", data_dir=tmp_path, config_file=None, port=1)
    monkeypatch.setattr(Path, "read_text", real_read)
    assert (root / "install.json").read_bytes() == before


def test_no_write_is_accepted_while_a_rollback_could_still_erase_it(make_client) -> None:  # noqa: ANN001
    """Overall re-check: tasks, rules or plan imports taken now would be lost by a restore."""
    from aido.config import AidoConfig, default_paths
    from aido.engine.factory import build_orchestrator
    from aido.storage import initialize_database
    from aido.updater.service import UpdateService

    paths = default_paths()
    database = initialize_database(paths.data_dir)
    orchestrator = build_orchestrator(AidoConfig(), paths, database)
    client = make_client(orchestrator=orchestrator, database=database)
    for state in (UpdateService.UNCONFIRMED, UpdateService.WITHDRAW_FAILED):
        orchestrator.maintenance = state
        refused = client.post("/api/projects", json={})
        assert refused.status_code == 409 and "gesperrt" in refused.json()["detail"]
        assert client.get("/api/projects").status_code == 200  # reading stays possible
    orchestrator.maintenance = "Ein AIDO-Update wird vorbereitet."  # snapshot comes later
    assert client.post("/api/projects", json={}).status_code == 422  # writes reach the API
    orchestrator.maintenance = None
    assert client.post("/api/projects", json={}).status_code == 422
