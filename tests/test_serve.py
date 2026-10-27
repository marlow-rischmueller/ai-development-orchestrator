from __future__ import annotations

import json
import os
import signal
import socket
import sqlite3
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from typer.testing import CliRunner

import aido.cli
from aido.cli import app

from engine_helpers import own_sources_env

runner = CliRunner()


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


class FakeRunServer:
    """Stands in for Uvicorn; records what ``aido serve`` would have served."""

    def __init__(self, raises: BaseException | None = None) -> None:
        self.raises = raises
        self.calls: list[dict[str, Any]] = []

    def __call__(
        self,
        web_app: FastAPI,
        sock: socket.socket,
        host: str,
        port: int,
        lifecycle: object = None,
    ) -> None:
        self.calls.append(
            {
                "app": web_app,
                "sockname": sock.getsockname(),
                "host": host,
                "port": port,
                "lifecycle": lifecycle,
            }
        )
        if self.raises is not None:
            raise self.raises


def test_help_lists_serve() -> None:
    result = runner.invoke(app, ["--help"])
    assert result.exit_code == 0
    assert "serve" in result.output


def test_serve_starts_on_configured_loopback_port(
    monkeypatch: pytest.MonkeyPatch, isolated_aido_env: Path
) -> None:
    port = free_port()
    monkeypatch.setenv("AIDO_PORT", str(port))
    fake = FakeRunServer()
    monkeypatch.setattr(aido.cli, "run_server", fake)
    result = runner.invoke(app, ["serve"])
    assert result.exit_code == 0, result.output
    assert f"http://127.0.0.1:{port}" in result.output
    assert "stopped" in result.output
    assert len(fake.calls) == 1
    assert fake.calls[0]["sockname"] == ("127.0.0.1", port)
    assert (fake.calls[0]["host"], fake.calls[0]["port"]) == ("127.0.0.1", port)
    assert (isolated_aido_env / "aido.db").is_file()


def test_serve_keeps_existing_database(
    monkeypatch: pytest.MonkeyPatch, isolated_aido_env: Path
) -> None:
    # The background scheduler writes its lease; without it the file must stay identical.
    isolated_aido_env.mkdir(parents=True, exist_ok=True)
    (isolated_aido_env / "config.yaml").write_text("scheduler_enabled: false\n", encoding="utf-8")
    monkeypatch.setenv("AIDO_PORT", str(free_port()))
    monkeypatch.setattr(aido.cli, "run_server", FakeRunServer())
    assert runner.invoke(app, ["serve"]).exit_code == 0
    db = isolated_aido_env / "aido.db"
    before = db.read_bytes()
    monkeypatch.setenv("AIDO_PORT", str(free_port()))
    assert runner.invoke(app, ["serve"]).exit_code == 0
    assert db.read_bytes() == before


