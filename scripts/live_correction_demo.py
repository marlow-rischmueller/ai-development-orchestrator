"""Live acceptance run for the review-correction loop (AC-03) with real agents.

Usage (needs Claude Code + Codex CLI subscription logins, no API keys):

    python scripts/live_correction_demo.py <empty work directory>

What it does, without any user input after the start:

1. Creates the statskit demo repository and a private AIDO home in the work directory.
2. Adds two dependent tasks (T1 ``mode``, T2 ``summary`` uses ``mode``).
3. Starts a real run. For T1 *attempt 1 only*, the worker is a scripted patch with a genuine,
   requirement-visible defect (ties are not resolved to the smallest value, and no test covers
   ties). This is labelled ``seeded-defect`` in every record. The independent Codex reviewer is
   not told about it.
4. Everything after that is real: Codex reviews the defective commit, AIDO sends the consolidated
   findings to Claude Code, Claude corrects, AIDO tests and Codex re-reviews the new commit, the
   gate integrates it and T2 starts automatically with Claude Code.
5. Prints the report path. Exit code 0 only if T1 needed at least one correction, both tasks
   completed and ``main`` is unchanged.
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from aido.agents.base import WorkerRequest, WorkerResult  # noqa: E402
from aido.agents.claude import ClaudeCodeWorker  # noqa: E402
from aido.agents.codex import CodexReviewer  # noqa: E402
from aido.engine.factory import self_test_bin  # noqa: E402
from aido.engine.report import write_report  # noqa: E402
from aido.engine.scheduler import AgentSet, Orchestrator  # noqa: E402
from aido.engine.service import SchedulerService  # noqa: E402
from aido.engine.testrun import SubprocessTestRunner  # noqa: E402
from aido.git.repo import GitRepo  # noqa: E402
from aido.models import ProjectSettings, TaskStatus  # noqa: E402
from aido.sandbox.provider import SandboxProvider  # noqa: E402
from aido.storage import ProjectStore, initialize_database  # noqa: E402
from aido.storage.engine import EngineStore  # noqa: E402

SEEDED_MODE = '''

def mode(values):
    """Most common value of a non-empty list."""
    if not values:
        raise ValueError("mode() of empty list")
    counts = {}
    for value in values:
        counts[value] = counts.get(value, 0) + 1
    best = values[0]
    for value in values:
        if counts[value] > counts[best]:
            best = value
    return best
'''

SEEDED_TEST = """

class ModeTests(unittest.TestCase):
    def test_mode_simple(self):
        from statskit.core import mode

        self.assertEqual(mode([1, 2, 2, 3]), 2)

    def test_mode_empty(self):
        from statskit.core import mode

        with self.assertRaises(ValueError):
            mode([])
