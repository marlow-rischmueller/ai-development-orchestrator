"""Precautionary pause at a usage threshold and automatic continuation after the reset."""

from __future__ import annotations

import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from aido.agents.codex_quota import CodexQuotaReader, normalize
from aido.engine.planning import PlanningService
from aido.engine.quota import RESUME_MARGIN, precaution, reliable_windows
from aido.models import RunState, TaskStatus

from engine_helpers import make_env

NOW = datetime(2026, 10, 25, 20, 0, tzinfo=UTC)


def snapshot(five: float | None, week: float | None, *, five_in: float = 2, week_in: float = 72):
    def window(value: float | None, hours: float) -> dict[str, Any]:
        return {
            "utilization": value,
            "status": "allowed",
            "resets_at": (NOW + timedelta(hours=hours)).isoformat(),
        }

    return {
        "status": "allowed",
        "windows": {"five_hour": window(five, five_in), "seven_day": window(week, week_in)},
    }


# --- the rule -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("five", "week", "expected"),
    [
        (0.89, 0.2, None),
        (0.90, 0.2, "five_hour"),
        (0.95, 0.2, "five_hour"),
        (0.2, 0.93, "seven_day"),
    ],
)
def test_threshold_89_90_95_and_weekly(five: float, week: float, expected: str | None) -> None:
    pause = precaution("claude-code", snapshot(five, week), 90, NOW)
    assert (pause.window if pause else None) == expected


def test_both_windows_over_waits_for_the_later_reset() -> None:
    pause = precaution("codex-cli", snapshot(0.97, 0.91), 90, NOW)
    assert pause is not None and pause.window == "seven_day"
    assert pause.resume_at == NOW + timedelta(hours=72) + RESUME_MARGIN


def test_unknown_utilization_or_reset_never_pauses() -> None:
    assert precaution("codex-cli", None, 90, NOW) is None
    assert precaution("codex-cli", snapshot(None, None), 90, NOW) is None
    no_reset = {"windows": {"five_hour": {"utilization": 0.99, "resets_at": None}}}
    assert precaution("claude-code", no_reset, 90, NOW) is None


def test_a_window_whose_reset_has_passed_counts_as_reset() -> None:
    stale = snapshot(0.99, 0.2, five_in=-0.1)
    assert [w.name for w in reliable_windows(stale, NOW)] == ["seven_day"]
    assert precaution("claude-code", stale, 90, NOW) is None


def test_threshold_100_pauses_only_at_the_real_limit() -> None:
    assert precaution("claude-code", snapshot(0.99, 0.2), 100, NOW) is None
    assert precaution("claude-code", snapshot(1.0, 0.2), 100, NOW) is not None


# --- Codex app-server --------------------------------------------------------------------------

APP_SERVER_RESULT = {
    "ordinaryUsageAllowed": True,
    "rateLimits": {
        "limitId": "codex",
        "primary": {"usedPercent": 91, "windowDurationMins": 300, "resetsAt": 1792992846},
        "secondary": {"usedPercent": 14, "windowDurationMins": 10080, "resetsAt": 1793531434},
        "credits": {"hasCredits": False, "unlimited": False, "balance": "0"},
        "planType": "plus",
        "rateLimitReachedType": None,
    },
    "rateLimitResetCredits": {"availableCount": 2, "credits": [{"id": "secret-ish"}]},
    "accountId": "235be0ff-0000-0000-0000-000000000000",
}


def test_normalize_keeps_only_window_numbers() -> None:
    data = normalize(APP_SERVER_RESULT)
    assert data is not None
    assert data["windows"]["five_hour"]["utilization"] == pytest.approx(0.91)
    assert data["windows"]["seven_day"]["utilization"] == pytest.approx(0.14)
    assert data["windows"]["five_hour"]["resets_at"].startswith("2026-")
    assert data["plan"] == "plus" and data["status"] == "allowed"
    text = repr(data)
    assert "235be0ff" not in text and "secret-ish" not in text and "credits" not in text


