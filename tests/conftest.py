from __future__ import annotations

import shutil
import socket
import subprocess
import threading
from collections.abc import Callable
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from aido.config import AidoConfig, default_paths
from aido.doctor import CheckResult, Status
from aido.storage import initialize_database
from aido.web.app import create_app

LOCAL_BASE_URL = "http://127.0.0.1:8000"
LOOPBACK_PROBE_SECONDS = 5.0


def _loopback_blocked() -> bool:
    """True if a loopback socket pair cannot be created (e.g. inside AIDO's sandbox).

    On Windows ``socket.socketpair()`` is emulated with a loopback TCP connection; every
    asyncio event loop (FastAPI TestClient, uvicorn) needs one. AIDO's sandbox blocks
    loopback on purpose, and the connection then hangs forever instead of failing.
    """
    done = threading.Event()

    def probe() -> None:
        try:
            first, second = socket.socketpair()
            first.close()
            second.close()
        except OSError:
            return
        done.set()

    threading.Thread(target=probe, daemon=True).start()
    return not done.wait(LOOPBACK_PROBE_SECONDS)


LOOPBACK_BLOCKED = _loopback_blocked()

if LOOPBACK_BLOCKED:

    def _refuse_socketpair(*_args: object, **_kwargs: object) -> tuple[socket.socket, ...]:
        # Fail at once with the reason instead of hanging until the test command's timeout.
        raise RuntimeError(
            "loopback is blocked here (AIDO sandbox): this test needs an asyncio event loop "
            "or a local server. Mark it with @pytest.mark.loopback; marked tests run in the "
            "separate loopback check (pytest -m loopback), see docs/SELF_DEVELOPMENT.md."
        )

    socket.socketpair = _refuse_socketpair  # type: ignore[assignment]


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    # Every test built on the TestClient fixture needs loopback; marking it here keeps
    # the split complete without relying on each test author.
    for item in items:
        if "make_client" in getattr(item, "fixturenames", ()):
            item.add_marker(pytest.mark.loopback)


@pytest.fixture(autouse=True)
def isolated_aido_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Point AIDO at a temporary home so tests never touch real user config."""
    home = tmp_path / "aido-home"
    monkeypatch.setenv("AIDO_HOME", str(home))
    monkeypatch.delenv("AIDO_HOST", raising=False)
    monkeypatch.delenv("AIDO_PORT", raising=False)
    return home


@pytest.fixture
def git_repo(tmp_path: Path) -> Path:
    """A fresh, empty Git working tree in a temporary directory."""
    git = shutil.which("git")
    if git is None:
        pytest.skip("git is not installed")
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(  # noqa: S603 - fixed argument list, no shell
        [git, "init", "--quiet", str(repo)], check=True, timeout=30, capture_output=True
    )
    return repo


def fake_checks() -> list[CheckResult]:
    return [
        CheckResult("Python", Status.OK, required=True, path=Path("/py"), version="3.13.1"),
        CheckResult("Git", Status.OK, required=True, path=Path("/usr/bin/git"), version="git 2.47"),
        CheckResult("Claude Code CLI", Status.MISSING, required=False, detail="not found"),
        CheckResult("Codex CLI", Status.OK, required=False, version="codex 0.50"),
    ]


ClientFactory = Callable[..., TestClient]


@pytest.fixture
def make_client(isolated_aido_env: Path) -> ClientFactory:
    """Build a TestClient for a freshly initialized app in the temporary AIDO home."""

    def factory(**overrides: object) -> TestClient:
        paths = default_paths()
        kwargs: dict[str, object] = {
            "config": AidoConfig(),
            "paths": paths,
            "database": initialize_database(paths.data_dir),
            "checks": fake_checks,
        }
        kwargs.update(overrides)
        return TestClient(create_app(**kwargs), base_url=LOCAL_BASE_URL)  # type: ignore[arg-type]

    return factory
