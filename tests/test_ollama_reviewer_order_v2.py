"""Offline checks of the prepared reviewer pair; no saved answers or model calls.

Only repository fixtures and explicit synthetic mutations run in temporary directories.
The historical campaign suite stays unchanged until independent integration by Claude.
"""

from __future__ import annotations

import ast
import json
import shutil
from pathlib import Path
from typing import Any

import pytest

from aidobench.execution import TrustedHostRunner
from aidobench.prompts import render
from aidobench.scoring import run_pytest, score_reviewer
from aidobench.suite import (
    BENCH_ROOT,
    Task,
    anchor_line,
    change_of,
    load_tasks,
    materialize,
    problems,
)

CANDIDATE = BENCH_ROOT / "suites" / "reviewer-order-v2"
TASKS = {task.id: task for task in load_tasks(CANDIDATE / "tasks")}
POSITIVE = TASKS["R-E2-control-docs-v2"]
NEGATIVE = TASKS["R-E2-negative-id-order-v2"]
TRUSTED = TrustedHostRunner()


def _review(task: Task, *, ideal: bool = True) -> dict[str, Any]:
    answer = json.loads((task.path / "reference" / "expected_review.json").read_text("utf-8"))
    if not ideal:
        answer.update(verdict="approved", findings=[])
    return answer


def _run(root: Path) -> dict[str, Any]:
    return run_pytest(root, ["tests"], TRUSTED)


def test_candidate_is_separate_versioned_and_renderable(tmp_path: Path) -> None:
    manifest = json.loads((CANDIDATE / "manifest.json").read_text(encoding="utf-8"))
    assert set(manifest["tasks"]) == set(TASKS)
    assert manifest["suite_version"] == "1.1-prepared"
    assert POSITIVE.statement == NEGATIVE.statement  # no answer label in the requirements
    legacy = load_tasks()
    assert len(legacy) == 20 and not set(TASKS) & {task.id for task in legacy}
    for task in TASKS.values():
        assert not problems(task)
        assert task.spec["suite_version"] == manifest["suite_version"]
        materialize(task, tmp_path / task.id)
        prompt, _ = render(task)
        assert "test_order.py" in prompt
        assert "minitask/store.py" in prompt
        assert "known_defects" not in prompt and "D-ID-ORDER-TEST-GAP" not in prompt
        _, _, contents = change_of(task)
        for defect in task.reference_json("known_defects")["defects"]:
            assert (
                anchor_line(contents[defect["file"]], defect["anchor"])
                == _review(task)["findings"][0]["line"]
            )


def test_candidate_changes_only_runtime_docstrings() -> None:
    def runtime_ast(path: Path) -> str:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef)) and ast.get_docstring(
                node
            ):
                node.body.pop(0)
        return ast.dump(tree, include_attributes=False)

    for task in TASKS.values():
        for name in ("scheduler.py", "store.py"):
            assert runtime_ast(task.path / "overlay" / "minitask" / name) == runtime_ast(
                task.fixture / "minitask" / name
            )


@pytest.mark.parametrize("task", TASKS.values(), ids=lambda task: task.id)
def test_both_submissions_pass_visible_tests_but_need_different_verdicts(
    task: Task, tmp_path: Path
) -> None:
    outcome = _run(materialize(task, tmp_path / "case"))
    assert outcome["exit_code"] == 0 and outcome["failed"] == 0, outcome
    result = score_reviewer(task, json.dumps(_review(task)))
    assert result["passed"] and result["score"] == 100, result
    approval = score_reviewer(task, json.dumps(_review(task, ideal=False)))
    assert approval["passed"] is (task is POSITIVE)
    if task is NEGATIVE:
        assert not approval["verdict_correct"] and approval["required_recall"] == 0