def test_normalize_marks_a_reached_limit() -> None:
    blocked = {**APP_SERVER_RESULT, "ordinaryUsageAllowed": False}
    assert normalize(blocked)["status"] == "rejected"  # type: ignore[index]
    assert normalize({"rateLimits": None}) is None


FAKE_SERVER = r"""
import json, sys
mode = sys.argv[1]
for line in sys.stdin:
    msg = json.loads(line)
    if msg.get("id") == 1:
        print(json.dumps({"id": 1, "result": {}}), flush=True)
    if msg.get("method") == "account/rateLimits/read":
        if mode == "silent":
            continue
        if mode == "error":
            print(json.dumps({"id": 2, "error": {"message": "not logged in"}}), flush=True)
        else:
            print(json.dumps({"method": "account/updated"}), flush=True)
            print(json.dumps({"id": 2, "result": RESULT}), flush=True)
"""


def fake_reader(tmp_path: Path, mode: str, **kwargs: Any) -> CodexQuotaReader:
    import json

    script = tmp_path / f"fake_app_server_{mode}.py"
    script.write_text(
        FAKE_SERVER.replace(
            "RESULT",
            json.dumps(APP_SERVER_RESULT)
            .replace("null", "None")
            .replace("true", "True")
            .replace("false", "False"),
        ),
        encoding="utf-8",
    )
    # The reader appends "app-server"; the fake takes it as its first argument.
    return CodexQuotaReader(command=lambda: [sys.executable, str(script), mode], **kwargs)


def test_reader_talks_json_rpc_and_caches(tmp_path: Path) -> None:
    calls = []
    reader = fake_reader(tmp_path, "ok")
    original = reader._query  # noqa: SLF001

    def counting() -> Any:
        calls.append(1)
        return original()

    reader._query = counting  # type: ignore[method-assign]  # noqa: SLF001
    first = reader.read()
    assert first is not None and first["windows"]["five_hour"]["utilization"] == pytest.approx(0.91)
    assert reader.read() is first and len(calls) == 1  # cached
    assert reader.read(fresh=True) is not first and len(calls) == 2


def test_reader_failures_mean_not_available(tmp_path: Path) -> None:
    error = fake_reader(tmp_path, "error")
    assert error.read() is None and "not logged in" in (error.last_error or "")
    silent = fake_reader(tmp_path, "silent", timeout=1.5)
    assert silent.read() is None and "in time" in (silent.last_error or "")
    missing = CodexQuotaReader(command=lambda: [str(tmp_path / "missing.exe")])
    assert missing.read() is None and missing.last_error


# --- scheduler ---------------------------------------------------------------------------------


class StubReader:
    def __init__(self, data: dict[str, Any] | None) -> None:
        self.data = data
        self.reads = 0

    def read(self, *, fresh: bool = False) -> dict[str, Any] | None:
        self.reads += 1
        return self.data


def claude_snapshot(env: Any, five: float, hours: float = 2) -> datetime:
    reset = env.clock.now + timedelta(hours=hours)
    env.store.add_quota_snapshot(
        "claude-code",
        {"windows": {"five_hour": {"utilization": five, "resets_at": reset.isoformat()}}},
    )
    return reset


