"""Advisory local reviews: separate contexts, merging, conflicts, holds and stale records.

All reviewers are fakes; no model is called. The binding gate must behave exactly as before.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

import pytest
from pydantic import ValidationError

from aido.agents.base import AgentError, ReviewRequest, ReviewResult
from aido.agents.mock import MockPlanner
from aido.engine.advisory import (
    ESCALATION_ROLE,
    SlotResult,
    binding_reviews,
    escalation_findings,
    is_advisory_role,
    summarize,
)
from aido.engine.advisory_step import advisory_view, panel_slots
from aido.engine.gate import evaluate_gate
from aido.engine.scheduler import AgentSet
from aido.models import (
    ErrorCategory,
    Finding,
    ProjectSettings,
    ReviewRecord,
    RunState,
    TaskStatus,
    TestRecord,
    Verdict,
)

from engine_helpers import Env, make_env

COMPLETE = {"complete": True}


def finding(
    title: str, *, file: str = "app.py", line: int | None = 10, severity: str = "high"
) -> Finding:
    return Finding(severity=severity, file=file, line=line, title=title, explanation=title)  # type: ignore[arg-type]


class FakeAdvisor:
    """A local reviewer answering from a script; records what it was shown."""

    harness = "ollama"
    role = "reviewer"

    def __init__(
        self,
        model: str,
        answer: Callable[[ReviewRequest], ReviewResult] | None = None,
        digest: str = "a" * 64,
    ) -> None:
        self.model = model
        self.digest = digest
        self.answer = answer or (lambda _r: approve())
        self.requests: list[ReviewRequest] = []
        self.errors: list[AgentError] = []

    def review(self, request: ReviewRequest) -> ReviewResult:
        self.requests.append(request)
        if self.errors:
            raise self.errors.pop(0)
        result = self.answer(request)
        return ReviewResult(
            result.verdict,
            result.summary,
            result.findings,
            context_complete=result.context_complete,
            missing_context=result.missing_context,
            observed_model=f"{request.model}@{self.digest}/standard:fp",
        )


class FakeEscalation(FakeAdvisor):
    def __init__(self, harness: str, answer: Callable[[ReviewRequest], ReviewResult]) -> None:
        super().__init__("cli-default", answer)
        self.harness = harness


def approve() -> ReviewResult:
    return ReviewResult(Verdict.APPROVED, "ok", (), context_complete=True)


def object_(*findings: Finding) -> ReviewResult:
    return ReviewResult(Verdict.CHANGES_REQUESTED, "Fehler", findings, context_complete=True)


def advisory_env(
    tmp_path: Path,
    advisors: list[FakeAdvisor],
    escalation: dict[str, FakeAdvisor] | None = None,
    **settings: object,
) -> Env:
    values: dict[str, object] = {
        "advisory_review_models": [a.model for a in advisors],
        **settings,
    }
    env = make_env(tmp_path, **values)

    def agents(_settings: ProjectSettings) -> AgentSet:
        return AgentSet(
            worker=env.worker,
            reviewer=env.reviewer,
            planner=MockPlanner(),
            advisory=tuple(advisors),  # type: ignore[arg-type]
            escalation=escalation or {},  # type: ignore[arg-type]
        )

    env.orchestrator._agents = agents  # noqa: SLF001 - test wiring
    return env


def add_task(env: Env, description: str = "Implement it.") -> None:
    env.store.create_task(
        env.project_id, title="Feature", description=description, acceptance="works"
    )


def version(model: str) -> str:
    """A stable fake ``tag@digest`` (different models, different weights)."""
    return f"{model}@{hashlib.sha256(model.encode()).hexdigest()}"


def record(
    role: str, verdict: Verdict, findings: list[Finding], *, sha: str = "s" * 40, model: str = "m"
) -> ReviewRecord:
    return ReviewRecord(
        id=role,
        task_id="t",
        run_id="r",
        attempt=1,
        reviewer_role=role,
        harness="ollama",
        requested_model=model,
        observed_model=f"{version(model)}/standard:fp",
        effort="standard",
        session_id=None,
        reviewed_sha=sha,
        verdict=verdict,
        summary="",
        findings=findings,
        profile="advisory",
        settings_version=1,
        created_at=datetime.now(UTC),
        context_complete=True,
        coverage=COMPLETE,
    )


# --- consolidation (pure) ----------------------------------------------------------------


def test_agreeing_findings_are_merged_and_single_findings_stay_open() -> None:
    a = record(
        "advisory-1",
        Verdict.CHANGES_REQUESTED,
        [finding("Off-by-one bei Wiederholungen", line=12), finding("Logging fehlt", line=40)],
        model="gemma",
    )
    b = record(
        "advisory-2",
        Verdict.CHANGES_REQUESTED,
        [finding("Wiederholungen off-by-one", line=13, severity="critical")],
        model="qwen",
    )
    summary = summarize(
        "s" * 40, [SlotResult(0, "gemma", "done", a), SlotResult(1, "qwen", "done", b)]
    )
    assert summary.status == "objections"
    assert summary.independent_models == 2
    merged = {f.title: f for f in summary.findings}
    shared = next(f for f in summary.findings if len(f.slots) == 2)
    assert shared.severity == "critical"  # the most severe report wins, nothing is averaged
    assert shared.models == (version("gemma"), version("qwen"))
    assert merged["Logging fehlt"].slots == (0,)  # only one reviewer: kept, not voted away
    assert summary.needs_attention


def test_conflict_and_security_finding_survive_a_majority() -> None:
    secure = finding("Pfadausbruch über ../ möglich", file="paths.py", line=5)
    slots = [
        SlotResult(0, "gemma", "done", record("advisory-1", Verdict.APPROVED, [], model="gemma")),
        SlotResult(1, "qwen", "done", record("advisory-2", Verdict.APPROVED, [], model="qwen")),
        SlotResult(
            2, "other", "done", record("advisory-3", Verdict.CHANGES_REQUESTED, [secure], model="o")
        ),
    ]
    summary = summarize("s" * 40, slots)
    assert summary.status == "conflict"
    assert [f.title for f in summary.open_blocking] == [secure.title]
    assert summary.open_blocking[0].security
    assert summary.needs_attention
    assert any("Sicherheitsrelevante" in n for n in summary.notes)
    data = summary.to_json()
    assert data["security_findings"] == 1 and data["findings"][0]["reported_by"] == 1
    assert data["findings"][0]["of"] == 3


def test_same_model_twice_is_not_independent_confirmation() -> None:
    one = record("advisory-1", Verdict.CHANGES_REQUESTED, [finding("Fehler A")], model="qwen")
    two = record("advisory-2", Verdict.CHANGES_REQUESTED, [finding("Fehler A")], model="qwen")
    summary = summarize(
        "s" * 40, [SlotResult(0, "qwen", "done", one), SlotResult(1, "qwen", "done", two)]
    )
    assert summary.independent_models == 1
    assert summary.repeated_models == (version("qwen"),)
    assert summary.findings[0].models == (version("qwen"),)  # 2 reports, 1 model
    assert len(summary.findings[0].slots) == 2
    assert any("keine unabhängige Bestätigung" in n for n in summary.notes)


def test_incomplete_and_failed_slots_are_never_an_approval() -> None:
    partial = record("advisory-1", Verdict.APPROVED, [], model="gemma")
    partial = ReviewRecord(**{**partial.__dict__, "context_complete": False})
    summary = summarize(
        "s" * 40,
        [
            SlotResult(0, "gemma", "done", partial),
            SlotResult(1, "qwen", "failed", error="Ollama-Server nicht erreichbar"),
        ],
    )
    assert summary.status == "incomplete"
    assert not summary.needs_attention
    assert summarize("s" * 40, []).status == "not_configured"
    assert summarize("s" * 40, [SlotResult(0, "gemma", "pending")]).status == "pending"


def test_a_reviewer_never_merges_its_own_findings() -> None:
    one = record(
        "advisory-1",
        Verdict.CHANGES_REQUESTED,
        [finding("Fehler A", line=10), finding("Fehler A anders", line=11)],
        model="qwen",
    )
    summary = summarize("s" * 40, [SlotResult(0, "qwen", "done", one)])
    assert len(summary.findings) == 2


def test_escalation_findings_prefer_blocking_ones() -> None:
    a = record(
        "advisory-1",
        Verdict.CHANGES_REQUESTED,
        [finding("Klein", severity="low", line=90), finding("Schwer", line=5)],
        model="g",
    )
    picked = escalation_findings(summarize("s" * 40, [SlotResult(0, "g", "done", a)]))
    assert [f.title for f in picked] == ["Schwer"]
    assert "unbestätigt" in picked[0].explanation


def test_gate_ignores_advisory_reviews_completely() -> None:
    sha = "c" * 40
    tests = [
        TestRecord(
            "t1", "t", "r", sha, "unit", [], "passed", 0, None, datetime.now(UTC), datetime.now(UTC)
        )
    ]
    advisory_only = [
        record("advisory-1", Verdict.APPROVED, [], sha=sha),
        record(ESCALATION_ROLE, Verdict.APPROVED, [], sha=sha),
    ]
    decision = evaluate_gate(
        sha=sha,
        branch_tip=sha,
        test_command_id="unit",
        tests=tests,
        reviews=advisory_only,
        required_roles=("reviewer",),
        agent_mode="real",
        settings_version=1,
    )
    assert decision.outcome == "pending"  # two approvals, still no binding review
    assert binding_reviews(advisory_only) == []
    assert is_advisory_role(ESCALATION_ROLE) and not is_advisory_role("reviewer")


def test_settings_reject_automatic_or_too_many_advisory_models() -> None:
    ProjectSettings(advisory_review_models=["gemma4:31b-it-q4_K_M", "qwen3.8:27b"])
    ProjectSettings(advisory_review_models=["qwen3.8:27b", "qwen3.8:27b"])  # allowed, shown
    with pytest.raises(ValidationError):
        ProjectSettings(advisory_review_models=["auto"])
    with pytest.raises(ValidationError):
        ProjectSettings(advisory_review_models=["a"] * 5)
    with pytest.raises(ValidationError):
        ProjectSettings(advisory_review_effort="auto")
    with pytest.raises(ValidationError):
        ProjectSettings(advisory_escalation="ollama")  # type: ignore[arg-type]


# --- engine ------------------------------------------------------------------------------


def test_two_advisors_review_in_separate_contexts_and_never_approve(tmp_path: Path) -> None:
    gemma, qwen = FakeAdvisor("gemma4:31b-it-q4_K_M"), FakeAdvisor("qwen3.8:27b")
    env = advisory_env(tmp_path, [gemma, qwen])
    add_task(env)
    run = env.orchestrator.start_run(env.project_id)
    env.run_all()

    assert env.store.get_run(run.id).state is RunState.COMPLETED
    task = env.task("T1")
    reviews = env.store.reviews(task_id=task.id)
    assert [r.reviewer_role for r in reviews] == ["advisory-1", "advisory-2", "reviewer"]
    assert {r.reviewed_sha for r in reviews} == {task.head_sha}
    for advisor in (gemma, qwen):
        (request,) = advisor.requests
        assert request.model == advisor.model and request.sha == task.head_sha
        assert not request.can_read_files and request.file_contents  # inline, own material
        assert request.previous_findings == () and request.advisory_findings == ()
        assert request.available_checks == ()
    # The binding reviewer saw nothing of the advisory reviews.
    (binding,) = env.reviewer.requests
    assert binding.previous_findings == () and binding.advisory_findings == ()
    view = advisory_view(env.store, task)
    assert view is not None and view["current"]["status"] == "approved"
    assert view["current"]["coverage"]["complete"] == 2


def test_objections_on_an_approved_commit_wait_for_the_user(tmp_path: Path) -> None:
    bug = finding("Token wird ins Log geschrieben", file="app.py", line=3)
    gemma = FakeAdvisor("gemma4:31b-it-q4_K_M", lambda _r: object_(bug))
    qwen = FakeAdvisor("qwen3.8:27b")
    env = advisory_env(tmp_path, [gemma, qwen])
    add_task(env)
    run = env.orchestrator.start_run(env.project_id)
    env.run_all()

    run = env.store.get_run(run.id)
    task = env.task("T1")
    assert run.state is RunState.NEEDS_USER
    assert task.status is TaskStatus.REVIEWING  # nothing integrated behind the user's back
    assert "sicherheitsrelevant" in (run.state_reason or "")
    view = advisory_view(env.store, task)
    assert view is not None and view["offer_pending"]
    assert view["current"]["status"] == "conflict"

    with pytest.raises(Exception, match="another commit"):
        env.orchestrator.decide_advisory(task.id, "0" * 40, "continue")
    env.orchestrator.decide_advisory(task.id, task.head_sha or "", "continue")
    env.run_all()
    assert env.store.get_run(run.id).state is RunState.COMPLETED
    assert env.task("T1").status is TaskStatus.COMPLETED
    with pytest.raises(Exception, match="no advisory decision"):
        env.orchestrator.decide_advisory(task.id, task.head_sha or "", "continue")


def test_user_chosen_extra_review_can_send_the_task_back(tmp_path: Path) -> None:
    bug = finding("Off-by-one", file="README.md", line=1)
    state = {"round": 0}

    def gemma_answer(request: ReviewRequest) -> ReviewResult:
        return object_(bug) if request.attempt == 1 and state["round"] == 0 else approve()

    gemma = FakeAdvisor("gemma4:31b-it-q4_K_M", gemma_answer)
    qwen = FakeAdvisor("qwen3.8:27b", lambda _r: object_(bug) if state["round"] == 0 else approve())

    def codex_answer(request: ReviewRequest) -> ReviewResult:
        state["round"] += 1
        return object_(finding("Off-by-one bestätigt", file="README.md", line=1))

    codex = FakeEscalation("codex-cli", codex_answer)
    env = advisory_env(tmp_path, [gemma, qwen], {"codex-cli": codex})
    add_task(env)
    run = env.orchestrator.start_run(env.project_id)
    env.run_all()
    first = env.task("T1")
    assert env.store.get_run(run.id).state is RunState.NEEDS_USER

    env.orchestrator.decide_advisory(first.id, first.head_sha or "", "codex-cli")
    env.run_all()

    assert env.store.get_run(run.id).state is RunState.COMPLETED
    task = env.task("T1")
    assert task.correction_rounds == 1 and task.head_sha != first.head_sha
    (request,) = codex.requests
    assert request.sha == first.head_sha
    assert [f.title for f in request.advisory_findings] == ["Off-by-one"]
    correction = env.worker.requests[1]
    assert [f.title for f in correction.feedback] == ["Off-by-one bestätigt"]
    # The new commit got a fresh panel; the old one is listed as outdated, never reused.
    assert [r.sha for r in gemma.requests] == [first.head_sha, task.head_sha]
    view = advisory_view(env.store, task)
    assert view is not None
    assert view["current"]["sha"] == task.head_sha
    assert view["outdated"] == [{"sha": first.head_sha, "reviews": 2}]
    assert view["escalations"][0]["current"] is False
    # A later binding review checks the escalation's objection, never the panel's.
    second_binding = env.reviewer.requests[-1]
    assert [f.title for f in second_binding.previous_findings] == ["Off-by-one bestätigt"]


def test_standing_permission_runs_the_extra_review_without_asking(tmp_path: Path) -> None:
    bug = finding("Race condition beim Speichern", line=7)
    claude = FakeEscalation("claude-code", lambda _r: approve())
    env = advisory_env(
        tmp_path,
        [FakeAdvisor("qwen3.8:27b", lambda _r: object_(bug))],
        {"claude-code": claude},
        advisory_escalation="claude-code",
    )
    add_task(env)
    run = env.orchestrator.start_run(env.project_id)
    env.run_all()
    assert env.store.get_run(run.id).state is RunState.COMPLETED
    assert len(claude.requests) == 1
    assert claude.requests[0].advisory_findings[0].title == bug.title
    roles = [r.reviewer_role for r in env.store.reviews(task_id=env.task("T1").id)]
    assert roles == ["advisory-1", "reviewer", ESCALATION_ROLE]


def test_failed_extra_review_asks_again_instead_of_continuing(tmp_path: Path) -> None:
    bug = finding("Datenverlust", line=7)
    claude = FakeEscalation("claude-code", lambda _r: approve())
    claude.errors.append(AgentError(ErrorCategory.TOOL_CRASH, "kaputt"))
    env = advisory_env(
        tmp_path,
        [FakeAdvisor("qwen3.8:27b", lambda _r: object_(bug))],
        {"claude-code": claude},
        advisory_escalation="claude-code",
    )
    add_task(env)
    run = env.orchestrator.start_run(env.project_id)
    env.run_all()
    run = env.store.get_run(run.id)
    assert run.state is RunState.NEEDS_USER
    assert "kam nicht zustande" in (run.state_reason or "")
    task = env.task("T1")
    env.orchestrator.decide_advisory(task.id, task.head_sha or "", "claude-code")
    env.run_all()
    assert env.store.get_run(run.id).state is RunState.COMPLETED
    assert len(claude.requests) == 2


def test_mode_off_only_shows_the_findings(tmp_path: Path) -> None:
    advisor = FakeAdvisor("qwen3.8:27b", lambda _r: object_(finding("Fehler")))
    env = advisory_env(tmp_path, [advisor], advisory_escalation="off")
    add_task(env)
    run = env.orchestrator.start_run(env.project_id)
    env.run_all()
    assert env.store.get_run(run.id).state is RunState.COMPLETED
    view = advisory_view(env.store, env.task("T1"))
    assert view is not None and view["current"]["open_blocking"] == 1


def test_failing_advisor_is_retried_once_then_shown_without_switching(tmp_path: Path) -> None:
    down = AgentError(ErrorCategory.NETWORK_ERROR, "Ollama-Server nicht erreichbar")
    flaky = FakeAdvisor("gemma4:31b-it-q4_K_M")
    flaky.errors += [down, down]
    claude = FakeEscalation("claude-code", lambda _r: approve())
    env = advisory_env(tmp_path, [flaky, FakeAdvisor("qwen3.8:27b")], {"claude-code": claude})
    add_task(env)
    run = env.orchestrator.start_run(env.project_id)
    env.run_all()
    assert env.store.get_run(run.id).state is RunState.COMPLETED
    assert len(flaky.requests) == 2 and claude.requests == []
    view = advisory_view(env.store, env.task("T1"))
    assert view is not None
    current = view["current"]
    assert current["status"] == "incomplete"
    assert current["slots"][0]["status"] == "failed"
    assert "nicht erreichbar" in current["slots"][0]["error"]


def test_missing_model_is_not_retried(tmp_path: Path) -> None:
    missing = FakeAdvisor("nicht-da:1b")
    missing.errors.append(AgentError(ErrorCategory.POLICY_BLOCK, "nicht installiert"))
    env = advisory_env(tmp_path, [missing])
    add_task(env)
    env.orchestrator.start_run(env.project_id)
    env.run_all()
    assert len(missing.requests) == 1


def test_interrupted_advisory_call_is_repeated_once(tmp_path: Path) -> None:
    advisor = FakeAdvisor("qwen3.8:27b")
    env = advisory_env(tmp_path, [advisor])
    add_task(env)
    run = env.orchestrator.start_run(env.project_id)
    env.tick_until(run.id, "T1", TaskStatus.REVIEWING)
    task = env.task("T1")
    sha = task.head_sha or ""
    # A crash after the call was recorded as running, before its outcome was saved.
    env.store.start_agent_call(
        run_id=run.id,
        task_id=task.id,
        idempotency_key=f"{task.id}:a{task.attempt}:advisory-1:{sha[:12]}:{run.id}:n1",
        role="advisory-1",
        harness="ollama",
        requested_model="qwen3.8:27b",
        effort="standard",
    )
    assert panel_slots(env.store, env.store.get_run(run.id), task, sha)[0].status == "running"
    env.run_all()
    assert env.store.get_run(run.id).state is RunState.COMPLETED
    assert len(advisor.requests) == 1
    calls = [c for c in env.store.list_agent_calls(task_id=task.id) if c.role == "advisory-1"]
    assert [c.status for c in calls] == ["interrupted", "done"]


def test_stopping_cancels_without_marking_the_slot_failed(tmp_path: Path) -> None:
    advisor = FakeAdvisor("qwen3.8:27b")
    advisor.errors.append(AgentError(ErrorCategory.CANCELLED, "stopped"))
    env = advisory_env(tmp_path, [advisor])
    add_task(env)
    run = env.orchestrator.start_run(env.project_id)
    env.tick_until(run.id, "T1", TaskStatus.REVIEWING)
    task = env.task("T1")
    env.orchestrator.tick(run.id)  # the advisory call is cancelled
    slots = panel_slots(env.store, env.store.get_run(run.id), task, task.head_sha or "")
    assert slots[0].status == "pending"


def test_evidence_lists_only_binding_reviews(tmp_path: Path) -> None:
    from aido.engine.checkpoints import run_checkpoints

    env = advisory_env(tmp_path, [FakeAdvisor("qwen3.8:27b")])
    add_task(env)
    run = env.orchestrator.start_run(env.project_id)
    env.run_all()
    points = run_checkpoints(env.orchestrator, env.store.get_run(run.id))
    assert points[-1]["review"] == "mock-reviewer"


# --- review L1 findings (Codex, 30.10.2026) ------------------------------------------------


def test_an_extra_review_without_complete_context_does_not_clear_the_hold(tmp_path: Path) -> None:
    def partial(_r: ReviewRequest) -> ReviewResult:
        return ReviewResult(
            Verdict.APPROVED, "ok", (), context_complete=False, missing_context=("store.py",)
        )

    claude = FakeEscalation("claude-code", partial)
    env = advisory_env(
        tmp_path,
        [FakeAdvisor("qwen3.8:27b", lambda _r: object_(finding("Datenverlust", line=4)))],
        {"claude-code": claude},
        advisory_escalation="claude-code",
    )
    add_task(env)
    run = env.orchestrator.start_run(env.project_id)
    env.run_all()
    run = env.store.get_run(run.id)
    assert run.state is RunState.NEEDS_USER
    assert "ohne vollständigen Kontext" in (run.state_reason or "")
    assert env.task("T1").status is TaskStatus.REVIEWING


def test_namespaced_tags_and_aliases_are_counted_by_their_weights() -> None:
    def rec(role: str, observed: str) -> ReviewRecord:
        base = record(role, Verdict.CHANGES_REQUESTED, [finding("Fehler A")])
        return ReviewRecord(**{**base.__dict__, "observed_model": observed})

    one, two = "1" * 64, "2" * 64
    namespaced = summarize(
        "s" * 40,
        [
            SlotResult(0, "org/qwen", "done", rec("advisory-1", f"org/qwen@{one}/standard:fp")),
            SlotResult(1, "org/gemma", "done", rec("advisory-2", f"org/gemma@{two}/standard:fp")),
        ],
    )
    assert namespaced.independent_models == 2
    assert namespaced.findings[0].models == (f"org/qwen@{one}", f"org/gemma@{two}")
    aliases = summarize(
        "s" * 40,
        [
            SlotResult(0, "qwen:latest", "done", rec("advisory-1", f"qwen:latest@{one}/s:f")),
            SlotResult(1, "qwen:27b", "done", rec("advisory-2", f"qwen:27b@{one}/s:f")),
        ],
    )
    assert aliases.independent_models == 1  # two names, the same weights
    assert aliases.to_json()["findings"][0]["independent_reporters"] == 1


def test_a_finished_call_without_a_stored_review_counts_as_a_failed_try(tmp_path: Path) -> None:
    env = advisory_env(tmp_path, [FakeAdvisor("qwen3.8:27b")])
    add_task(env)
    run = env.orchestrator.start_run(env.project_id)
    env.tick_until(run.id, "T1", TaskStatus.REVIEWING)
    task = env.task("T1")
    sha = task.head_sha or ""
    prefix = f"{task.id}:a{task.attempt}:advisory-1:{sha[:12]}:{run.id}:"
    for number in (1, 2):
        call, _ = env.store.start_agent_call(
            run_id=run.id,
            task_id=task.id,
            idempotency_key=f"{prefix}n{number}",
            role="advisory-1",
            harness="ollama",
            requested_model="qwen3.8:27b",
            effort="standard",
        )
        env.store.finish_agent_call(call.id, status="done")
    (slot,) = panel_slots(env.store, env.store.get_run(run.id), task, sha)
    assert slot.status == "failed" and "nicht gespeichert" in slot.error