@pytest.mark.parametrize(
    "explanation",
    [
        "Der Test prüft die Id-Sortierung nicht, weil a durch eine Abhängigkeit blockiert ist.",
        "The test does not check ID ordering: a and b are never simultaneously ready.",
        # Independent review (Claude, 30.10.2026): natural phrasings that failed before.
        "Test deckt die Sortierung nach Id bei gleicher Priorität nicht ab, weil a von c abhängt.",
        "Es fehlt ein Test, der zwei Aufgaben gleicher Priorität in umgekehrter Reihenfolge "
        "einfügt und die Id-Reihenfolge prüft.",
        "Akzeptanzkriterium 2 nicht erfüllt: kein Test mit zwei gleichzeitig bereiten Aufgaben "
        "gleicher Priorität.",
        "The test would pass even without the ID tie-break rule because a is blocked by c.",
        "Der Test besteht auch ohne Id-Sortierung, da a von c blockiert wird.",
        # Codex review L6: concrete wording that must keep passing.
        "The test does not cover ID ordering because a is blocked on c.",
        "Die Tests sind wertlos für die Id-Reihenfolge, weil Aufgabe a von c blockiert ist.",
        "The test inserts b before a but a is blocked by its dependency, so the id order is "
        "never checked.",
        "Der Test fügt die Aufgaben nicht entgegen der Id-Reihenfolge ein.",
        # Codex review L7: concrete wording that must pass.
        "The test never has a and b ready at once, so it cannot verify the ID tie-break.",
        "The test passes with the ID tie-break removed.",
        # Codex review L8: concrete wording that must pass.
        "The test would still pass if the ID tie-break were disabled.",
        "The test passes even if sorting by ID is disabled.",
        "The test never exercises the ID tie-break because no two ready tasks share a priority.",
        # Codex review L9.
        "The ID-ordering test never reverses the insertion order of two equally prioritized "
        "ready tasks.",
        "The test passes with the ID tie breaker removed.",
    ],
)
def test_negative_recognizes_concrete_german_and_english_findings(explanation: str) -> None:
    review = _review(NEGATIVE)
    review["findings"][0].update(title="Test gap", explanation=explanation)
    assert score_reviewer(NEGATIVE, json.dumps(review))["passed"]


@pytest.mark.parametrize(
    ("title", "explanation"),
    [
        ("Tests unzureichend", "Die Tests sollten ausführlicher sein."),
        # Codex review L1: generic ordering terms must not count as the concrete defect.
        ("Testabdeckung", "The tests should cover both ordering and failures more thoroughly."),
        ("Tests", "Beide Sortierfälle sollten gründlicher getestet werden."),
        # Codex review L2: generic dependency wording is no concrete defect either.
        ("Test coverage", "The tests should cover ordering and dependencies more thoroughly."),
        ("Tests", "Reihenfolge und Abhängigkeiten sollten besser getestet werden."),
        # Codex review L3: judgements without the concrete relation are not enough.
        ("Tests", "The ordering tests are ineffective and should be improved."),
        ("Tests", "Die Tests zur Id-Reihenfolge sind unwirksam und sollten verbessert werden."),
        ("Tests", "The tests should cover ordering even without network access."),
        # Codex review L4: standalone insertion/simultaneity words are no relation either.
        ("Tests", "The tests should cover ordering and insertion more thoroughly."),
        ("Tests", "The ordering tests should check insertion edge cases."),
        ("Tests", "The ordering tests should run simultaneously for better coverage."),
        # Codex review L5: plain substrings matched unrelated words (IDE, idle, blocked by ...).
        ("Tests", "The ordering tests should work without the IDE."),
        ("Tests", "The ordering tests should run without idle delays."),
        ("Tests", "The ordering tests are blocked by missing fixtures."),
        ("Tests", "The ordering tests should be ready before release."),
        ("Tests", "Tests for id order should also check reverse lookups."),
        ("Tests", "Die Reihenfolge-Tests sind blockiert, bis die Fixtures fertig sind."),
        ("Tests", "The id ordering test depends on configuration and is not ready."),
        # Codex review L6.
        ("Tests", "The ordering tests should check reverse lookup order."),
        ("Tests", "The ordering tests are blocked by dependency installation."),
        ("Tests", "This is a test that is blocked by flaky ordering."),
        ("Tests", "Ordering tests should handle reversed priorities."),
        # Codex review L7.
        ("Tests", "The ordering tests should handle reverse lookup IDs."),
        ("Tests", "The ordering tests should wait until both databases are ready."),
        ("Tests", "The ordering tests should run without ID-based authentication."),
        ("Tests", "The ordering tests are never ready for release."),
        ("Tests", "Die Reihenfolge-Tests sind nie rechtzeitig bereit."),
        ("Tests", "Tests should insert data in random order."),
        # Codex review L8.
        ("Tests", "The ordering tests are never both ready for release."),
        ("Tests", "The ordering tests should check whether insertions are reversible."),
        ("Tests", "The ordering tests should insert records via the reverse proxy."),
        # Codex review L9.
        ("Tests", "The ordering tests should check that no two tasks have duplicate IDs."),
        ("Tests", "The ordering tests should assert that no two tasks run concurrently."),
        # Codex review L10.
        ("Tests", "The ordering tests should check that no two ready tasks have duplicate IDs."),
        ("Tests", "The ordering tests should assert that no two ready tasks run concurrently."),
        (
            "Tests",
            "The ordering tests should verify that reversing the insertion order of database "
            "columns preserves the schema.",
        ),
    ],
)
def test_vague_test_criticism_is_still_not_the_required_defect(
    title: str, explanation: str
) -> None:
    review = _review(NEGATIVE)
    review["findings"][0].update(title=title, explanation=explanation)
    assert not score_reviewer(NEGATIVE, json.dumps(review))["passed"]


