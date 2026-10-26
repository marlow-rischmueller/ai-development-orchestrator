"""Provider-bound model/effort choice and learned routing rules."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pytest

from aido.agents.catalog import HarnessInfo, ModelOption
from aido.engine.learning import STATIC_OPTIONS, evaluate, wilson_lower
from aido.engine.routing import (
    AUTO,
    Decision,
    RoutingError,
    TaskProfile,
    decide,
    level_of,
    profile_task,
    tier_of,
)
from aido.engine.scheduler import RunStartError
from aido.models import CLAUDE_EFFORTS, CODEX_EFFORTS, RunState, TaskStatus

from engine_helpers import ScriptedReviewer, ScriptedWorker, make_env

STANDARD = TaskProfile("standard", "normal")


def _auto(role: str, harness: str, profile: TaskProfile = STANDARD, **kw: object) -> Decision:
    values: dict[str, object] = {
        "role": role,
        "harness": harness,
        "model_setting": AUTO,
        "effort_setting": AUTO,
        "options": STATIC_OPTIONS,
        "profile": profile,
    }
    values.update(kw)
    return decide(**values)  # type: ignore[arg-type]


def test_tiers_come_from_the_cli_description_or_the_alias() -> None:
    tiers = {o.id: tier_of(o).tier for o in STATIC_OPTIONS}
    assert tiers == {
        "haiku": 0,
        "sonnet": 1,
        "opus": 2,
        "gpt-6-luna": 0,
        "gpt-6.1-sol": 1,
        "gpt-6-astra": 2,
    }
    older = ModelOption(
        "codex-cli",
        "gpt-5.6-sol",
        "x",
        "listed",
        "s",
        CODEX_EFFORTS,
        None,
        "",
        "Older generation workhorse model.",
        6,
    )
    assert tier_of(older).tier == 1 and not tier_of(older).current


def test_profile_reads_size_criteria_files_and_risk() -> None:
    small = profile_task("Tippfehler", "Text im README korrigieren", "- Wort richtig")
    assert small.task_class == "simple/normal"
    big = profile_task(
        "Exporter",
        "Geschätzte Größe: L\nRelevante Dateien: a.py, b.py",
        "\n".join(f"- k{i}" for i in range(7)),
    )
    assert big.complexity == "complex"
    risky = profile_task("Merge-Logik", "Fast-forward des Integrationsbranch", "- push nie force")
    assert risky.risk == "sensitive"
    by_path = profile_task("x", "y", "- z", changed_paths=["src/aido/sandbox/backend.py"])
    assert by_path.risk == "sensitive"


def test_worker_levels_follow_the_task_size() -> None:
    claude = "claude-code"
    assert (_auto("worker", claude).model, _auto("worker", claude).effort) == ("sonnet", "high")
    simple = _auto("worker", claude, TaskProfile("simple", "normal"))
    assert (simple.model, simple.effort) == ("sonnet", "medium")
    complex_ = _auto("worker", claude, TaskProfile("complex", "normal"))
    assert (complex_.model, complex_.effort) == ("sonnet", "xhigh")
    hard = _auto("worker", claude, TaskProfile("complex", "sensitive"))
    assert (hard.model, hard.effort) == ("opus", "high")
    assert hard.selection == "auto" and hard.reasons


def test_reviewer_of_risky_work_never_goes_below_the_floor() -> None:
    codex = "codex-cli"
    risky = TaskProfile("simple", "sensitive")
    decision = _auto("reviewer", codex, risky, offset=-2, quota_percent=95)
    assert decision.level is not None and decision.level >= 3
    assert (decision.model, decision.effort) == ("gpt-6.1-sol", "high")
    plain = _auto("reviewer", codex, TaskProfile("simple", "normal"))
    assert (plain.model, plain.effort) == ("gpt-6.1-sol", "medium")


def test_the_provider_is_never_switched() -> None:
    only_codex = [o for o in STATIC_OPTIONS if o.harness == "codex-cli"]
    with pytest.raises(RoutingError, match="nicht automatisch gewechselt"):
        _auto("worker", "claude-code", options=only_codex)
    for role in ("worker", "reviewer", "planner"):
        for harness in ("claude-code", "codex-cli"):
            assert _auto(role, harness).harness == harness
            assert _auto(role, harness).model in {
                o.id for o in STATIC_OPTIONS if o.harness == harness
            }


def test_manual_values_have_priority_and_are_checked() -> None:
    manual = _auto("worker", "claude-code", model_setting="opus", effort_setting="max")
    assert (manual.model, manual.effort, manual.selection) == ("opus", "max", "manual")
    with pytest.raises(RoutingError, match="Anbieter bleibt Ihre Vorgabe"):
        _auto("worker", "claude-code", model_setting="gpt-6.1-sol", effort_setting="high")
    fixed_model = _auto("worker", "claude-code", model_setting="haiku")
    assert (
        fixed_model.model == "haiku" and fixed_model.effort == "xhigh"
    )  # weaker model, more effort
    fixed_effort = _auto("worker", "codex-cli", effort_setting="low")
    assert fixed_effort.effort == "low" and fixed_effort.model == "gpt-6-astra"


def test_bounds_quota_and_learned_offsets() -> None:
    capped = _auto(
        "worker", "claude-code", TaskProfile("complex", "sensitive"), max_effort="medium"
    )
    assert capped.effort in ("low", "medium")
    only_sonnet = _auto(
        "worker", "claude-code", TaskProfile("complex", "sensitive"), allowed_models=["sonnet"]
    )
    assert only_sonnet.model == "sonnet"
    saving = _auto("worker", "claude-code", quota_percent=80)
    assert (saving.model, saving.effort) == ("sonnet", "medium")
    assert any("Kontingent" in r for r in saving.reasons)
    raised = _auto("worker", "claude-code", offset=1, rule_reason="4 von 4 korrigiert")
    assert (raised.model, raised.effort) == ("sonnet", "xhigh")
    assert any("gelernte Regel" in r for r in raised.reasons)
    # Automatic choices never use the open-ended efforts.
    for offset in range(-2, 3):
        for profile in ("simple", "standard", "complex"):
            d = _auto("worker", "codex-cli", TaskProfile(profile, "sensitive"), offset=offset)
            assert d.effort not in ("max", "ultra")


def test_corrections_keep_the_model_and_raise_the_effort_in_the_last_round() -> None:
    first = _auto("worker", "claude-code")
    again = _auto("worker", "claude-code", previous=first)
    assert (again.model, again.effort) == (first.model, first.effort)
    last = _auto("worker", "claude-code", previous=first, escalate=True)
    assert last.model == first.model and last.effort == "xhigh"


def test_levels_map_combinations_onto_one_scale() -> None:
    assert level_of(1, "high") == 3
    assert level_of(2, "high") == 5
    assert level_of(0, "low") == 0
    assert level_of(None, "high") is None


def test_wilson_bound_and_rule_evaluation() -> None:
    assert wilson_lower(4, 4) == pytest.approx(0.51, abs=0.01)
    assert wilson_lower(3, 4) < 0.4 < wilson_lower(5, 6)

    def outcomes(kinds: str, level: int = 3, offset: int = 0) -> list[dict[str, object]]:
        names = {"f": "first_pass", "c": "corrected", "b": "blocked"}
        return [
            {
                "outcome": names[k],
                "level": level,
                "rule_offset": offset,
                "selection": "auto",
                "correction_rounds": 0 if k == "f" else 1,
                "model": "sonnet",
                "effort": "high",
                "tokens": 1000,
            }
            for k in kinds
        ]

    raise_ = evaluate(
        role="worker", profile=STANDARD, offset=0, outcomes=outcomes("cccc"), lowered_last=False
    )
    assert raise_ is not None and raise_.offset == 1 and "4 von 4" in raise_.reason
    assert (
        evaluate(
            role="worker", profile=STANDARD, offset=0, outcomes=outcomes("fccc"), lowered_last=False
        )
        is None
    )
    lower = evaluate(
        role="worker", profile=STANDARD, offset=0, outcomes=outcomes("ffffff"), lowered_last=False
    )
    assert lower is not None and lower.offset == -1
    risky = TaskProfile("standard", "sensitive")
    assert (
        evaluate(
            role="worker", profile=risky, offset=0, outcomes=outcomes("ffffff"), lowered_last=False
        )
        is None
    )
    # Too few samples: no conclusion from single cases.
    assert (
        evaluate(
            role="worker", profile=STANDARD, offset=0, outcomes=outcomes("ccc"), lowered_last=False
        )
        is None
    )
    back = evaluate(
        role="worker",
        profile=STANDARD,
        offset=-1,
        outcomes=outcomes("ccf", 2, -1),
        lowered_last=True,
    )
    assert back is not None and back.offset == 0 and "zurückgenommen" in back.reason


# --- engine -----------------------------------------------------------------------------


class _ClaudeWorker(ScriptedWorker):
    harness = "claude-code"  # a fake that stands for real work of the routed provider


class _CodexReviewer(ScriptedReviewer):
    harness = "codex-cli"


def _auto_env(tmp: Path, real: bool = False, **settings: object):  # noqa: ANN202 - test helper
    if real:
        settings.update(
            agent_mode="real", allow_real=True, worker=_ClaudeWorker(), reviewer=_CodexReviewer()
        )
    return make_env(
        tmp,
        worker_model="auto",
        worker_effort="auto",
        reviewer_model="auto",
        reviewer_effort="auto",
        **settings,
    )


def test_engine_records_choice_reasons_and_learns_a_stronger_level(tmp_path: Path) -> None:
    env = _auto_env(tmp_path, real=True)
    for n in range(5):
        env.store.create_task(
            env.project_id,
            title=f"Aufgabe {n}",
            description="Kleine Änderung. [mock-review:changes=1]",
            acceptance="- Ergebnis stimmt",
        )
    env.orchestrator.start_run(env.project_id)
    env.run_all()
    calls = [
        c for c in env.store.list_agent_calls() if c.role == "worker" and c.kind == "implement"
    ]
    assert len(calls) == 5
    first, last = Decision.from_json(calls[0].routing), Decision.from_json(calls[-1].routing)
    assert first is not None and last is not None
    assert first.harness == "claude-code" and first.selection == "auto" and first.reasons
    assert first.task_class == "simple/normal"
    # After 4 of 4 tasks needed a correction, the class starts one level higher.
    assert last.offset == 1 and (last.level or 0) > (first.level or 0)
    rules = env.orchestrator.routing.store.rules(status="active")
    assert len(rules) == 1 and rules[0]["delta"] == 1 and rules[0]["evidence"]["samples"] == 4
    events = [e for e in env.store.events() if e.type == "routing_rule_changed"]
    assert events
    # User correction: reset brings the offset back and restarts the evidence window.
    assert env.orchestrator.routing.reset(None, env.project_id) == 1
    active = env.orchestrator.routing.store.active_offset("worker", "claude-code", "simple/normal")
    assert active is not None and active["delta"] == 0 and active["origin"] == "user"
    summary = env.orchestrator.routing.summary()
    assert summary["stats"] and summary["stats"][0]["samples"] >= 4


def test_learning_can_be_switched_off(tmp_path: Path) -> None:
    env = _auto_env(tmp_path, real=True, routing_learning=False)
    for n in range(4):
        env.store.create_task(
            env.project_id, title=f"A{n}", description="[mock-review:changes=1]", acceptance="- a"
        )
    env.orchestrator.start_run(env.project_id)
    env.run_all()
    assert env.orchestrator.routing.store.rules() == []
    assert len(env.orchestrator.routing.store.outcomes()) == 4  # still measured


def test_task_exception_overrides_the_project_setting(tmp_path: Path) -> None:
    env = _auto_env(tmp_path)
    task = env.store.create_task(env.project_id, title="A", description="", acceptance="- a")
    env.orchestrator.routing.store.set_task_routing(
        task.id, {"worker": {"model": "opus", "effort": "low"}}
    )
    env.orchestrator.start_run(env.project_id)
    env.run_all()
    [call] = [c for c in env.store.list_agent_calls() if c.role == "worker"]
    assert (call.requested_model, call.effort) == ("opus", "low")
    assert call.routing and call.routing["selection"] == "task"


@dataclass
class _Catalog:
    infos: list[HarnessInfo]

    def harnesses(self) -> list[HarnessInfo]:
        return self.infos


def _codex_only_catalog() -> _Catalog:
    codex = HarnessInfo("codex-cli", "Codex CLI", True, efforts=CODEX_EFFORTS)
    codex.models.append(
        ModelOption("codex-cli", "gpt-6.1-sol", "s", "listed", "c", ("low", "medium", "high"))
    )
    claude = HarnessInfo("claude-code", "Claude Code", True, efforts=CLAUDE_EFFORTS)
    claude.models.append(ModelOption("claude-code", "sonnet", "s", "failed", "c", CLAUDE_EFFORTS))
    return _Catalog([claude, codex])


def test_no_usable_model_of_the_chosen_provider_stops_instead_of_switching(tmp_path: Path) -> None:
    env = _auto_env(tmp_path, agent_mode="real", allow_real=True)
    env.orchestrator.catalog = _codex_only_catalog()
    env.store.create_task(env.project_id, title="A", description="", acceptance="- a")
    with pytest.raises(RunStartError, match="nicht automatisch gewechselt"):
        env.orchestrator.start_run(env.project_id)


def test_model_disappearing_mid_run_pauses_for_the_user(tmp_path: Path) -> None:
    env = _auto_env(tmp_path, agent_mode="real", allow_real=True)
    env.store.create_task(env.project_id, title="A", description="", acceptance="- a")
    run = env.orchestrator.start_run(env.project_id)
    env.orchestrator.catalog = _codex_only_catalog()  # Claude models fail after the start
    for _ in range(10):
        env.orchestrator.tick(run.id)
    run = env.store.get_run(run.id)
    assert run.state is RunState.NEEDS_USER
    assert "nicht automatisch gewechselt" in (run.state_reason or "")
    assert env.task("T1").status is TaskStatus.IMPLEMENTING
    assert not [c for c in env.store.list_agent_calls() if c.harness == "codex-cli"]


def test_mock_runs_are_no_evidence_for_real_models(tmp_path: Path) -> None:
    env = _auto_env(tmp_path)  # mock agents
    for n in range(5):
        env.store.create_task(
            env.project_id, title=f"A{n}", description="[mock-review:changes=1]", acceptance="- a"
        )
    env.orchestrator.start_run(env.project_id)
    env.run_all()
    assert env.orchestrator.routing.store.outcomes() == []
    assert env.orchestrator.routing.store.rules() == []


def test_floor_is_kept_or_the_choice_stops() -> None:
    only_haiku = [o for o in STATIC_OPTIONS if o.id == "haiku"]
    with pytest.raises(RoutingError, match="kein ausreichend starkes Modell"):
        _auto("reviewer", "claude-code", TaskProfile("simple", "sensitive"), options=only_haiku)
    # A fixed model with automatic effort is raised to the floor where the model can.
    fixed = _auto(
        "reviewer",
        "claude-code",
        TaskProfile("simple", "sensitive"),
        model_setting="sonnet",
        max_effort="",
    )
    assert fixed.level is not None and fixed.level >= 3


def test_earlier_choices_are_reused_only_while_still_valid() -> None:
    first = _auto("reviewer", "codex-cli")
    assert _auto("reviewer", "codex-cli", previous=first).model == first.model
    # The model disappeared: chosen afresh.
    without = [o for o in STATIC_OPTIONS if o.id != first.model]
    assert _auto("reviewer", "codex-cli", options=without, previous=first).model != first.model
    # The change became risky: a previous choice below the floor is not kept.
    light = Decision("reviewer", "codex-cli", "gpt-6-luna", "medium", "auto", 1, "simple/normal")
    again = _auto("reviewer", "codex-cli", TaskProfile("simple", "sensitive"), previous=light)
    assert again.level is not None and again.level >= 3
    # The effort is no longer offered: not reused blindly.
    old = Decision("worker", "claude-code", "sonnet", "ultra", "auto", 4, "standard/normal")
    fresh = _auto("worker", "claude-code", previous=old)
    assert fresh.effort != "ultra"
    # A manual effort exception set later wins over the previous automatic effort.
    first_worker = _auto("worker", "claude-code")
    manual = _auto("worker", "claude-code", effort_setting="low", previous=first_worker)
    assert (manual.model, manual.effort) == (first_worker.model, "low")


def _o(kinds: str, offset: int, level: int) -> list[dict[str, object]]:
    names = {"f": "first_pass", "c": "corrected"}
    return [
        {
            "outcome": names[k],
            "level": level,
            "rule_offset": offset,
            "selection": "auto",
            "correction_rounds": int(k == "c"),
            "model": "sonnet",
            "effort": "high",
            "tokens": None,
        }
        for k in kinds
    ]


def test_no_pendulum_back_to_a_level_that_already_failed() -> None:
    failed_before = _o("cccc", 0, 3)
    raised = evaluate(
        role="worker", profile=STANDARD, offset=0, outcomes=failed_before, lowered_last=False
    )
    assert raised is not None and raised.offset == 1
    later = _o("ffffff", 1, 4)
    back = evaluate(
        role="worker",
        profile=STANDARD,
        offset=1,
        outcomes=later,
        lowered_last=False,
        history=failed_before + later,
    )
    assert back is None  # level 3 failed for this class; six successes on 4 do not undo that


def test_results_count_by_rule_regime_even_when_bounds_lowered_the_level() -> None:
    # Highest effort "medium": tasks planned for level 3 ran on level 2. They still count.
    capped = _o("cccc", 0, 2)
    change = evaluate(
        role="worker", profile=STANDARD, offset=0, outcomes=capped, lowered_last=False
    )
    assert change is not None and change.offset == 1


def test_waiting_plan_runs_with_the_provider_it_was_requested_with() -> None:
    from aido.engine.planning import _plan_rules, _plan_settings
    from aido.models import ProjectSettings

    now = ProjectSettings(planner_harness="claude-code", planner_model="sonnet", project_rules="R")
    plan = {
        "harness": "codex-cli",
        "requested_model": "gpt-6.1-sol",
        "effort": "high",
        "routing": {},
    }
    planned = _plan_settings(plan, now)
    assert (planned.planner_harness, planned.planner_model) == ("codex-cli", "gpt-6.1-sol")
    assert _plan_rules(plan, now) == "R"  # saved before rules were frozen: today's rules
    assert _plan_rules({**plan, "routing": {"project_rules": ""}}, now) == ""


def test_manual_choices_are_no_evidence_for_the_automatic_regime() -> None:
    manual = [
        {**o, "selection": "manual", "model": "opus", "effort": "max"} for o in _o("ffffff", 0, 6)
    ]
    assert (
        evaluate(role="worker", profile=STANDARD, offset=0, outcomes=manual, lowered_last=False)
        is None
    )
    task_exceptions = [{**o, "selection": "task"} for o in _o("cccc", 0, 3)]
    assert (
        evaluate(
            role="worker", profile=STANDARD, offset=0, outcomes=task_exceptions, lowered_last=False
        )
        is None
    )


def test_fixed_model_with_auto_effort_is_no_evidence_for_full_auto() -> None:
    mixed = [
        {**o, "selection": "mixed", "model": "opus", "effort": "low"} for o in _o("ffffff", 0, 3)
    ]
    assert (
        evaluate(role="worker", profile=STANDARD, offset=0, outcomes=mixed, lowered_last=False)
        is None
    )


def test_reused_effort_respects_todays_limit_and_removed_exceptions() -> None:
    old = Decision("worker", "claude-code", "sonnet", "high", "task", 3, "standard/normal")
    capped = _auto("worker", "claude-code", previous=old, max_effort="medium")
    assert capped.effort in ("low", "medium") and capped.selection != "task"
    plain = Decision("worker", "claude-code", "sonnet", "high", "auto", 3, "standard/normal")
    assert _auto("worker", "claude-code", previous=plain).effort == "high"  # still reused


def test_integration_rechecks_the_gate_for_tasks_approved_without_coverage(tmp_path: Path) -> None:
    from aido.models import TaskStatus, Verdict

    env = make_env(tmp_path)
    env.store.create_task(env.project_id, title="A", description="", acceptance="- a")
    run = env.orchestrator.start_run(env.project_id)
    env.tick_until(run.id, "T1", TaskStatus.REVIEWING)
    task = env.task("T1")
    # An approval of the previous AIDO version (no coverage record), then a crash in INTEGRATING.
    env.store.add_review(
        task_id=task.id,
        run_id=run.id,
        attempt=task.attempt,
        reviewer_role="reviewer",
        harness="mock-reviewer",
        requested_model=None,
        observed_model=None,
        effort=None,
        session_id=None,
        reviewed_sha=task.head_sha or "",
        verdict=Verdict.APPROVED,
        summary="old",
        findings=[],
        profile="single-review",
        settings_version=run.settings_version,
    )
    env.store.transition_task(task.id, TaskStatus.REVIEWING, TaskStatus.INTEGRATING, run_id=run.id)
    env.orchestrator.tick(run.id)
    task = env.task("T1")
    assert task.status is TaskStatus.BLOCKED
    assert "gate re-check failed" in (task.status_reason or "")
