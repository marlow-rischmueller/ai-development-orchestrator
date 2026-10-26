from __future__ import annotations

import contextlib
import faulthandler
import json
import os
import platform
import shutil
import socket
import subprocess
import threading
import time
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from aido.config import AidoConfig, default_paths
from aido.doctor import CheckResult, Status
from aido.storage import initialize_database
from aido.web.app import create_app

LOCAL_BASE_URL = "http://127.0.0.1:8000"
LOOPBACK_PROBE_SECONDS = 5.0
# A single test that runs longer than this is treated as hung: all thread stacks are written to
# stderr and the test process ends (a finite, diagnosable failure instead of an endless run).
TEST_TIMEOUT_SECONDS = float(os.environ.get("AIDO_TEST_TIMEOUT", "300"))
# Failures are appended here (JSON lines: test id, phase, time, environment, short report), so a
# sporadic failure keeps its identity even if nobody watched the console.
FAILURE_LOG = os.environ.get("AIDO_TEST_FAILURE_LOG", ".pytest-failures.log")
# One file per test process (several sessions may share a folder); "{pid}" is filled in.
RUNNING_LOG = os.environ.get("AIDO_TEST_RUNNING_LOG", ".pytest-running-{pid}.log")


def _running_log() -> Path:
    return Path(RUNNING_LOG.replace("{pid}", str(os.getpid())))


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


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_protocol(item: pytest.Item, nextitem: pytest.Item | None) -> Iterator[None]:
    if TEST_TIMEOUT_SECONDS <= 0:
        yield
        return
    # pytest captures stderr per test, so the stacks go to a file that survives the exit. The
    # file exists only while a test runs; one left behind is a hang (see pytest_sessionstart).
    try:
        running = open(_running_log(), "w", encoding="utf-8")  # noqa: PTH123, SIM115
    except OSError:
        running = None
    if running is not None:
        running.write(f"{item.nodeid}\n{time.strftime('%Y-%m-%dT%H:%M:%S%z')}\n")
        running.flush()
        faulthandler.dump_traceback_later(TEST_TIMEOUT_SECONDS, exit=True, file=running)
    try:
        yield
    finally:
        if running is not None:
            faulthandler.cancel_dump_traceback_later()
            running.close()
            with contextlib.suppress(OSError):
                _running_log().unlink(missing_ok=True)


def pytest_sessionstart(session: pytest.Session) -> None:
    """Turn hangs of earlier sessions (their leftover stack dumps) into failure entries.

    A file with a stack dump belongs to a process the watchdog ended; files of sessions that
    still run (another pytest in the same folder) have no dump and are left alone.
    """
    pattern = Path(RUNNING_LOG.replace("{pid}", "*"))
    for leftover in sorted(pattern.parent.glob(pattern.name)):
        if leftover == _running_log():
            continue
        try:
            text = leftover.read_text(encoding="utf-8")
        except OSError:
            continue
        test, _, rest = text.partition("\n")
        started, _, stacks = rest.partition("\n")
        if "Timeout" not in stacks:
            continue
        _log_failure(
            {
                "test": test,
                "phase": f"hang (> {TEST_TIMEOUT_SECONDS:.0f} s, process ended)",
                "at": started,
                "python": platform.python_version(),
                "platform": platform.platform(),
                "report": stacks[-3000:],
            }
        )
        with contextlib.suppress(OSError):
            leftover.unlink()


def _log_failure(entry: dict[str, object]) -> None:
    try:
        with open(FAILURE_LOG, "a", encoding="utf-8") as log:  # noqa: PTH123
            log.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except OSError:
        pass  # a read-only checkout must not turn a failure report into a crash


def pytest_runtest_logreport(report: pytest.TestReport) -> None:
    if not report.failed:
        return
    entry = {
        "test": report.nodeid,
        "phase": report.when,
        "at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "duration_s": round(report.duration, 2),
        "python": platform.python_version(),
        "platform": platform.platform(),
        "loopback_blocked": LOOPBACK_BLOCKED,
        "cwd": str(Path.cwd()),
        "report": str(report.longrepr)[-3000:],
    }
    _log_failure(entry)