def test_serve_ctrl_c_exits_cleanly(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AIDO_PORT", str(free_port()))
    monkeypatch.setattr(aido.cli, "run_server", FakeRunServer(raises=KeyboardInterrupt()))
    result = runner.invoke(app, ["serve"])
    assert result.exit_code == 0, result.output
    assert "stopped" in result.output


@pytest.mark.parametrize("host", ["0.0.0.0", "192.168.1.10", "::"])  # noqa: S104
def test_serve_rejects_non_loopback_host(
    monkeypatch: pytest.MonkeyPatch, isolated_aido_env: Path, host: str
) -> None:
    monkeypatch.setenv("AIDO_HOST", host)
    fake = FakeRunServer()
    monkeypatch.setattr(aido.cli, "run_server", fake)
    result = runner.invoke(app, ["serve"])
    assert result.exit_code == 1
    assert "loopback" in result.output
    assert fake.calls == []
    assert not isolated_aido_env.exists()


def test_serve_rejects_non_loopback_host_in_config_file(
    monkeypatch: pytest.MonkeyPatch, isolated_aido_env: Path
) -> None:
    isolated_aido_env.mkdir(parents=True)
    (isolated_aido_env / "config.yaml").write_text("host: 0.0.0.0\n", encoding="utf-8")
    fake = FakeRunServer()
    monkeypatch.setattr(aido.cli, "run_server", fake)
    result = runner.invoke(app, ["serve"])
    assert result.exit_code == 1
    assert "loopback" in result.output
    assert fake.calls == []
    assert not (isolated_aido_env / "aido.db").exists()


def test_serve_reports_port_in_use(
    monkeypatch: pytest.MonkeyPatch, isolated_aido_env: Path
) -> None:
    fake = FakeRunServer()
    monkeypatch.setattr(aido.cli, "run_server", fake)
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as busy:
        busy.bind(("127.0.0.1", 0))
        busy.listen()
        port = busy.getsockname()[1]
        monkeypatch.setenv("AIDO_PORT", str(port))
        result = runner.invoke(app, ["serve"])
    assert result.exit_code == 1
    assert f"cannot listen on http://127.0.0.1:{port}" in result.output
    assert fake.calls == []
    assert not isolated_aido_env.exists()


def test_serve_reports_storage_errors(
    monkeypatch: pytest.MonkeyPatch, isolated_aido_env: Path
) -> None:
    isolated_aido_env.parent.mkdir(parents=True, exist_ok=True)
    isolated_aido_env.write_text("not a directory", encoding="utf-8")
    monkeypatch.setenv("AIDO_PORT", str(free_port()))
    fake = FakeRunServer()
    monkeypatch.setattr(aido.cli, "run_server", fake)
    result = runner.invoke(app, ["serve"])
    assert result.exit_code == 1
    assert "not a directory" in result.output
    assert fake.calls == []


def test_help_and_version_do_not_create_files(isolated_aido_env: Path) -> None:
    for args in (["--help"], ["--version"], ["serve", "--help"]):
        assert runner.invoke(app, args).exit_code == 0
    assert not isolated_aido_env.exists()


def _get_json(url: str) -> Any:
    with urllib.request.urlopen(url, timeout=2) as response:  # noqa: S310 - fixed loopback URL
        return json.loads(response.read())


@pytest.mark.loopback
def test_real_server_serves_dashboard_and_stops(isolated_aido_env: Path) -> None:
    """Start ``aido serve`` as a real process on a loopback port, query it, stop it."""
    port = free_port()
    env = own_sources_env(
        {**os.environ, "AIDO_PORT": str(port), "AIDO_HOME": str(isolated_aido_env)}
    )
    creationflags = subprocess.CREATE_NEW_PROCESS_GROUP if sys.platform == "win32" else 0
    proc = subprocess.Popen(  # noqa: S603 - fixed argument list, no shell
        [sys.executable, "-m", "aido", "serve"],
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        creationflags=creationflags,
    )
    base = f"http://127.0.0.1:{port}"
    try:
        deadline = time.monotonic() + 20
        health = None
        while time.monotonic() < deadline and proc.poll() is None:
            try:
                health = _get_json(f"{base}/api/health")
                break
            except OSError:
                time.sleep(0.1)
        assert health is not None and health["status"] == "ok", "server did not start"
        assert _get_json(f"{base}/api/projects") == {"projects": []}
        with urllib.request.urlopen(f"{base}/", timeout=2) as response:  # noqa: S310
            assert b"AIDO" in response.read()
    finally:
        if sys.platform == "win32":
            proc.send_signal(signal.CTRL_BREAK_EVENT)
        else:
            proc.send_signal(signal.SIGINT)
        try:
            output, _ = proc.communicate(timeout=20)
        except subprocess.TimeoutExpired:
            proc.kill()
            output, _ = proc.communicate()
    if sys.platform != "win32":
        assert proc.returncode == 0, output
        assert "AIDO dashboard stopped." in output
    assert (isolated_aido_env / "aido.db").is_file()


def test_serve_rejects_relative_aido_home(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("AIDO_HOME", "relative-home")
    monkeypatch.setenv("AIDO_PORT", str(free_port()))
    fake = FakeRunServer()
    monkeypatch.setattr(aido.cli, "run_server", fake)
    result = runner.invoke(app, ["serve"])
    assert result.exit_code == 1
    assert "AIDO_HOME must be an absolute path" in result.output
    assert fake.calls == []
    assert not (tmp_path / "relative-home").exists()


def test_doctor_reports_relative_aido_home(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("AIDO_HOME", "relative-home")
    monkeypatch.setattr(aido.cli, "run_checks", list)
    result = runner.invoke(app, ["doctor"])
    assert result.exit_code == 1
    assert "AIDO_HOME must be an absolute path" in result.output
    assert not (tmp_path / "relative-home").exists()


@pytest.mark.skipif(os.name != "posix", reason="POSIX permission bits")
def test_serve_refuses_shared_data_directory(
    monkeypatch: pytest.MonkeyPatch, isolated_aido_env: Path
) -> None:
    isolated_aido_env.mkdir(parents=True)
    isolated_aido_env.chmod(0o755)
    monkeypatch.setenv("AIDO_PORT", str(free_port()))
    fake = FakeRunServer()
    monkeypatch.setattr(aido.cli, "run_server", fake)
    result = runner.invoke(app, ["serve"])
    assert result.exit_code == 1
    assert "allow access by other users" in result.output
    assert "chmod 700" in result.output
    assert fake.calls == []
    assert isolated_aido_env.stat().st_mode & 0o777 == 0o755
    assert not (isolated_aido_env / "aido.db").exists()


def test_serve_refuses_inconsistent_schema(
    monkeypatch: pytest.MonkeyPatch, isolated_aido_env: Path
) -> None:
    monkeypatch.setenv("AIDO_PORT", str(free_port()))
    monkeypatch.setattr(aido.cli, "run_server", FakeRunServer())
    assert runner.invoke(app, ["serve"]).exit_code == 0
    db = isolated_aido_env / "aido.db"
    with sqlite3.connect(db) as conn:
        conn.execute("DROP TABLE projects")
    conn.close()
    before = db.read_bytes()
    fake = FakeRunServer()
    monkeypatch.setattr(aido.cli, "run_server", fake)
    monkeypatch.setenv("AIDO_PORT", str(free_port()))
    result = runner.invoke(app, ["serve"])
    assert result.exit_code == 1
    assert "missing table 'projects'" in result.output
    assert fake.calls == []
    assert db.read_bytes() == before


def test_serve_refuses_unexpected_trigger(
    monkeypatch: pytest.MonkeyPatch, isolated_aido_env: Path
) -> None:
    monkeypatch.setenv("AIDO_PORT", str(free_port()))
    monkeypatch.setattr(aido.cli, "run_server", FakeRunServer())
    assert runner.invoke(app, ["serve"]).exit_code == 0
    db = isolated_aido_env / "aido.db"
    with sqlite3.connect(db) as conn:
        conn.execute(
            "INSERT INTO projects (id, name, local_path, created_at) "
            "VALUES ('id1', 'kept', '/existing/repo', '2026-01-01T00:00:00')"
        )
        conn.execute(
            "CREATE TRIGGER block_inserts BEFORE INSERT ON projects "
            "BEGIN SELECT RAISE(ABORT, 'blocked'); END"
        )
    conn.close()
    before = db.read_bytes()
    fake = FakeRunServer()
    monkeypatch.setattr(aido.cli, "run_server", fake)
    monkeypatch.setenv("AIDO_PORT", str(free_port()))
    result = runner.invoke(app, ["serve"])
    assert result.exit_code == 1
    assert "unexpected trigger 'block_inserts'" in result.output
    assert "left unchanged" in result.output
    assert fake.calls == []
    assert db.read_bytes() == before


def test_serve_ends_before_port_and_database_when_its_start_was_withdrawn(
    monkeypatch: pytest.MonkeyPatch, isolated_aido_env: Path, tmp_path: Path
) -> None:
    from aido.updater.launcher import server_lock_free

    root = tmp_path / "install"
    root.mkdir()
    (root / "install.json").write_text(json.dumps({"current": "v1.0.0"}), encoding="utf-8")
    port = free_port()
    monkeypatch.setenv("AIDO_PORT", str(port))
    monkeypatch.setenv("AIDO_INSTALL_ROOT", str(root))
    monkeypatch.setenv("AIDO_LAUNCH_TOKEN", "withdrawn")
    fake = FakeRunServer()
    monkeypatch.setattr(aido.cli, "run_server", fake)
    result = runner.invoke(app, ["serve"])
    assert result.exit_code == 1 and "withdrew" in result.output
    assert fake.calls == [] and not (isolated_aido_env / "aido.db").exists()
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", port))  # the port was never taken
    assert server_lock_free(root)  # and the lock is free again

    (root / "install.json").write_text(
        json.dumps({"current": "v1.0.0", "launch": "withdrawn"}), encoding="utf-8"
    )
    result = runner.invoke(app, ["serve"])
    assert result.exit_code == 0, result.output
    assert len(fake.calls) == 1