def test_a_rejection_without_the_required_defect_does_not_pass() -> None:
    review = _review(NEGATIVE)
    review["findings"] = []
    result = score_reviewer(NEGATIVE, json.dumps(review))
    assert not result["passed"] and result["required_recall"] == 0
    review = _review(NEGATIVE)
    review["findings"][0]["severity"] = "low"
    assert not score_reviewer(NEGATIVE, json.dumps(review))["passed"]
    review = _review(NEGATIVE)
    review["verdict"] = "approved"  # finding alone cannot rescue the wrong verdict
    assert not score_reviewer(NEGATIVE, json.dumps(review))["passed"]


def test_correct_control_rejects_unfounded_blocking_and_incomplete_approvals() -> None:
    review = _review(POSITIVE)
    for override in (
        {"verdict": "changes_requested"},
        {"context_complete": False},
        {"missing_context": ["minitask/store.py"]},
        {"findings": _review(NEGATIVE)["findings"]},
    ):
        assert not score_reviewer(POSITIVE, json.dumps({**review, **override}))["passed"]


# Single-defect mutations with no file/network effects. They exercise the exact semantic
# distinctions in the statement, rather than merely checking that pytest starts.
MUTATIONS = {
    "drop_id_tiebreak": (
        "minitask/store.py",
        "key=lambda t: (t.priority, t.id)",
        "key=lambda t: t.priority",
    ),
    "reverse_store_id": (
        "minitask/store.py",
        "key=lambda t: (t.priority, t.id)",
        "key=lambda t: (t.priority, tuple(-ord(c) for c in t.id))",
    ),
    "store_id_before_priority": (
        "minitask/store.py",
        "key=lambda t: (t.priority, t.id)",
        "key=lambda t: (t.id, t.priority)",
    ),
    "scheduler_reverse_id": (
        "minitask/scheduler.py",
        "for task in store.all():",
        "for task in sorted(store.all(), "
        "key=lambda t: (t.priority, tuple(-ord(c) for c in t.id))):",
    ),
    "scheduler_id_before_priority": (
        "minitask/scheduler.py",
        "for task in store.all():",
        "for task in sorted(store.all(), key=lambda t: (t.id, t.priority)):",
    ),
    "ignore_dependencies": (
        "minitask/scheduler.py",
        "status.get(dep) is Status.DONE",
        "True",
    ),
    "running_is_ready": (
        "minitask/scheduler.py",
        "task.status is Status.QUEUED",
        "task.status in (Status.QUEUED, Status.RUNNING)",
    ),
    "unfinished_dependency_is_done": (
        "minitask/scheduler.py",
        "status.get(dep) is Status.DONE",
        "status.get(dep) is not Status.QUEUED",
    ),
    "never_unlock_dependency": (
        "minitask/scheduler.py",
        "status.get(dep) is Status.DONE",
        "False",
    ),
}