"""

TASKS = [
    {
        "title": "Mode",
        "description": (
            "Add `mode(values)` to `statskit/core.py`: the most common value of a non-empty "
            "list. If several values are equally common, return the smallest of them. An empty "
            "list raises ValueError. Add unittest tests in `tests/test_core.py`."
        ),
        "acceptance": (
            "mode([1, 2, 2, 3]) == 2; mode([3, 1, 3, 1]) == 1 (tie -> smallest); "
            "mode([5, 4]) == 4; mode([]) raises ValueError; ties are covered by tests; "
            "`python -m unittest discover -v` passes."
        ),
        "priority": 1,
    },
    {
        "title": "Summary with mode",
        "description": (
            "Add `summary(values)` to `statskit/core.py` returning a dict with `count`, `min`, "
            "`max`, `mean` and `mode` (using the existing helpers) for a non-empty list; an "
            "empty list raises ValueError. Add unittest tests."
        ),
        "acceptance": (
            "summary([3, 1, 3, 1]) == {'count': 4, 'min': 1, 'max': 3, 'mean': 2.0, 'mode': 1}; "
            "empty list raises ValueError; all tests pass."
        ),
        "priority": 2,
        "depends_on": ["T1"],
    },
]


class SeededFirstAttemptWorker:
    """Attempt 1 of T1 is a scripted defective patch; every other call is real Claude Code."""

    harness = "claude-code"
    live_messages = True

    def __init__(self) -> None:
        self.real = ClaudeCodeWorker()

    def implement(self, request: WorkerRequest) -> WorkerResult:
        if request.task_key == "T1" and request.attempt == 1:
            core = request.worktree / "statskit" / "core.py"
            core.write_text(core.read_text(encoding="utf-8") + SEEDED_MODE, encoding="utf-8")
            tests = request.worktree / "tests" / "test_core.py"
            text = tests.read_text(encoding="utf-8")
            marker = '\n\nif __name__ == "__main__":'
            tests.write_text(text.replace(marker, SEEDED_TEST + marker), encoding="utf-8")
            return WorkerResult(
                summary="seeded-defect: scripted first attempt (ties not resolved to smallest)",
                observed_model="seeded-defect (no model call)",
            )
        return self.real.implement(request)


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__)
        return 2
    work = Path(sys.argv[1]).resolve()
    work.mkdir(parents=True, exist_ok=True)
    if any(work.iterdir()):
        print(f"refusing to use non-empty directory {work}")
        return 1
    repo = work / "repo"
    subprocess.run(  # noqa: S603 - fixed arguments
        [sys.executable, str(ROOT / "scripts" / "create_demo_repo.py"), str(repo)], check=True
    )
    data = work / "aido-home"
    os.environ["AIDO_HOME"] = str(data)
    database = initialize_database(data)
    project = ProjectStore(database).add("statskit-correction-demo", repo)
    store = EngineStore(database)
    store.update_settings(
        project.id,
        ProjectSettings(
            agent_mode="real",
            test_command_id="python-unittest",
            isolation="sandbox",
            worker_model="sonnet",
            worker_effort="medium",
            reviewer_model="gpt-6.1-sol",
            reviewer_effort="high",
        ),
        1,
    )
    for task in TASKS:
        store.create_task(project.id, **task)  # type: ignore[arg-type]
    reviewer = CodexReviewer()
    agents = AgentSet(worker=SeededFirstAttemptWorker(), reviewer=reviewer)  # type: ignore[arg-type]
    orchestrator = Orchestrator(
        store=store,
        data_dir=data,
        test_commands={"python-unittest": ("python", "-m", "unittest", "discover", "-v")},
        agents=lambda _settings: agents,
        test_runner=SubprocessTestRunner(),
        git=lambda path: GitRepo(path, hooks_dir=data / "git-hooks-disabled"),
        allow_real_agent_calls=True,
        login_check=lambda a, cwd: (a.worker.real.check_login(cwd), reviewer.check_login(cwd)),  # type: ignore[attr-defined]
        sandbox=SandboxProvider(store, data / "sandbox-probe"),
        self_test_bin=self_test_bin(),
    )
    main_before = GitRepo(repo, hooks_dir=data / "h").rev_parse("main")
    run = orchestrator.start_run(project.id)
    print(f"run {run.id} started; following events:")
    service = SchedulerService(orchestrator)
    seen = 0
    while True:
        progressed = service.run_until_idle(max_ticks=1)
        for event in store.events(run_id=run.id, after_id=seen):
            seen = event.id
            print(f"  {event.observed_at:%H:%M:%S} {event.type}: {event.message[:240]}", flush=True)
        current = store.get_run(run.id)
        if not current.is_open or (not progressed and current.state.value != "running"):
            break
        if not progressed:
            time.sleep(5)  # technical-retry backoff in progress
    report = write_report(store, run.id, data / "reports")
    tasks = {t.key: t for t in store.list_tasks(project.id)}
    main_after = GitRepo(repo, hooks_dir=data / "h").rev_parse("main")
    print(f"report: {report}")
    print(
        f"run state: {store.get_run(run.id).state}, T1 corrections: {tasks['T1'].correction_rounds}"
    )
    ok = (
        tasks["T1"].correction_rounds >= 1
        and all(t.status is TaskStatus.COMPLETED for t in tasks.values())
        and main_before == main_after
    )
    print("RESULT:", "PASS" if ok else "NOT DEMONSTRATED")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
