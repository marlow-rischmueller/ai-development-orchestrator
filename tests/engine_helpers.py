"""Shared fixtures for task-engine tests: temporary Git repo, fake clock, fake agents."""

from __future__ import annotations

import os
import shutil
import subprocess
import threading
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path

from aido.agents.base import AgentError, ReviewRequest, ReviewResult, WorkerRequest, WorkerResult
from aido.agents.mock import MockPlanner, MockReviewer, MockWorker
from aido.engine.scheduler import AgentSet, Orchestrator
from aido.engine.service import SchedulerService
from aido.engine.testrun import TestOutcome
from aido.git.repo import GitRepo
from aido.models import ProjectSettings
from aido.storage import ProjectStore, initialize_database
from aido.storage.engine import EngineStore

TEST_COMMANDS = {"python-unittest": ("python", "-m", "unittest", "discover", "-v")}
# This checkout's sources (pytest adds them via pythonpath = ["src"]).
SOURCES = Path(__file__).resolve().parents[1] / "src"


def own_sources_env(base: dict[str, str] | None = None) -> dict[str, str]:
    """Environment for a child Python that must run this checkout's code.

    pytest's ``pythonpath`` does not reach child processes; without this they would import
    an editable install of another checkout (e.g. the stable AIDO) - or, in the sandbox,
    nothing at all.
    """
    env = dict(os.environ if base is None else base)
    env["PYTHONPATH"] = os.pathsep.join(p for p in (str(SOURCES), env.get("PYTHONPATH")) if p)
    return env


def git(repo: Path, *args: str) -> str:
    exe = shutil.which("git")
    assert exe is not None
    completed = subprocess.run(  # noqa: S603 - fixed argument list
        [exe, "-C", str(repo), *args], capture_output=True, text=True, check=True, timeout=60
    )
    return completed.stdout.strip()


def make_repo(path: Path) -> Path:
    path.mkdir(parents=True)
    git(path, "init", "--quiet", "-b", "main")
    git(path, "config", "user.name", "Test User")
    git(path, "config", "user.email", "test@example.invalid")
    git(path, "config", "core.autocrlf", "false")
    (path / "README.md").write_text("# demo\n", encoding="utf-8")
    (path / "test_demo.py").write_text(
        "import unittest\n\n\nclass T(unittest.TestCase):\n"
        "    def test_ok(self):\n        self.assertTrue(True)\n",
        encoding="utf-8",
    )
    git(path, "add", "-A")
    git(path, "commit", "--quiet", "-m", "initial")
    return path


@dataclass
class FakeClock:
    now: datetime = field(default_factory=lambda: datetime(2026, 10, 25, 20, 0, tzinfo=UTC))

    def __call__(self) -> datetime:
        return self.now

    def advance(self, **kwargs: float) -> None:
        self.now += timedelta(**kwargs)


@dataclass
class FakeTestRunner:
    """Passes unless ``fail_for`` returns True for the checkout; records every call."""

    fail_for: Callable[[Path], bool] = lambda _cwd: False
    calls: list[Path] = field(default_factory=list)

    def run(
        self,
        argv: Sequence[str],
        *,
        cwd: Path,
        timeout: float,
        log_path: Path | None,
        cancel: threading.Event,
    ) -> TestOutcome:
        self.calls.append(cwd)
        now = datetime.now(UTC)
        failed = self.fail_for(cwd)
        return TestOutcome(
            "failed" if failed else "passed",
            1 if failed else 0,
            tuple(argv),
            log_path,
            now,
            now,
            "FAILED (failures=1)" if failed else "OK",
        )


class ScriptedWorker(MockWorker):
    """MockWorker that raises queued errors before doing real work."""

    def __init__(self, errors: Sequence[AgentError] = ()) -> None:
        self.errors = list(errors)
        self.requests: list[WorkerRequest] = []

    def implement(self, request: WorkerRequest) -> WorkerResult:
        self.requests.append(request)
        if self.errors:
            raise self.errors.pop(0)
        return super().implement(request)


class ScriptedReviewer(MockReviewer):
    def __init__(self, errors: Sequence[AgentError] = (), always_fail: AgentError | None = None):
        self.errors = list(errors)
        self.always_fail = always_fail
        self.requests: list[ReviewRequest] = []

    def review(self, request: ReviewRequest) -> ReviewResult:
        self.requests.append(request)
        if self.always_fail is not None:
            raise self.always_fail
        if self.errors:
            raise self.errors.pop(0)
        return super().review(request)


@dataclass
class Env:
    tmp: Path
    repo: Path
    store: EngineStore
    orchestrator: Orchestrator
    project_id: str
    clock: FakeClock
    worker: ScriptedWorker
    reviewer: ScriptedReviewer
    tests: FakeTestRunner

    def service(self) -> SchedulerService:
        return SchedulerService(self.orchestrator)

    def run_all(self, max_ticks: int = 500) -> int:
        return self.service().run_until_idle(max_ticks)

    def task(self, key: str):  # noqa: ANN201 - test helper
        return next(t for t in self.store.list_tasks(self.project_id) if t.key == key)

    def tick_until(self, run_id: str, key: str, status: object, max_ticks: int = 200) -> None:
        """Tick until task ``key`` reaches ``status``; fails (instead of spinning) otherwise.

        With the fake clock a scheduled retry never becomes due, so an unexpected detour
        (e.g. a Git error on a too long path) would otherwise loop forever.
        """
        for _ in range(max_ticks):
            if self.task(key).status is status:
                return
            self.orchestrator.tick(run_id)
        events = [f"{e.type}: {e.message[:200]}" for e in self.store.events(run_id=run_id)[-5:]]
        raise AssertionError(f"{key} is {self.task(key).status}, not {status}; last: {events}")


def make_env(
    tmp: Path,
    *,
    worker: ScriptedWorker | None = None,
    reviewer: ScriptedReviewer | None = None,
    tests: FakeTestRunner | None = None,
    allow_real: bool = False,
    sandbox_runner: FakeTestRunner | None = None,
    sandbox: object = None,
    **settings: object,
) -> Env:
    repo = make_repo(tmp / "project")
    data_dir = tmp / "data"
    database = initialize_database(data_dir)
    project = ProjectStore(database).add("demo", repo)
    store = EngineStore(database)
    values: dict[str, object] = {
        "test_command_id": "python-unittest",
        "trusted_local_code": True,
        "isolation": "none",
    }
    values.update(settings)
    store.update_settings(project.id, ProjectSettings.model_validate(values), 1)
    clock = FakeClock()
    worker = worker or ScriptedWorker()
    reviewer = reviewer or ScriptedReviewer()
    tests = tests or FakeTestRunner()
    hooks = data_dir / "hooks-disabled"
    orchestrator = Orchestrator(
        store=store,
        data_dir=data_dir,
        test_commands=TEST_COMMANDS,
        agents=lambda _settings: AgentSet(worker=worker, reviewer=reviewer, planner=MockPlanner()),
        test_runner=tests,
        git=lambda path: GitRepo(path, hooks_dir=hooks),
        allow_real_agent_calls=allow_real,
        clock=clock,
        sandbox=sandbox,
        sandbox_runner=sandbox_runner,
    )
    return Env(tmp, repo, store, orchestrator, project.id, clock, worker, reviewer, tests)
