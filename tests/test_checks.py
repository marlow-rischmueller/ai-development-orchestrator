"""Independent verification: mandatory extra checks and checks requested by the reviewer."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from aido.agents.base import ReviewRequest
from aido.agents.codex import parse_review_output
from aido.agents.process import ProcessResult
from aido.agents.prompts import REVIEW_SCHEMA, review_prompt
from aido.engine.gate import evaluate_gate
from aido.engine.scheduler import RunStartError
from aido.engine.testrun import summarize_output
from aido.models import TaskStatus, TestRecord, Verdict

from engine_helpers import TEST_COMMANDS, FakeTestRunner, ScriptedReviewer, make_env

COMMANDS = {
    **TEST_COMMANDS,
    "lint": ("python", "-m", "ruff", "check", "."),
    "slow-tests": ("python", "-m", "pytest", "-q", "-m", "slow"),
}


def env_with(tmp_path: Path, *, fail: str = "", reviewer=None, **settings):  # noqa: ANN001, ANN201
    tests = FakeTestRunner(fail_for=lambda cwd: bool(fail) and fail in cwd.name)
    env = make_env(tmp_path, tests=tests, reviewer=reviewer, **settings)
    env.orchestrator.test_commands = COMMANDS
    env.store.create_task(env.project_id, title="A", description="a", acceptance="-")
    return env


def origins(env) -> list[tuple[str, str, str]]:  # noqa: ANN001
    return [
        (t.command_id, t.origin, t.status)
        for t in env.store.test_executions(task_id=env.task("T1").id)
    ]


def test_mandatory_extra_check_runs_on_every_commit_and_is_recorded(tmp_path: Path) -> None:
    env = env_with(tmp_path, extra_check_ids=["lint"])
    env.orchestrator.start_run(env.project_id)
    env.run_all()
    assert env.task("T1").status is TaskStatus.COMPLETED
    assert origins(env) == [("python-unittest", "tests", "passed"), ("lint", "check", "passed")]


def test_all_failures_go_into_one_consolidated_correction(tmp_path: Path) -> None:
    # Fails on attempt 1 only: both the tests and the lint check of attempt 1 fail.
    env = env_with(tmp_path, fail="test-a1", extra_check_ids=["lint"])
    env.orchestrator.start_run(env.project_id)
    env.run_all()
    task = env.task("T1")
    assert task.status is TaskStatus.COMPLETED
    assert task.correction_rounds == 1
    changes = [e for e in env.store.events(task_id=task.id) if e.type == "changes_requested"]
    assert len(changes) == 1
    titles = [f["title"] for f in changes[0].payload["findings"]]
    assert any("python-unittest" in t for t in titles) and any("'lint'" in t for t in titles)
    # The correction prompt got both findings at once.
    correction = env.worker.requests[1]
    assert len(correction.feedback) == 2


def test_reviewer_requested_check_runs_without_another_model_call(tmp_path: Path) -> None:
    reviewer = ScriptedReviewer()
    reviewer.requested_checks = ("slow-tests",)
    env = env_with(tmp_path, reviewer=reviewer, review_check_ids=["slow-tests"])
    env.orchestrator.start_run(env.project_id)
    env.run_all()
    assert env.task("T1").status is TaskStatus.COMPLETED
    assert len(reviewer.requests) == 1
    assert ("slow-tests", "review", "passed") in origins(env)
    assert reviewer.requests[0].available_checks == (("slow-tests", "python -m pytest -q -m slow"),)
    types = [e.type for e in env.store.events(task_id=env.task("T1").id)]
    assert "review_check_passed" in types


def test_failing_requested_check_turns_the_approval_into_a_correction(tmp_path: Path) -> None:
    reviewer = ScriptedReviewer()
    reviewer.requested_checks = ("slow-tests",)
    env = env_with(
        tmp_path, fail="a1-review-slow-tests", reviewer=reviewer, review_check_ids=["slow-tests"]
    )
    env.orchestrator.start_run(env.project_id)
    env.run_all()
    task = env.task("T1")
    assert task.status is TaskStatus.COMPLETED and task.correction_rounds == 1
    change = next(e for e in env.store.events(task_id=task.id) if e.type == "changes_requested")
    assert change.payload["source"] == "review-checks"
    # Attempt 2 was reviewed again (new commit, old approval does not count) and its check passed.
    assert len(reviewer.requests) == 2
    review_runs = [o for o in origins(env) if o[1] == "review"]
    assert [s for _, _, s in review_runs] == ["failed", "passed"]


def test_unknown_requested_check_is_ignored_and_reported(tmp_path: Path) -> None:
    reviewer = ScriptedReviewer()
    reviewer.requested_checks = ("rm-rf", "slow-tests")
    env = env_with(tmp_path, reviewer=reviewer, review_check_ids=["slow-tests"])
    env.orchestrator.start_run(env.project_id)
    env.run_all()
    assert env.task("T1").status is TaskStatus.COMPLETED
    assert [o[0] for o in origins(env) if o[1] == "review"] == ["slow-tests"]
    ignored = [
        e for e in env.store.events(task_id=env.task("T1").id) if e.type == "review_checks_ignored"
    ]
    assert ignored and ignored[0].payload["ignored"] == ["rm-rf"]


def test_requested_checks_are_ignored_when_none_are_allowed(tmp_path: Path) -> None:
    reviewer = ScriptedReviewer()
    reviewer.requested_checks = ("lint",)
    env = env_with(tmp_path, reviewer=reviewer)  # review_check_ids empty
    env.orchestrator.start_run(env.project_id)
    env.run_all()
    assert env.task("T1").status is TaskStatus.COMPLETED
    assert [o for o in origins(env) if o[1] == "review"] == []


def test_run_refuses_checks_that_are_not_in_the_allowlist(tmp_path: Path) -> None:
    env = env_with(tmp_path, extra_check_ids=["typecheck"])
    with pytest.raises(RunStartError, match="typecheck"):
        env.orchestrator.start_run(env.project_id)


def record(command_id: str, status: str = "passed", sha: str = "h") -> TestRecord:
    from datetime import UTC, datetime

    now = datetime.now(UTC)
    return TestRecord("i", "t", "r", sha, command_id, [], status, 0, None, now, now)


def test_gate_requires_every_check_on_exactly_this_commit() -> None:
    common = {
        "sha": "h",
        "branch_tip": "h",
        "test_command_id": "python-unittest",
        "reviews": [],
        "required_roles": (),
        "agent_mode": "mock",
        "settings_version": 1,
    }
    ok = evaluate_gate(tests=[record("python-unittest")], required_checks=[], **common)
    assert ok.outcome == "approved"
    missing = evaluate_gate(tests=[record("python-unittest")], required_checks=["lint"], **common)
    assert missing.outcome == "blocked" and "lint" in missing.reasons[0]
    stale = evaluate_gate(
        tests=[record("python-unittest"), record("lint", sha="old")],
        required_checks=["lint"],
        **common,
    )
    assert stale.outcome == "blocked"
    failed = evaluate_gate(
        tests=[record("python-unittest"), record("lint", "failed")],
        required_checks=["lint"],
        **common,
    )
    assert failed.outcome == "blocked" and "failed" in failed.reasons[0]


# --- prompt, schema, parsing ---------------------------------------------------------------


def request(tmp_path: Path, checks: tuple[tuple[str, str], ...] = ()) -> ReviewRequest:
    return ReviewRequest(
        task_key="T1",
        title="A",
        description="a",
        acceptance="-",
        checkout=tmp_path,
        base_sha="b",
        sha="h",
        diff="",
        diff_truncated=False,
        attempt=1,
        test_summary="- python-unittest: passed (exit code 0) - 3 passed",
        available_checks=checks,
    )


def test_prompt_lists_only_the_allowed_checks(tmp_path: Path) -> None:
    text = review_prompt(request(tmp_path, (("slow-tests", "python -m pytest -m slow"),)))
    assert "`slow-tests`: python -m pytest -m slow" in text
    assert "always an empty list" in review_prompt(request(tmp_path))
    assert "requested_checks" in REVIEW_SCHEMA["required"]


def test_codex_answer_with_requested_checks_is_parsed() -> None:
    answer = {
        "verdict": "approved",
        "summary": "ok",
        "findings": [],
        "requested_checks": ["slow-tests", "slow-tests", 3, ""],
    }
    result = parse_review_output(ProcessResult(0, "", "", False, False, 1.0), json.dumps(answer))
    assert result.verdict is Verdict.APPROVED
    assert result.requested_checks == ("slow-tests",)


# --- output summary ------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (
            "FAILED tests/test_a.py::test_x - assert 1\n== 1 failed, 3 passed in 0.51s ==",
            "1 failed, 3 passed; failing: tests/test_a.py::test_x",
        ),
        ("....\n4 passed in 0.20s", "4 passed"),
        (
            "FAIL: test_ok (test_demo.T.test_ok)\nRan 4 tests in 0.001s\n\nFAILED (failures=1)",
            "4 tests, FAILED (failures=1); failing: test_demo.T.test_ok",
        ),
        ("Ran 2 tests in 0.1s\n\nOK", "2 tests, OK"),
        ("Tests:       1 failed, 2 passed, 3 total", "1 failed, 2 passed, 3 total"),
        ("something else", ""),
    ],
)
def test_summary_of_test_output(text: str, expected: str) -> None:
    assert summarize_output(text) == expected


# --- regressions from the independent review ----------------------------------------------


def test_requested_check_removed_from_config_blocks_instead_of_approving(tmp_path: Path) -> None:
    reviewer = ScriptedReviewer()
    reviewer.requested_checks = ("slow-tests",)
    env = env_with(tmp_path, reviewer=reviewer, review_check_ids=["slow-tests"])
    env.orchestrator.start_run(env.project_id)
    # The user removes the command from config.yaml while the run is going on.
    env.orchestrator.test_commands = dict(TEST_COMMANDS)
    env.run_all()
    task = env.task("T1")
    assert task.status is TaskStatus.BLOCKED
    assert "no longer in the allowlist" in (task.status_reason or "")


def test_failed_check_survives_an_interruption_before_the_correction(tmp_path: Path) -> None:
    reviewer = ScriptedReviewer()
    reviewer.requested_checks = ("slow-tests",)
    env = env_with(
        tmp_path, fail="a1-review-slow-tests", reviewer=reviewer, review_check_ids=["slow-tests"]
    )
    original = env.orchestrator._request_changes  # noqa: SLF001
    calls = {"n": 0}

    def crash_once(*args, **kwargs):  # noqa: ANN002, ANN003, ANN202
        if kwargs.get("source") == "review-checks" and calls["n"] == 0:
            calls["n"] += 1
            raise RuntimeError("simulated crash after the failed check was recorded")
        return original(*args, **kwargs)

    env.orchestrator._request_changes = crash_once  # type: ignore[method-assign]  # noqa: SLF001
    env.orchestrator.start_run(env.project_id)
    env.run_all()  # stops at the simulated crash
    assert env.task("T1").status is TaskStatus.REVIEWING
    env.run_all()  # the restarted scheduler continues from the stored state
    task = env.task("T1")
    assert calls["n"] == 1
    assert task.status is TaskStatus.COMPLETED and task.correction_rounds == 1
    assert len(reviewer.requests) == 2  # no repeated review of the failed commit


def test_sandboxed_runner_survives_a_project_file_named_like_its_temp_dir(tmp_path: Path) -> None:
    import threading

    from aido.engine.testrun import SandboxedTestRunner

    class Wrap:
        def wrap(self, argv, spec):  # noqa: ANN001, ANN201
            return [sys.executable, "-c", "import os; print(os.environ['TMP'])"]

    (tmp_path / ".aido-tmp").write_text("a project file", encoding="utf-8")
    outcome = SandboxedTestRunner(Wrap()).run(  # type: ignore[arg-type]
        ["x"], cwd=tmp_path, timeout=30, log_path=None, cancel=threading.Event()
    )
    assert outcome.status == "passed" and ".aido-tmp-" in outcome.output_tail
    assert (tmp_path / ".aido-tmp").read_text(encoding="utf-8") == "a project file"