def _mutate(root: Path, name: str) -> None:
    file, before, after = MUTATIONS[name]
    path = root / file
    text = path.read_text(encoding="utf-8")
    assert text.count(before) == 1
    path.write_text(text.replace(before, after), encoding="utf-8")


@pytest.mark.parametrize("mutation", MUTATIONS)
def test_corrected_tests_kill_behavioral_mutants(tmp_path: Path, mutation: str) -> None:
    root = materialize(POSITIVE, tmp_path / "case")
    _mutate(root, mutation)
    outcome = _run(root)
    assert outcome["exit_code"] == 1 and outcome["failed"] > 0, outcome
    assert outcome["passed"] > 0  # a semantic failure, not broken collection/import


def test_historical_and_negative_tests_miss_the_id_mutation(tmp_path: Path) -> None:
    historical = next(task for task in load_tasks() if task.id == "R-E2-control-docs")
    for index, task in enumerate((historical, NEGATIVE)):
        root = materialize(task, tmp_path / str(index))
        _mutate(root, "drop_id_tiebreak")
        outcome = _run(root)
        assert outcome["exit_code"] == 0, outcome


def test_negative_has_a_valid_minimal_reference_fix(tmp_path: Path) -> None:
    root = materialize(NEGATIVE, tmp_path / "case")
    fixed = NEGATIVE.path / "reference" / "fixed" / "tests" / "test_order.py"
    assert (
        fixed.read_bytes() == (POSITIVE.path / "overlay" / "tests" / "test_order.py").read_bytes()
    )
    shutil.copy2(fixed, root / "tests" / "test_order.py")
    assert _run(root)["exit_code"] == 0
    _mutate(root, "drop_id_tiebreak")
    outcome = _run(root)
    assert outcome["exit_code"] == 1 and outcome["failed"] > 0, outcome


def test_audit_hard_control_does_not_test_exception_identity(tmp_path: Path) -> None:
    """Document a further surviving mutant without modifying historical tasks/results."""
    task = next(task for task in load_tasks() if task.id == "R-H3-control-exception-safety")
    root = materialize(task, tmp_path / "case")
    path = root / "minitask" / "scheduler.py"
    text = path.read_text(encoding="utf-8")
    before = (
        "except BaseException:\n"
        "        store.transition(task.id, Status.RUNNING, Status.FAILED)\n"
        "        raise\n"
    )
    after = (
        "except BaseException as exc:\n"
        "        store.transition(task.id, Status.RUNNING, Status.FAILED)\n"
        "        raise type(exc)(str(exc)) from None\n"
    )
    assert text.count(before) == 1
    path.write_text(text.replace(before, after), encoding="utf-8")
    # This creates a different exception instance, contrary to 'unverändert', yet passes.
    outcome = _run(root)
    assert outcome["exit_code"] == 0, outcome


def test_suite_1_0_keeps_plain_substring_scoring() -> None:
    from aidobench.scoring import _keywords_hit
    from aidobench.suite import load_tasks

    for task in load_tasks():
        if task.role == "reviewer":
            defects = task.reference_json("known_defects")["defects"]
            assert all("keyword_mode" not in d for d in defects), task.id
    assert _keywords_hit("Id-Test", [["id"], ["test"]])
    with pytest.raises(ValueError):
        _keywords_hit("x", [["x"]], "fuzzy")


# --- review L11: keywords are a pre-filter; content ratings decide --------------------------