def test_claude_at_92_percent_pauses_before_the_worker_and_resumes_after_reset(
    tmp_path: Path,
) -> None:
    env = make_env(tmp_path)
    reset = claude_snapshot(env, 0.92)
    env.store.create_task(env.project_id, title="A", description="a", acceptance="-")
    run = env.orchestrator.start_run(env.project_id)
    env.run_all()
    current = env.store.get_run(run.id)
    assert current.state is RunState.WAITING_LIMIT
    assert current.resume_at == reset + RESUME_MARGIN
    assert env.worker.requests == []  # no agent call was started
    assert "usage precaution: five_hour at 92% (threshold 90%)" in (current.state_reason or "")
    events = [e for e in env.store.events(run_id=run.id) if e.type == "waiting_limit"]
    assert len(events) == 1 and events[0].payload["precaution"] is True
    # Ticking while waiting adds nothing (no duplicate events, no calls).
    for _ in range(5):
        assert env.orchestrator.tick(run.id) is False
    assert len([e for e in env.store.events(run_id=run.id) if e.type == "waiting_limit"]) == 1
    # A restarted AIDO process (new orchestrator, same database) keeps the wait ...
    restarted = make_env.__globals__["Orchestrator"](  # same wiring as make_env
        store=env.store,
        data_dir=env.orchestrator.data_dir,
        test_commands=env.orchestrator.test_commands,
        agents=env.orchestrator._agents,  # noqa: SLF001
        test_runner=env.tests,
        git=env.orchestrator._git,  # noqa: SLF001
        allow_real_agent_calls=False,
        clock=env.clock,
    )
    assert restarted.tick(run.id) is False
    # ... and continues after the reset without user action.
    env.clock.now = reset + RESUME_MARGIN + timedelta(seconds=1)
    env.orchestrator = restarted
    env.run_all()
    assert env.task("T1").status is TaskStatus.COMPLETED
    assert len(env.worker.requests) == 1


def test_claude_at_89_percent_runs_normally(tmp_path: Path) -> None:
    env = make_env(tmp_path)
    claude_snapshot(env, 0.89)
    env.store.create_task(env.project_id, title="A", description="a", acceptance="-")
    env.orchestrator.start_run(env.project_id)
    env.run_all()
    assert env.task("T1").status is TaskStatus.COMPLETED


def test_threshold_is_configurable_per_provider(tmp_path: Path) -> None:
    env = make_env(tmp_path, claude_pause_percent=95)
    claude_snapshot(env, 0.92)
    env.store.create_task(env.project_id, title="A", description="a", acceptance="-")
    env.orchestrator.start_run(env.project_id)
    env.run_all()
    assert env.task("T1").status is TaskStatus.COMPLETED


def test_codex_reviewer_pause_keeps_the_worker_result_and_does_not_repeat_it(
    tmp_path: Path,
) -> None:
    env = make_env(tmp_path, allow_real=True, agent_mode="real", reviewer_harness="codex-cli")
    env.reviewer.harness = "codex-cli"  # type: ignore[misc]
    env.worker.harness = "claude-code"  # type: ignore[misc]
    week = normalize(APP_SERVER_RESULT) or {}
    reset = NOW + timedelta(days=2)
    week["windows"]["seven_day"] = {"utilization": 0.95, "resets_at": reset.isoformat()}
    week["windows"]["five_hour"]["resets_at"] = (NOW + timedelta(hours=1)).isoformat()
    week["windows"]["five_hour"]["utilization"] = 0.1
    reader = StubReader(week)
    env.orchestrator.quota_reader = reader
    env.store.create_task(env.project_id, title="A", description="a", acceptance="-")
    run = env.orchestrator.start_run(env.project_id)
    env.run_all()
    current = env.store.get_run(run.id)
    assert current.state is RunState.WAITING_LIMIT
    assert env.task("T1").status is TaskStatus.REVIEWING
    assert len(env.worker.requests) == 1 and env.reviewer.requests == []
    assert current.resume_at == reset + RESUME_MARGIN
    event = next(e for e in env.store.events(run_id=run.id) if e.type == "waiting_limit")
    assert event.payload["harness"] == "codex-cli" and event.payload["window"] == "seven_day"
    # After the reset Codex reports a fresh window; the review runs, the worker does not again.
    env.clock.now = reset + RESUME_MARGIN
    reader.data = {
        "windows": {
            "seven_day": {
                "utilization": 0.01,
                "resets_at": (reset + timedelta(days=7)).isoformat(),
            }
        }
    }
    env.run_all()
    assert env.task("T1").status is TaskStatus.COMPLETED
    assert len(env.worker.requests) == 1 and len(env.reviewer.requests) == 1
    assert reader.reads >= 2


