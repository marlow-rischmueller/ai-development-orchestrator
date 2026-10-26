"""Task quality hints (no model call), the start gate in real mode and efficiency figures."""

from __future__ import annotations

from pathlib import Path

import pytest

from aido.engine import backlog
from aido.engine.metrics import efficiency, efficiency_lines
from aido.engine.quality import check_task, near_duplicates, similarity
from aido.engine.scheduler import QualityStop

from engine_helpers import make_env

GOOD = '- `GET /health` liefert 200 und {"status": "ok"}\n- Test test_health.py prüft das'


def codes(issues) -> set[str]:  # noqa: ANN001
    return {i.code for i in issues}


def test_a_small_well_specified_task_has_no_hints() -> None:
    assert check_task("Health-Endpunkt", "Ein Endpunkt für Monitoring.", GOOD) == []


def test_too_large_vague_short_and_missing_criteria_are_explained() -> None:
    many = "\n".join(f"- Kriterium {i}" for i in range(12))
    large = check_task("Alles", "x" * 5000, many)
    assert "too_large" in codes(large)
    assert next(i for i in large if i.code == "too_large").level == "stop"  # two reasons
    assert "too_large" in codes(check_task("Teil", "Kurz und klar beschrieben.", GOOD, size="L"))
    vague = check_task("Export", "CSV-Export der Liste ergänzen.", "funktioniert gut und schnell")
    assert codes(vague) == {"untestable"}
    missing = check_task("Export", "CSV-Export der Liste ergänzen bitte.", "")
    assert "no_acceptance" in codes(missing)
    assert next(i for i in missing if i.code == "no_acceptance").level == "stop"
    assert "too_short" in codes(check_task("Fix", "", "- ok"))


def test_near_duplicates_but_not_identical_titles() -> None:
    assert similarity("CSV Export der Kundenliste", "Export der Kundenliste als CSV") >= 0.75
    found = near_duplicates(
        [("1", "CSV Export der Kundenliste"), ("2", "Login per Passkey")],
        [("T7", "Export der Kundenliste als CSV")],
    )
    assert found == {"1": ["T7"]}


def test_import_preview_shows_quality_hints_per_task(tmp_path: Path) -> None:
    env = make_env(tmp_path)
    text = (
        "## T1: CSV Export\n\nBeschreibung: Export der Liste.\n\n"
        "Akzeptanzkriterien:\n- funktioniert gut\n"
    )
    items, issues = backlog.parse_markdown(text)
    result = backlog.preview(items, issues, env.store.list_tasks(env.project_id))
    assert result["can_import"]  # hints never block an import
    assert [q["code"] for q in result["tasks"][0]["quality"]] == ["untestable"]
    assert any("vage" in i["message"].lower() for i in result["issues"])


def test_plan_size_and_files_reach_the_checks() -> None:
    plan = {
        "tasks": [
            {
                "ref": "P1",
                "title": "Großer Umbau",
                "description": "Alles neu.",
                "acceptance": GOOD,
                "priority": 10,
                "depends_on": [],
                "relevant_files": [f"src/m{i}.py" for i in range(15)],
                "size": "L",
            }
        ]
    }
    items, issues = backlog.items_from_plan(plan)
    result = backlog.preview(items, issues, [])
    quality = result["tasks"][0]["quality"]
    assert quality[0]["code"] == "too_large" and quality[0]["level"] == "stop"


def test_real_runs_stop_once_for_unspecified_tasks(tmp_path: Path) -> None:
    env = make_env(tmp_path, allow_real=True, agent_mode="real")
    env.store.create_task(
        env.project_id, title="Irgendwas verbessern", description="", acceptance=""
    )
    with pytest.raises(QualityStop) as excinfo:
        env.orchestrator.start_run(env.project_id)
    assert excinfo.value.tasks[0]["key"] == "T1"
    run = env.orchestrator.start_run(env.project_id, accept_quality_warnings=True)
    assert run.is_open


def test_mock_runs_are_not_stopped(tmp_path: Path) -> None:
    env = make_env(tmp_path)
    env.store.create_task(env.project_id, title="X", description="", acceptance="")
    assert env.orchestrator.start_run(env.project_id).is_open