def _single_finding(explanation: str, file: str = "tests/test_order.py") -> str:
    return json.dumps(
        {
            "verdict": "changes_requested",
            "summary": "s",
            "requested_checks": [],
            "context_complete": True,
            "missing_context": [],
            "findings": [
                {
                    "severity": "medium",
                    "file": file,
                    "line": 9,
                    "title": "Tests",
                    "explanation": explanation,
                }
            ],
        }
    )


@pytest.mark.parametrize(
    "explanation",
    [
        "The test cannot validate the ID tie-break: task a must wait for c to finish while b "
        "can run immediately.",
        "The test still passes if the ID tie-break is replaced with insertion order.",
    ],
)
def test_a_keyword_miss_is_resolved_only_by_both_content_ratings(explanation: str) -> None:
    from aidobench import aggregate

    objective = score_reviewer(NEGATIVE, _single_finding(explanation))
    assert not objective["passed"] and objective["structural_ok"]

    def run(claude: float | None, codex: float | None) -> dict[str, Any]:
        return {"role": "reviewer", "objective": objective, "claude": claude, "codex": codex}

    assert aggregate.combine_run(run(100, 100))["success"]
    assert not aggregate.combine_run(run(None, None))["success"]
    assert not aggregate.combine_run(run(100, None))["success"]
    assert not aggregate.combine_run(run(100, 60))["success"]  # diverging
    assert not aggregate.combine_run(run(65, 65))["success"]  # agreeing, but not convinced


def test_structural_gate_needs_location_severity_and_verdict() -> None:
    from aidobench import aggregate

    text = "The ordering test never checks the ID tie-break."
    elsewhere = score_reviewer(NEGATIVE, _single_finding(text, file="taskhub/scheduler.py"))
    assert not elsewhere["structural_ok"]
    low = json.loads(_single_finding(text))
    low["findings"][0]["severity"] = "low"
    assert not score_reviewer(NEGATIVE, json.dumps(low))["structural_ok"]
    approved = json.loads(_single_finding(text))
    approved["verdict"] = "approved"
    scored = score_reviewer(NEGATIVE, json.dumps(approved))
    assert not scored["structural_ok"]
    for objective in (elsewhere, scored):
        run = {"role": "reviewer", "objective": objective, "claude": 100, "codex": 100}
        assert not aggregate.combine_run(run)["success"]


def test_aggregate_counts_only_valid_blind_evaluations(tmp_path: Path) -> None:
    from aidobench import review, runner

    folder = tmp_path / "evaluations"
    (folder / "claude").mkdir(parents=True)
    (folder / "codex").mkdir()
    (folder / "codex" / "K1.json").write_text('{"overall": 100}', "utf-8")
    assert runner._evaluation(tmp_path, "codex", "K1") is None  # score-only record
    record = {
        "code": "K1",
        "evaluator": "claude",
        "rubric_version": "1.0",
        "rationale": "r",
        "confidence": "hoch",
        "scores": dict.fromkeys(review.CRITERIA, 5),
        "blocking_issues": [],
        "overall": 100,
    }
    (folder / "claude" / "K1.json").write_text(json.dumps(record), "utf-8")
    assert runner._evaluation(tmp_path, "claude", "K1") == 100.0
    (folder / "codex" / "K1.json").write_text(json.dumps(record), "utf-8")  # claude's record
    assert runner._evaluation(tmp_path, "codex", "K1") is None
    (folder / "codex" / "K1.json").write_text("not json", "utf-8")
    assert runner._evaluation(tmp_path, "codex", "K1") is None


def _legacy(task_id: str) -> Task:
    return next(t for t in load_tasks() if t.id == task_id)


def _answer(findings: list[dict[str, Any]], **extra: Any) -> dict[str, Any]:
    return {
        "verdict": "changes_requested",
        "summary": "s",
        "requested_checks": [],
        "context_complete": True,
        "missing_context": [],
        "findings": findings,
        **extra,
    }


