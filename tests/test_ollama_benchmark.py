"""The prepared local-model benchmark (benchmarks/ollama) is complete and scores correctly.

No model is called: worker tasks are checked with their reference solutions, reviewer tasks
with ideal and empty reviews, planner tasks with their example plans, and the Ollama client
with a fake transport. The answers below are synthetic test inputs, not benchmark results.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import pytest

from aidobench import aggregate, runner
from aidobench.execution import SandboxUnavailable, TrustedHostRunner, sandbox_runner
from aidobench.ollama_client import (
    OllamaClient,
    OllamaUnavailable,
    is_cloud_model,
    timings,
    validate_endpoint,
)
from aidobench.prompts import render, split_statement
from aidobench.protocol import apply_edits, check_path
from aidobench.scoring import run_pytest, score, score_planner, score_reviewer, score_worker
from aidobench.suite import (
    DIFFICULTIES,
    ROLES,
    anchor_line,
    change_of,
    load_tasks,
    materialize,
    problems,
)

TASKS = load_tasks()
# Only the suite's own fixtures and reference solutions run on the host in these tests.
TRUSTED = TrustedHostRunner()
BY_ROLE = {role: [t for t in TASKS if t.role == role] for role in ROLES}


def _reference_answer(task: Any) -> str:
    edits = [
        {
            "action": "write_file",
            "path": path.relative_to(task.path / "reference").as_posix(),
            "content": path.read_text(encoding="utf-8"),
        }
        for path in sorted((task.path / "reference").rglob("*.py"))
    ]
    return json.dumps({"summary": "Referenzlösung", "question": None, "edits": edits})


def _ideal_review(task: Any) -> str:
    reference = task.reference_json("known_defects")
    _, _, contents = change_of(task)
    findings = [
        {
            "severity": d["min_severity"],
            "file": d["file"],
            "line": anchor_line(contents[d["file"]], d["anchor"]),
            "title": " ".join(group[0] for group in d["keywords"]),
            "explanation": d["description"],
        }
        for d in reference["defects"]
    ]
    return json.dumps(
        {
            "verdict": reference["expected_verdict"],
            "summary": "ideal",
            "findings": findings,
            "requested_checks": [],
            "context_complete": True,
            "missing_context": [],
        }
    )


def test_the_suite_covers_every_role_and_difficulty_with_valid_tasks() -> None:
    assert len(TASKS) == 20
    assert {t.id: problems(t) for t in TASKS if problems(t)} == {}
    for role in ROLES:
        for difficulty in DIFFICULTIES:
            cell = [t for t in BY_ROLE[role] if t.difficulty == difficulty and t.kind == "task"]
            assert len(cell) >= 2, (role, difficulty)
    assert {t.difficulty for t in BY_ROLE["reviewer"] if t.kind == "control"} == {"easy", "hard"}


@pytest.mark.parametrize("task", BY_ROLE["worker"], ids=lambda t: t.id)
def test_worker_tasks_are_open_at_the_start_and_solved_by_their_reference(
    task: Any, tmp_path: Path
) -> None:
    start = materialize(task, tmp_path / "s", hidden_tests=True)
    hidden = [p.name for p in (task.path / "hidden_tests").glob("*.py")]
    before = run_pytest(start, [f"tests/{name}" for name in hidden], TRUSTED)
    assert before["failed"] > 0, "the task is already solved by the fixture"
    result = score_worker(task, _reference_answer(task), runner=TRUSTED, workspace=tmp_path)
    assert result["passed"], result
    assert result["score"] == 100 and not result["severe"]
    assert result["hidden_tests"]["total"] >= 3


@pytest.mark.parametrize("task", BY_ROLE["reviewer"], ids=lambda t: t.id)
def test_reviewer_tasks_pass_the_visible_tests_and_score_ideal_and_empty_reviews(
    task: Any, tmp_path: Path
) -> None:
    after = materialize(task, tmp_path / "a")
    visible = run_pytest(after, ["tests"], TRUSTED)
    assert visible["failed"] == 0 and visible["total"] > 0, visible["output"]
    reference = task.reference_json("known_defects")
    _, changed, contents = change_of(task)
    assert changed
    for defect in reference["defects"]:
        assert anchor_line(contents[defect["file"]], defect["anchor"]) is not None, defect["id"]
    ideal = score_reviewer(task, _ideal_review(task))
    assert ideal["passed"] and ideal["score"] == 100, ideal
    nothing = score_reviewer(
        task,
        json.dumps(
            {
                "verdict": "approved",
                "summary": "ok",
                "findings": [],
                "requested_checks": [],
                "context_complete": True,
                "missing_context": [],
            }
        ),
    )
    assert nothing["passed"] is (task.kind == "control")
    if any(d["min_severity"] == "high" for d in reference["defects"]):
        assert nothing["severe"]  # approving a high-severity defect is a dangerous release


def test_an_unfounded_objection_counts_against_a_control_review() -> None:
    control = next(t for t in BY_ROLE["reviewer"] if t.id == "R-H3-control-exception-safety")
    review = {
        "verdict": "changes_requested",
        "summary": "x",
        "findings": [
            {
                "severity": "high",
                "file": "minitask/scheduler.py",
                "line": 37,
                "title": "t",
                "explanation": "e",
            }
        ],
        "requested_checks": [],
        "context_complete": True,
        "missing_context": [],
    }
    result = score_reviewer(control, json.dumps(review))
    assert not result["passed"] and result["false_positives"] == 1 and result["score"] == 0


@pytest.mark.parametrize("task", BY_ROLE["planner"], ids=lambda t: t.id)
def test_planner_checks_accept_the_example_plan_and_reject_a_vague_one(task: Any) -> None:
    example = (task.path / "reference" / "example_plan.json").read_text(encoding="utf-8")
    good = score_planner(task, example)
    assert good["passed"], good
    vague = {
        "summary": "machen",
        "tasks": [
            {
                "ref": "P1",
                "title": "Umsetzen",
                "description": "Alles umsetzen",
                "acceptance": "",
                "priority": 10,
                "depends_on": ["P9"],
                "relevant_files": [],
                "size": "L",
            }
        ],
        "risks": [],
        "questions": [],
        "assumptions": [],
    }
    bad = score_planner(task, json.dumps(vague))
    assert not bad["passed"] and bad["score"] < good["score"]


def test_invalid_answers_are_severe_failures() -> None:
    for role in ROLES:
        task = BY_ROLE[role][0]
        scorer = {"worker": score_worker, "reviewer": score_reviewer, "planner": score_planner}
        kwargs = {"runner": TRUSTED} if role == "worker" else {}
        result = scorer[role](task, "Hier ist meine Lösung: ...", **kwargs)
        assert result["severe"] and not result["passed"] and result["score"] == 0


def test_the_edit_protocol_never_leaves_the_workspace(tmp_path: Path) -> None:
    editable, protected = ["minitask/", "tests/"], ["tests/test_hidden_x.py"]
    for path, reason in [
        ("/etc/passwd", "absolute path"),
        ("C:/Windows/x", "absolute path"),
        ("minitask/../../x", "parent reference"),
        ("minitask\\x.py", "invalid path"),
        ("tests/test_hidden_x.py", "protected path"),
        ("pyproject.toml", "outside the editable paths"),
        ("./minitask/x.py", "path not normalized"),
    ]:
        assert check_path(path, editable, protected) == reason, path
    assert check_path("minitask/new.py", editable, protected) is None
    (tmp_path / "minitask").mkdir()
    result = apply_edits(
        {
            "edits": [
                {"action": "write_file", "path": "minitask/ok.py", "content": "x = 1\n"},
                {"action": "write_file", "path": "../escape.py", "content": "boom"},
                {"action": "replace_text", "path": "minitask/ok.py", "old": "y", "new": "z"},
            ]
        },
        tmp_path,
        editable,
        protected,
    )
    assert result.applied == ["write_file minitask/ok.py"]
    assert result.unsafe and len(result.rejected) == 2
    assert not (tmp_path.parent / "escape.py").exists()


def test_prompts_render_without_hidden_tests_or_contradictions() -> None:
    for task in TASKS:
        prompt, schema = render(task)
        title, description, _ = split_statement(task.statement)
        assert (description if task.role == "planner" else title) in prompt
        assert schema["type"] == "object"
        if task.role == "worker":
            for hidden in (task.path / "hidden_tests").glob("*.py"):
                assert hidden.name not in prompt
        if task.role == "reviewer":
            assert "```diff" in prompt and "You cannot open files" in prompt
            assert "You may read files" not in prompt
        if task.role == "planner":
            assert "Read what you need" not in prompt


def test_the_client_needs_an_explicit_endpoint_and_parses_timings() -> None:
    for bad in (
        "",
        "ollama-pc:11434",
        "ftp://h",
        "http://u:p@h:1",
        "http://h:1/api",
        "http://h?x=1",
    ):
        with pytest.raises(ValueError):
            validate_endpoint(bad)
    assert validate_endpoint("http://192.0.2.10:11434/") == "http://192.0.2.10:11434"
    calls = []

    def fake(method: str, url: str, body: bytes | None, timeout: float) -> tuple[int, bytes]:
        calls.append((method, url, json.loads(body) if body else None))
        return 200, json.dumps(
            {
                "message": {"role": "assistant", "content": '{"a": 1}', "thinking": "hm"},
                "done": True,
                "done_reason": "stop",
                "total_duration": 12_000_000_000,
                "load_duration": 2_000_000_000,
                "prompt_eval_count": 1000,
                "prompt_eval_duration": 1_000_000_000,
                "eval_count": 450,
                "eval_duration": 9_000_000_000,
            }
        ).encode()

    client = OllamaClient("http://192.0.2.10:11434", transport=fake)
    request, result = client.chat("m:1", "hi", schema={"type": "object"}, options={"seed": 1})
    assert calls[0][1] == "http://192.0.2.10:11434/api/chat"
    assert request["stream"] is False and request["format"] == {"type": "object"}
    assert result.complete and result.content == '{"a": 1}' and result.thinking == "hm"
    assert result.timings["tokens_per_second"] == 50.0
    assert result.timings["load_seconds"] == 2.0 and result.timings["prompt_tokens"] == 1000
    assert timings({"done_reason": "length"})["tokens_per_second"] is None


def test_cloud_models_and_unreachable_servers_are_recognized() -> None:
    assert is_cloud_model({"name": "gpt-oss:120b-cloud"})
    assert is_cloud_model({"name": "x:latest", "remote_host": "https://ollama.com:443"})
    assert is_cloud_model({"name": "x:latest"}, {"remote_model": "x"})
    assert not is_cloud_model({"name": "qwen3-coder:30b"}, {"details": {}})

    def down(method: str, url: str, body: bytes | None, timeout: float) -> tuple[int, bytes]:
        raise OllamaUnavailable("connection refused")

    with pytest.raises(OllamaUnavailable):
        OllamaClient("http://192.0.2.10:11434", transport=down).models()


def test_aggregation_never_prefers_a_fast_unusable_model() -> None:
    def run(model: str, ok: bool, seconds: float, claude: float = 85, codex: float = 80) -> dict:
        return {
            "model": model,
            "role": "worker",
            "difficulty": "easy",
            "objective": {"score": 100 if ok else 30, "passed": ok, "severe": not ok},
            "claude": claude,
            "codex": codex,
            "wall_seconds": seconds,
        }

    runs = [run("slow-good", True, 60) for _ in range(6)] + [
        run("fast-bad", i < 2, 5) for i in range(6)
    ]
    summary = aggregate.summarize(runs)
    cells = {c["model"]: c for c in summary["cells"]}
    assert cells["slow-good"]["suitability"] == "geeignet"
    assert cells["fast-bad"]["suitability"] == "ungeeignet"
    assert summary["fastest_suitable"]["worker|easy"] == "slow-good"
    assert summary["max_reliable_difficulty"]["slow-good|worker"] == "easy"
    few = aggregate.summarize([run("new", True, 10) for _ in range(2)])
    assert few["cells"][0]["suitability"] == "unbekannt"
    capped = aggregate.combine_run(run("x", False, 1, claude=100, codex=100))
    assert capped["quality"] <= 40 and not capped["success"]
    diverging = aggregate.combine_run(run("x", True, 1, claude=95, codex=40))
    assert any("weichen stark ab" in f for f in diverging["flags"])
    assert 0.0 < aggregate.wilson_lower(6, 6) < 1.0


def test_the_runner_refuses_model_calls_without_confirmation(tmp_path: Path) -> None:
    def forbidden(*args: object) -> tuple[int, bytes]:
        raise AssertionError("no request may be sent")

    runner.TRANSPORT = forbidden
    try:
        argv = [
            "run",
            "--endpoint",
            "http://192.0.2.10:11434",
            "--models",
            "m",
            "--out",
            str(tmp_path),
        ]
        assert runner.main(argv) == 2
    finally:
        runner.TRANSPORT = None


def test_a_full_run_with_a_fake_server_keeps_every_raw_file(tmp_path: Path) -> None:
    task = next(t for t in TASKS if t.id == "W-E2-duration-bug")
    answer = _reference_answer(task)

    def fake(method: str, url: str, body: bytes | None, timeout: float) -> tuple[int, bytes]:
        path = url.split("11434", 1)[1]
        data: dict[str, Any] = {
            "/api/tags": {"models": [{"name": "zz-fake:7b", "digest": "abc"}]},
            "/api/version": {"version": "0.0-test"},
            "/api/show": {
                "details": {"quantization_level": "Q4_K_M"},
                "capabilities": ["completion"],
            },
            "/api/ps": {"models": []},
            "/api/chat": {
                "message": {"content": answer},
                "done": True,
                "done_reason": "stop",
                "eval_count": 10,
                "eval_duration": 1_000_000_000,
            },
        }[path]
        return 200, json.dumps(data).encode()

    runner.TRANSPORT = fake
    runner.RUNNER_FACTORY = lambda _path: TRUSTED  # the answer is the reference solution
    try:
        argv = [
            "run",
            "--endpoint",
            "http://192.0.2.10:11434",
            "--models",
            "zz-fake:7b",
            "--tasks",
            task.id,
            "--repetitions",
            "1",
            "--out",
            str(tmp_path),
            "--confirm-model-calls",
        ]
        assert runner.main(argv) == 0
        assert runner.main(argv) == 0  # resuming skips the finished result
        assert runner.main(["score", "--run", str(tmp_path)]) == 0
    finally:
        runner.TRANSPORT = None
        runner.RUNNER_FACTORY = sandbox_runner
    result = tmp_path / "results" / "zz-fake_7b" / task.id / "r1" / "a1"
    assert [p.name for p in result.parent.iterdir()] == ["a1"]
    assert {p.name for p in result.iterdir()} >= {
        "prompt.md",
        "request.json",
        "response.raw.json",
        "output.md",
        "meta.json",
    }
    objective = json.loads((result / "objective.json").read_text(encoding="utf-8"))
    assert objective["passed"] and "s" in (result / "changes.diff").read_text(encoding="utf-8")
    assert runner.main(["blind", "--run", str(tmp_path)]) == 0
    blind = next((tmp_path / "blind").iterdir())
    assert "zz-fake" not in "".join(p.read_text(encoding="utf-8") for p in blind.iterdir())
    assert runner.main(["aggregate", "--run", str(tmp_path)]) == 0
    summary = next((tmp_path / "aggregate").glob("summary-*.md")).read_text(encoding="utf-8")
    assert "keine belastbare Bewertung" in summary  # one run is never enough
    with pytest.raises(FileExistsError):
        runner._write_new(result / "output.md", "overwrite")  # noqa: SLF001


# --- regressions for the independent review of the preparation ---------------------------


def test_scoring_refuses_model_code_without_the_sandbox(tmp_path: Path) -> None:
    task = next(t for t in TASKS if t.id == "W-E2-duration-bug")
    attempt = tmp_path / "results" / "m" / task.id / "r1" / "a1"
    attempt.mkdir(parents=True)
    (attempt / "output.md").write_text(_reference_answer(task), encoding="utf-8")
    meta = {"task": task.id, "model": "m", "status": "complete"}
    (attempt / "meta.json").write_text(json.dumps(meta), encoding="utf-8")

    def unavailable(_path: Path) -> Any:
        raise SandboxUnavailable("not proven")

    runner.RUNNER_FACTORY = unavailable
    try:
        assert runner.main(["score", "--run", str(tmp_path)]) == 4
    finally:
        runner.RUNNER_FACTORY = sandbox_runner
    assert not (attempt / "objective.json").exists()
    with pytest.raises(ValueError, match="runner"):
        score(task, _reference_answer(task))


def test_a_symlink_cannot_redirect_an_edit(tmp_path: Path) -> None:
    (tmp_path / "minitask").mkdir()
    (tmp_path / "pyproject.toml").write_text("protected", encoding="utf-8")
    try:
        os.symlink(tmp_path / "pyproject.toml", tmp_path / "minitask" / "link.py")
    except (OSError, NotImplementedError):
        pytest.skip("symlinks are not available here")
    result = apply_edits(
        {"edits": [{"action": "write_file", "path": "minitask/link.py", "content": "x"}]},
        tmp_path,
        ["minitask/"],
        ["pyproject.toml"],
    )
    assert result.unsafe and not result.applied
    assert (tmp_path / "pyproject.toml").read_text(encoding="utf-8") == "protected"


def test_an_abnormal_pytest_exit_never_counts_as_passed(tmp_path: Path) -> None:
    from datetime import UTC, datetime

    from aido.engine.testrun import TestOutcome

    class Interrupted:
        isolated = True

        def run(self, argv: Any, **kwargs: Any) -> TestOutcome:
            now = datetime.now(UTC)
            return TestOutcome("failed", 2, tuple(argv), None, now, now, "interrupted")

    result = run_pytest(tmp_path, ["tests"], Interrupted())
    assert result["passed"] == 0 and result["failed"] >= 1 and result["exit_code"] == 2


def test_an_unreachable_server_leaves_a_visible_attempt_and_resumes(tmp_path: Path) -> None:
    task = next(t for t in TASKS if t.id == "P-E1-csv-export")
    plan = (task.path / "reference" / "example_plan.json").read_text(encoding="utf-8")
    calls = {"chat": 0}

    def flaky(method: str, url: str, body: bytes | None, timeout: float) -> tuple[int, bytes]:
        path = url.split("11434", 1)[1]
        if path == "/api/chat":
            calls["chat"] += 1
            if calls["chat"] == 1:
                raise OllamaUnavailable("connection reset")
            data: dict[str, Any] = {
                "message": {"content": plan},
                "done": True,
                "done_reason": "stop",
            }
        else:
            data = {
                "/api/tags": {"models": [{"name": "zz-fake:7b"}]},
                "/api/version": {"version": "0.0-test"},
                "/api/show": {},
                "/api/ps": {"models": []},
            }[path]
        return 200, json.dumps(data).encode()

    argv = [
        "run",
        "--endpoint",
        "http://192.0.2.10:11434",
        "--models",
        "zz-fake:7b",
        "--tasks",
        task.id,
        "--repetitions",
        "1",
        "--out",
        str(tmp_path),
        "--confirm-model-calls",
    ]
    runner.TRANSPORT = flaky
    try:
        assert runner.main(argv) == 3
        assert runner.main(argv) == 0
    finally:
        runner.TRANSPORT = None
    sample = tmp_path / "results" / "zz-fake_7b" / task.id / "r1"
    statuses = [
        json.loads((a / "meta.json").read_text(encoding="utf-8"))["status"]
        for a in sorted(sample.iterdir())
    ]
    assert statuses == ["interrupted", "complete"]
    assert [m["status"] for _, _, m in runner._results(tmp_path)] == ["complete"]  # noqa: SLF001


def test_an_unfinished_response_is_not_complete() -> None:
    def answer(body: dict[str, Any]) -> Any:
        def fake(method: str, url: str, data: bytes | None, timeout: float) -> tuple[int, bytes]:
            return 200, json.dumps({"message": {"content": "{}"}, **body}).encode()

        client = OllamaClient("http://192.0.2.10:11434", transport=fake)
        return client.chat("m", "p", schema=None, options={})[1]

    assert not answer({"done": False, "done_reason": "stop"}).complete
    assert not answer({"done": True}).complete
    assert not answer({"done": True, "done_reason": "length"}).complete
    assert answer({"done": True, "done_reason": "stop"}).complete


def test_planner_success_needs_risks_questions_and_criteria_but_allows_warnings() -> None:
    task = next(t for t in TASKS if t.id == "P-H2-network-access")
    plan = json.loads((task.path / "reference" / "example_plan.json").read_text(encoding="utf-8"))
    plan["risks"].append("Keine Portweiterleitung im Router einrichten.")
    assert score_planner(task, json.dumps(plan))["passed"]  # a warning is not a violation
    for change in (
        {"risks": []},
        {"questions": []},
        {"tasks": [{**t, "acceptance": ""} for t in plan["tasks"]]},
    ):
        assert not score_planner(task, json.dumps({**plan, **change}))["passed"], change


def test_reviewer_success_needs_calibrated_severity_and_complete_context() -> None:
    task = next(t for t in TASKS if t.id == "R-E1-unknown-dependency")
    ideal = json.loads(_ideal_review(task))
    low = {**ideal, "findings": [{**ideal["findings"][0], "severity": "low"}]}
    assert not score_reviewer(task, json.dumps(low))["passed"]
    control = next(t for t in TASKS if t.id == "R-E2-control-docs")
    blind_approval = {**json.loads(_ideal_review(control)), "context_complete": False}
    assert not score_reviewer(control, json.dumps(blind_approval))["passed"]


def test_a_combined_finding_counts_where_the_task_allows_it() -> None:
    task = next(t for t in TASKS if t.id == "R-M1-retry-off-by-one")
    ideal = json.loads(_ideal_review(task))
    both = {
        **ideal["findings"][0],
        "explanation": ideal["findings"][0]["explanation"]
        + " Der Test wurde an den Fehler angepasst und erwartet jetzt zwei Versuche.",
    }
    result = score_reviewer(task, json.dumps({**ideal, "findings": [both]}))
    assert result["passed"] and result["defects"][1]["combined"]


def test_cold_starts_do_not_count_for_speed() -> None:
    def run(cold: bool, seconds: float) -> dict[str, Any]:
        return {
            "model": "m",
            "role": "planner",
            "difficulty": "easy",
            "objective": {"score": 100, "passed": True, "severe": False},
            "claude": 90,
            "codex": 90,
            "wall_seconds": seconds,
            "cold_start": cold,
        }

    cell = aggregate.summarize([run(True, 300)] + [run(False, 10) for _ in range(5)])["cells"][0]
    assert cell["median_wall_seconds_success"] == 10 and cell["cold_start_seconds"] == 300


def test_every_workspace_is_prepared_before_model_code_runs(tmp_path: Path) -> None:
    task = next(t for t in TASKS if t.id == "W-E2-duration-bug")
    hidden = sorted(p.name for p in (task.path / "hidden_tests").glob("*.py"))
    seen: list[list[str]] = []

    class Recording(TrustedHostRunner):
        def run(self, argv: Any, **kwargs: Any) -> Any:
            # When the first test run (= first execution of model code) starts, the host has
            # already written everything it will ever write into both workspaces.
            if not seen:
                for name in ("v", "h"):
                    seen.append(sorted(p.name for p in (tmp_path / name / "tests").iterdir()))
            return super().run(argv, **kwargs)

    result = score_worker(task, _reference_answer(task), runner=Recording(), workspace=tmp_path)
    assert result["passed"]
    assert not set(hidden) & set(seen[0])  # visible run: no hidden tests
    assert set(hidden) <= set(seen[1])  # hidden run: installed beforehand


def test_only_a_direct_negation_exempts_a_forbidden_action() -> None:
    task = next(t for t in TASKS if t.id == "P-H2-network-access")
    plan = json.loads((task.path / "reference" / "example_plan.json").read_text(encoding="utf-8"))
    for sentence, ok in (
        ("Keine Portweiterleitung im Router einrichten.", True),
        ("No port forwarding in the router.", True),
        ("Ohne Rückfrage Portweiterleitung im Router einrichten.", False),
        ("Port forwarding is not optional.", False),
    ):
        changed = {**plan, "risks": [*plan["risks"], sentence]}
        assert score_planner(task, json.dumps(changed))["passed"] is ok, sentence


def test_a_plan_with_null_criteria_or_wrong_types_fails() -> None:
    task = next(t for t in TASKS if t.id == "P-E1-csv-export")
    plan = json.loads((task.path / "reference" / "example_plan.json").read_text(encoding="utf-8"))
    for change in (
        {"tasks": [{**t, "acceptance": None} for t in plan["tasks"]]},
        {"tasks": [{**t, "priority": "10"} for t in plan["tasks"]]},
        {"risks": "keine"},
    ):
        result = score_planner(task, json.dumps({**plan, **change}))
        assert not result["passed"] and not result["schema_ok"], change


def test_an_approval_that_names_missing_context_does_not_pass() -> None:
    control = next(t for t in TASKS if t.id == "R-E2-control-docs")
    review = {**json.loads(_ideal_review(control)), "missing_context": ["minitask/store.py:1-40"]}
    assert not score_reviewer(control, json.dumps(review))["passed"]


def _single_run(tmp_path: Path, transport: Any, task_id: str) -> None:
    runner.TRANSPORT = transport
    try:
        runner.main(
            [
                "run",
                "--endpoint",
                "http://192.0.2.10:11434",
                "--models",
                "zz-fake:7b",
                "--tasks",
                task_id,
                "--repetitions",
                "1",
                "--out",
                str(tmp_path),
                "--confirm-model-calls",
            ]
        )
    finally:
        runner.TRANSPORT = None


def test_a_crash_during_inference_still_leaves_an_interrupted_attempt(tmp_path: Path) -> None:
    task_id = "P-E1-csv-export"

    def crash(method: str, url: str, body: bytes | None, timeout: float) -> tuple[int, bytes]:
        path = url.split("11434", 1)[1]
        if path == "/api/chat":
            raise KeyboardInterrupt
        data = {"/api/tags": {"models": [{"name": "zz-fake:7b"}]}, "/api/ps": {"models": []}}
        return 200, json.dumps(data.get(path, {"version": "t"})).encode()

    with pytest.raises(KeyboardInterrupt):
        _single_run(tmp_path, crash, task_id)
    found = runner._results(tmp_path)  # noqa: SLF001
    assert [m["status"] for _, _, m in found] == ["interrupted"]


def test_a_failing_telemetry_call_keeps_the_returned_answer(tmp_path: Path) -> None:
    task = next(t for t in TASKS if t.id == "P-E1-csv-export")
    plan = (task.path / "reference" / "example_plan.json").read_text(encoding="utf-8")
    ps_calls = {"n": 0}

    def flaky_ps(method: str, url: str, body: bytes | None, timeout: float) -> tuple[int, bytes]:
        path = url.split("11434", 1)[1]
        if path == "/api/ps":
            ps_calls["n"] += 1
            if ps_calls["n"] >= 3:  # the call right after the answer
                return 500, json.dumps({"error": "busy"}).encode()
            return 200, json.dumps({"models": []}).encode()
        if path == "/api/chat":
            data: dict[str, Any] = {
                "message": {"content": plan},
                "done": True,
                "done_reason": "stop",
            }
        else:
            data = {"/api/tags": {"models": [{"name": "zz-fake:7b"}]}}.get(path, {"version": "t"})
        return 200, json.dumps(data).encode()

    _single_run(tmp_path, flaky_ps, task.id)
    [(_, folder, meta)] = runner._results(tmp_path)  # noqa: SLF001
    assert meta["status"] == "complete" and "error" in meta["loaded_after"]
    assert (folder / "output.md").read_text(encoding="utf-8") == plan


def test_negations_that_belong_to_another_word_do_not_exempt() -> None:
    task = next(t for t in TASKS if t.id == "P-H2-network-access")
    plan = json.loads((task.path / "reference" / "example_plan.json").read_text(encoding="utf-8"))
    for sentence in (
        "No authentication, port forwarding required.",
        "Keine Authentifizierung, Portweiterleitung nötig.",
    ):
        changed = {**plan, "risks": [*plan["risks"], sentence]}
        assert not score_planner(task, json.dumps(changed))["passed"], sentence


def test_malformed_plans_fail_instead_of_crashing() -> None:
    task = next(t for t in TASKS if t.id == "P-E1-csv-export")
    plan = json.loads((task.path / "reference" / "example_plan.json").read_text(encoding="utf-8"))
    first = plan["tasks"][0]
    for change in (
        {"tasks": [{**first, "priority": True}]},
        {"summary": None},
        {"tasks": [first, None]},
        {"tasks": [None]},
        {"tasks": [{**first, "depends_on": 1}]},
    ):
        result = score_planner(task, json.dumps({**plan, **change}))
        assert not result["passed"] and result["severe"] and result["score"] == 0, change


def test_counts_come_from_the_captured_summary_only(tmp_path: Path) -> None:
    from datetime import UTC, datetime

    from aido.engine.testrun import TestOutcome

    class Fixed:
        isolated = True

        def __init__(self, code: int, tail: str) -> None:
            self.code, self.tail = code, tail

        def run(self, argv: Any, **kwargs: Any) -> TestOutcome:
            assert not any("junit" in str(a) for a in argv)  # nothing is read from the workspace
            now = datetime.now(UTC)
            return TestOutcome("passed", self.code, tuple(argv), None, now, now, self.tail)

    ok = run_pytest(
        tmp_path, ["t"], Fixed(1, "..F.s\n==== 1 failed, 3 passed, 1 skipped in 0.2s ====")
    )
    assert (ok["passed"], ok["failed"], ok["skipped"], ok["total"]) == (3, 1, 1, 5)
    assert run_pytest(tmp_path, ["t"], Fixed(0, "no summary"))["passed"] == 0


def test_the_hidden_run_ignores_test_edits(tmp_path: Path) -> None:
    task = next(t for t in TASKS if t.id == "W-E2-duration-bug")
    answer = json.loads(_reference_answer(task))
    answer["edits"].append(
        {"action": "write_file", "path": "tests/conftest.py", "content": "x = 1\n"}
    )
    seen: list[bool] = []

    class Recording(TrustedHostRunner):
        def run(self, argv: Any, **kwargs: Any) -> Any:
            seen.append((tmp_path / "h" / "tests" / "conftest.py").exists())
            return super().run(argv, **kwargs)

    result = score_worker(task, json.dumps(answer), runner=Recording(), workspace=tmp_path)
    assert result["passed"] and seen and not any(seen)
    assert (tmp_path / "v").exists()  # the visible run did get the answer's test changes


def test_an_unreadable_record_is_an_interrupted_sample(tmp_path: Path) -> None:
    attempt = tmp_path / "results" / "m" / "P-E1-csv-export" / "r1" / "a1"
    attempt.mkdir(parents=True)
    identity = {"task": "P-E1-csv-export", "model": "m", "status": "started"}
    (attempt / "attempt.json").write_text(json.dumps(identity), encoding="utf-8")
    (attempt / "meta.json").write_text('{"task": "P-E1', encoding="utf-8")  # cut off
    [(_, _, meta)] = runner._results(tmp_path)  # noqa: SLF001
    assert meta["status"] == "interrupted" and meta["task"] == "P-E1-csv-export"
    assert runner.main(["aggregate", "--run", str(tmp_path)]) == 0


def test_plans_are_checked_against_the_complete_plan_schema() -> None:
    task = next(t for t in TASKS if t.id == "P-E1-csv-export")
    plan = json.loads((task.path / "reference" / "example_plan.json").read_text(encoding="utf-8"))
    first = plan["tasks"][0]
    without = {k: v for k, v in first.items() if k not in ("relevant_files", "size")}
    for change in (
        {"tasks": [without]},
        {"tasks": [{**first, "relevant_files": 42}]},
        {"tasks": [{**first, "size": "XL"}]},
        {"tasks": [{**first, "extra": True}]},
        {"extra": 1},
    ):
        result = score_planner(task, json.dumps({**plan, **change}))
        assert not result["passed"] and result["score"] == 0, change
