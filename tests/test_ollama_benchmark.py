"""The prepared local-model benchmark (benchmarks/ollama) is complete and scores correctly.

No model is called: worker tasks are checked with their reference solutions, reviewer tasks
with ideal and empty reviews, planner tasks with their example plans, and the Ollama client
with a fake transport. The answers below are synthetic test inputs, not benchmark results.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from aidobench import aggregate, runner
from aidobench.ollama_client import (
    OllamaClient,
    OllamaUnavailable,
    is_cloud_model,
    timings,
    validate_endpoint,
)
from aidobench.prompts import render, split_statement
from aidobench.protocol import apply_edits, check_path
from aidobench.scoring import run_pytest, score_planner, score_reviewer, score_worker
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
    before = run_pytest(start, [f"tests/{name}" for name in hidden])
    assert before["failed"] > 0, "the task is already solved by the fixture"
    result = score_worker(task, _reference_answer(task), workspace=tmp_path)
    assert result["passed"], result
    assert result["score"] == 100 and not result["severe"]
    assert result["hidden_tests"]["total"] >= 3


@pytest.mark.parametrize("task", BY_ROLE["reviewer"], ids=lambda t: t.id)
def test_reviewer_tasks_pass_the_visible_tests_and_score_ideal_and_empty_reviews(
    task: Any, tmp_path: Path
) -> None:
    after = materialize(task, tmp_path / "a")
    visible = run_pytest(after, ["tests"])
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
        result = scorer[role](task, "Hier ist meine Lösung: ...")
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
                "done_reason": "stop",
                "eval_count": 10,
                "eval_duration": 1_000_000_000,
            },
        }[path]
        return 200, json.dumps(data).encode()

    runner.TRANSPORT = fake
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
    finally:
        runner.TRANSPORT = None
    result = tmp_path / "results" / "zz-fake_7b" / task.id / "r1"
    assert {p.name for p in result.iterdir()} >= {
        "prompt.md",
        "request.json",
        "response.raw.json",
        "output.md",
        "meta.json",
    }
    assert runner.main(["score", "--run", str(tmp_path)]) == 0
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