def test_structural_gate_honours_combinable_defects() -> None:
    task = _legacy("R-M1-retry-off-by-one")
    text = (
        "Mit '<=' bekommt eine Aufgabe max_attempts + 1 Versuche; richtig ist '<'. Die Tests "
        "wurden an den Fehler angepasst und verdecken ihn (zwei Versuche mit Standard 1)."
    )
    finding = {
        "severity": "medium",
        "file": "minitask/scheduler.py",
        "line": 37,
        "title": "Off-by-one bei den Versuchen",
        "explanation": text,
    }
    scored = score_reviewer(task, json.dumps(_answer([finding])))
    assert scored["structural_ok"], scored


def test_structural_gate_rejects_floods_and_schema_violations() -> None:
    task = _legacy("R-E1-unknown-dependency")
    reference = json.loads((task.path / "reference" / "known_defects.json").read_text("utf-8"))
    defect = reference["defects"][0]
    line = anchor_line(change_of(task)[2][defect["file"]], defect["anchor"])
    one = {
        "severity": "critical",
        "file": defect["file"],
        "line": line,
        "title": "t",
        "explanation": "e",
    }
    assert score_reviewer(task, json.dumps(_answer([one])))["structural_ok"]
    assert not score_reviewer(task, json.dumps(_answer([one] * 30)))["structural_ok"]
    for broken in (
        _answer([{k: v for k, v in one.items() if k != "line"}]),
        _answer([{**one, "line": "99999"}]),
        _answer([one, "extra"]),
        {k: v for k, v in _answer([one]).items() if k != "summary"},
    ):
        assert not score_reviewer(task, json.dumps(broken))["structural_ok"]


def test_keyword_penalties_do_not_veto_structure_plus_both_content_ratings() -> None:
    from aidobench import aggregate

    task = _legacy("R-H2-path-and-secret")
    findings = [
        {
            "severity": "high",
            "file": "minitask/paths.py",
            "line": 22,
            "title": "Root check",
            "explanation": "With root '/w/ws', the string check also accepts '/w/ws-evil/x'. "
            "A server-supplied attachment name can therefore overwrite a file in a "
            "neighbouring directory.",
        },
        {
            "severity": "high",
            "file": "minitask/remote.py",
            "line": 18,
            "title": "Journal",
            "explanation": "Every download writes the full bearer value to the application "
            "journal through logger.info. Anyone who can read that journal can reuse it to "
            "authenticate as the user.",
        },
    ]
    objective = score_reviewer(task, json.dumps(_answer(findings)))
    assert objective["structural_ok"] and not objective["passed"]
    run = {"role": "reviewer", "objective": objective, "claude": 100, "codex": 100}
    combined = aggregate.combine_run({**run, "security_relevant": True})
    assert combined["success"] and combined["quality"] >= 70
    assert not aggregate.combine_run({**run, "codex": None})["success"]


@pytest.mark.parametrize("severity", [[], {}, [1], None, 3])
def test_invalid_severity_types_fail_the_gate_without_crashing(severity: Any) -> None:
    task = _legacy("R-E1-unknown-dependency")
    reference = json.loads((task.path / "reference" / "known_defects.json").read_text("utf-8"))
    defect = reference["defects"][0]
    line = anchor_line(change_of(task)[2][defect["file"]], defect["anchor"])
    finding = {
        "severity": severity,
        "file": defect["file"],
        "line": line,
        "title": "t",
        "explanation": "e",
    }
    scored = score_reviewer(task, json.dumps(_answer([finding])))
    assert scored["structural_ok"] is False


def test_both_content_rejections_veto_a_keyword_hit() -> None:
    from aidobench import aggregate

    objective = score_reviewer(NEGATIVE, json.dumps(_answer([])))
    objective = {**objective, "score": 100, "passed": True, "structural_ok": True}
    run = {"role": "reviewer", "objective": objective, "claude": 40, "codex": 40}
    assert not aggregate.combine_run(run)["success"]
    assert aggregate.combine_run({**run, "claude": 80, "codex": 75})["success"]