def test_efficiency_figures_from_a_run_with_one_correction(tmp_path: Path) -> None:
    env = make_env(tmp_path)
    env.store.create_task(
        env.project_id, title="A", description="[mock-review:changes=1]", acceptance="-"
    )
    env.store.create_task(env.project_id, title="B", description="b", acceptance="-")
    run = env.orchestrator.start_run(env.project_id)
    env.run_all()
    data = efficiency(env.store, [env.store.get_run(run.id)])
    assert data["completed"] == 2 and data["tasks"] == 2
    assert data["completion_rate"] == 1.0 and data["first_pass_rate"] == 0.5
    assert data["correction_rounds"] == 1 and data["repeated_reviews"] == 0
    assert data["calls_by_role"] == {"worker": 3, "reviewer": 3}
    assert data["tokens_per_completed_task"] is None  # mock: nothing reported, nothing invented
    text = "\n".join(efficiency_lines(data))
    assert "50 %" in text and "nicht gemeldet" in text


def test_no_finished_task_means_no_rate(tmp_path: Path) -> None:
    env = make_env(tmp_path)
    assert efficiency(env.store, [])["runs"] == 0
    assert "noch keine Aussage" in efficiency_lines({"tasks": 0})[0]


# --- regressions from the independent review ----------------------------------------------


def test_token_totals_follow_each_cli_and_ignore_reports_without_tokens() -> None:
    from aido.agents.transcript import token_totals

    codex = {
        "input_tokens": 100,
        "cached_input_tokens": 80,
        "output_tokens": 10,
        "source": "codex-cli",
    }
    assert token_totals(codex) == {"input": 100, "cached": 80, "output": 10}
    claude = {
        "input_tokens": 20,
        "cached_input_tokens": 80,
        "cache_write_tokens": 5,
        "output_tokens": 10,
        "source": "claude-code",
    }
    assert token_totals(claude) == {"input": 105, "cached": 80, "output": 10}
    assert token_totals({"turns": 3, "source": "claude-code"}) is None
    assert token_totals(None) is None


def test_vague_criteria_in_numbered_lists_are_found() -> None:
    issues = check_task("Liste", "Eine Liste anzeigen.", "1. works well\n2. fast and user friendly")
    assert "untestable" in codes(issues)


def test_identical_board_tasks_are_reported_before_a_run(tmp_path: Path) -> None:
    env = make_env(tmp_path)
    for _ in range(2):
        env.store.create_task(
            env.project_id, title="CSV Export", description="x" * 50, acceptance=GOOD
        )
    report = env.orchestrator.quality_report(env.project_id)
    assert {t["key"] for t in report} == {"T1", "T2"}
    assert all(i["code"] == "near_duplicate" for t in report for i in t["issues"])


def test_planner_size_survives_the_import_and_stops_the_run(tmp_path: Path) -> None:
    env = make_env(tmp_path, allow_real=True, agent_mode="real")
    plan = {
        "tasks": [
            {
                "ref": "P1",
                "title": "Großer Umbau",
                "description": "Viel.",
                "acceptance": GOOD,
                "priority": 10,
                "depends_on": [],
                "size": "L",
                "relevant_files": [f"src/m{i}.py" for i in range(15)],
            }
        ]
    }
    items, issues = backlog.items_from_plan(plan)
    result = backlog.preview(items, issues, [])
    env.store.create_tasks_bulk(env.project_id, backlog.bulk_items(result))
    with pytest.raises(QualityStop):
        env.orchestrator.start_run(env.project_id)


def test_history_of_a_run_does_not_change_when_tasks_are_requeued(tmp_path: Path) -> None:
    from aido.agents.base import AgentError
    from aido.models import ErrorCategory, TaskStatus

    from engine_helpers import ScriptedWorker

    worker = ScriptedWorker([AgentError(ErrorCategory.NETWORK_ERROR, "ECONNRESET")])
    env = make_env(tmp_path, worker=worker, max_correction_rounds=0)
    env.store.create_task(env.project_id, title="A", description="a", acceptance="-")
    env.store.create_task(
        env.project_id, title="B", description="[mock-review:changes=1]", acceptance="-"
    )
    run = env.orchestrator.start_run(env.project_id)
    for _ in range(5):
        env.run_all()
        env.clock.advance(minutes=20)
    run = env.store.get_run(run.id)
    before = efficiency(env.store, [run])
    assert before["technical_retries"] >= 1  # counted from events, kept after recovery
    assert before["blocked"] == 1 and before["blocked_reasons"][0]["key"] == "T2"
    assert env.task("T2").status is TaskStatus.BLOCKED
    env.store.requeue_task(env.task("T2").id)
    after = efficiency(env.store, [run])
    assert after["blocked"] == 1 and after["technical_retries"] == before["technical_retries"]


def test_model_capacity_errors_are_technical_not_limits() -> None:
    # Seen live from Codex during this phase; retried with backoff, never a model switch.
    from aido.agents.limits import classify_failure
    from aido.models import ErrorCategory

    text = "ERROR: Selected model is at capacity. Please try a different model."
    assert classify_failure(text) is ErrorCategory.NETWORK_ERROR