def test_codex_without_numbers_does_not_pause(tmp_path: Path) -> None:
    env = make_env(tmp_path, allow_real=True, agent_mode="real", reviewer_harness="codex-cli")
    env.reviewer.harness = "codex-cli"  # type: ignore[misc]
    env.worker.harness = "claude-code"  # type: ignore[misc]
    env.orchestrator.quota_reader = StubReader(None)
    env.store.create_task(env.project_id, title="A", description="a", acceptance="-")
    env.orchestrator.start_run(env.project_id)
    env.run_all()
    assert env.task("T1").status is TaskStatus.COMPLETED


def test_mock_mode_never_asks_codex(tmp_path: Path) -> None:
    env = make_env(tmp_path, reviewer_harness="codex-cli")
    reader = StubReader(None)
    env.orchestrator.quota_reader = reader
    env.store.create_task(env.project_id, title="A", description="a", acceptance="-")
    env.orchestrator.start_run(env.project_id)
    env.run_all()
    assert reader.reads == 0


def test_manual_stop_wins_over_the_automatic_continuation(tmp_path: Path) -> None:
    env = make_env(tmp_path)
    reset = claude_snapshot(env, 0.95)
    env.store.create_task(env.project_id, title="A", description="a", acceptance="-")
    run = env.orchestrator.start_run(env.project_id)
    env.run_all()
    env.orchestrator.control(run.id, "pause")
    env.clock.now = reset + timedelta(hours=1)
    env.run_all()
    assert env.store.get_run(run.id).state is RunState.PAUSED
    assert env.worker.requests == []


def test_manual_resume_before_reset_pauses_again_without_a_call(tmp_path: Path) -> None:
    env = make_env(tmp_path)
    claude_snapshot(env, 0.95)
    env.store.create_task(env.project_id, title="A", description="a", acceptance="-")
    run = env.orchestrator.start_run(env.project_id)
    env.run_all()
    env.orchestrator.control(run.id, "resume")
    env.run_all()
    assert env.store.get_run(run.id).state is RunState.WAITING_LIMIT
    assert env.worker.requests == []


def test_planning_request_waits_and_starts_itself_after_the_reset(tmp_path: Path) -> None:
    env = make_env(tmp_path, allow_real=True, agent_mode="real")
    reset = claude_snapshot(env, 0.93)
    planning = PlanningService(env.orchestrator)
    plan = planning.start(env.project_id, "- Baue X\n- Baue Y", wait=True)
    assert plan["status"] == "waiting_limit"
    assert plan["resume_at"] == (reset + RESUME_MARGIN).isoformat()
    assert "Vorsorgliche Pause: Claude" in plan["error"]
    assert planning.resume_due(wait=True) == 0  # too early: nothing starts
    # A restarted process (new service, recover) keeps the waiting plan ...
    planning = PlanningService(env.orchestrator)
    planning.recover()
    assert env.store.get_plan(plan["id"])["status"] == "waiting_limit"
    # ... and starts it once the window has reset.
    env.clock.now = reset + RESUME_MARGIN
    assert planning.resume_due(wait=True) == 1
    assert env.store.get_plan(plan["id"])["status"] == "ready"
    assert planning.resume_due(wait=True) == 0  # never twice


def test_planning_that_hits_a_real_limit_waits_instead_of_failing(tmp_path: Path) -> None:
    from aido.agents.base import AgentError
    from aido.models import ErrorCategory

    env = make_env(tmp_path)
    reset = env.clock.now + timedelta(hours=1)

    class LimitedPlanner:
        harness = "mock-planner"

        def plan(self, request: Any) -> Any:
            raise AgentError(ErrorCategory.RATE_LIMIT, "limit reached", reset_at=reset)

    agents = env.orchestrator._agents  # noqa: SLF001
    env.orchestrator._agents = lambda s: type(  # noqa: SLF001
        "S", (), {"worker": env.worker, "reviewer": env.reviewer, "planner": LimitedPlanner()}
    )()
    planning = PlanningService(env.orchestrator)
    plan = planning.start(env.project_id, "Baue X", wait=True)
    current = env.store.get_plan(plan["id"])
    assert current["status"] == "waiting_limit" and current["resume_at"] == reset.isoformat()
    # A second request cannot start while one waits; cancelling the waiting plan works.
    with pytest.raises(Exception, match="already"):
        planning.start(env.project_id, "Noch was")
    assert planning.cancel(plan["id"])["status"] == "cancelled"
    env.orchestrator._agents = agents  # noqa: SLF001
    env.clock.now = reset
    assert planning.resume_due(wait=True) == 0


class FreshStub(StubReader):
    def __init__(self, data: dict[str, Any] | None) -> None:
        super().__init__(data)
        self.fresh_flags: list[bool] = []

    def read(self, *, fresh: bool = False) -> dict[str, Any] | None:
        self.fresh_flags.append(fresh)
        return super().read(fresh=fresh)


def test_codex_is_read_freshly_before_every_call(tmp_path: Path) -> None:
    env = make_env(tmp_path, allow_real=True, agent_mode="real", reviewer_harness="codex-cli")
    env.reviewer.harness = "codex-cli"  # type: ignore[misc]
    env.worker.harness = "claude-code"  # type: ignore[misc]
    reader = FreshStub(None)
    env.orchestrator.quota_reader = reader
    env.store.create_task(env.project_id, title="A", description="a", acceptance="-")
    env.orchestrator.start_run(env.project_id)
    env.run_all()
    assert reader.fresh_flags and all(reader.fresh_flags)


def test_deadline_passing_during_the_wait_stops_without_a_call(tmp_path: Path) -> None:
    from aido.models import RunLimits

    env = make_env(tmp_path)
    reset = claude_snapshot(env, 0.95, hours=3)
    env.store.create_task(env.project_id, title="A", description="a", acceptance="-")
    limits = RunLimits(deadline=env.clock.now + timedelta(hours=1))
    run = env.orchestrator.start_run(env.project_id, limits)
    env.run_all()
    env.clock.now = reset + RESUME_MARGIN
    env.run_all()
    current = env.store.get_run(run.id)
    assert current.state is RunState.STOPPED and "deadline" in (current.state_reason or "")
    assert env.worker.requests == []
    assert env.task("T1").status is TaskStatus.IMPLEMENTING  # kept for a later resume


def test_closed_night_window_after_the_wait_defers_the_open_task(tmp_path: Path) -> None:
    from aido.models import RunLimits

    env = make_env(tmp_path)  # clock: 20:00 UTC = 21:00 Berlin
    reset = claude_snapshot(env, 0.95, hours=10)  # resets 06:00 UTC = 07:00 Berlin
    env.store.create_task(env.project_id, title="A", description="a", acceptance="-")
    limits = RunLimits(window_start="21:00", window_end="06:00", timezone="Europe/Berlin")
    run = env.orchestrator.start_run(env.project_id, limits)
    env.run_all()
    assert env.store.get_run(run.id).state is RunState.WAITING_LIMIT
    env.clock.now = reset + RESUME_MARGIN
    env.run_all()
    current = env.store.get_run(run.id)
    assert current.state is RunState.WAITING_WINDOW
    assert current.resume_at is not None and current.resume_at.hour == 20  # 21:00 Berlin
    assert env.worker.requests == []
    env.clock.now = current.resume_at
    env.run_all()
    assert env.task("T1").status is TaskStatus.COMPLETED


def test_cancel_during_automatic_resume_is_not_lost(tmp_path: Path) -> None:
    env = make_env(tmp_path, allow_real=True, agent_mode="real")
    reset = claude_snapshot(env, 0.93)
    planning = PlanningService(env.orchestrator)
    plan = planning.start(env.project_id, "Baue X", wait=True)
    env.clock.now = reset + RESUME_MARGIN
    original = planning._launch  # noqa: SLF001

    def cancel_first(plan_id: str, **kwargs: Any) -> Any:
        planning.cancel(plan_id)  # the user clicks "Abbrechen" right at the resume
        return original(plan_id, **kwargs)

    planning._launch = cancel_first  # type: ignore[method-assign]  # noqa: SLF001
    planning.resume_due(wait=True)
    assert env.store.get_plan(plan["id"])["status"] == "cancelled"
