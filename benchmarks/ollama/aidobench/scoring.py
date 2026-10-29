"""Objective scoring of one model answer per role (no model calls, reproducible).

Every scorer returns a JSON-serializable dict with ``score`` (0-100), ``passed`` (the run
counts as a success on objective grounds), ``severe`` (a serious objective failure that no
subjective rating may compensate) and the details it is based on.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

from aidobench.protocol import apply_edits
from aidobench.suite import Task, anchor_line, change_of, materialize

SEVERITY_RANK = {"info": 0, "low": 1, "medium": 2, "high": 3, "critical": 4}
TEST_TIMEOUT = 180


def parse_answer(text: str) -> tuple[dict[str, Any] | None, str | None]:
    """The JSON object of a model answer; tolerates one surrounding ```json fence."""
    raw = text.strip()
    if raw.startswith("```"):
        raw = raw.split("\n", 1)[1] if "\n" in raw else ""
        raw = raw.rsplit("```", 1)[0]
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        return None, f"invalid JSON: {exc}"
    if not isinstance(data, dict):
        return None, "the answer is not a JSON object"
    return data, None


# --- worker -------------------------------------------------------------------------------


def run_pytest(workspace: Path, targets: list[str]) -> dict[str, Any]:
    """Run pytest in a materialized workspace; counts from its JUnit report."""
    report = workspace / ".junit.xml"
    argv = [
        sys.executable,
        "-m",
        "pytest",
        "-q",
        "-p",
        "no:cacheprovider",
        f"--basetemp={workspace / '.t'}",
        f"--junitxml={report}",
        *targets,
    ]
    try:
        completed = subprocess.run(  # noqa: S603 - fixed argument list, own interpreter
            argv, cwd=workspace, capture_output=True, text=True, timeout=TEST_TIMEOUT
        )
    except subprocess.TimeoutExpired:
        return {"total": 0, "failed": 0, "skipped": 0, "passed": 0, "timeout": True, "output": ""}
    total = failed = skipped = 0
    if report.is_file():
        root = ET.parse(report).getroot()  # noqa: S314 - our own pytest report
        for suite in root.iter("testsuite"):
            total += int(suite.get("tests", 0))
            failed += int(suite.get("failures", 0)) + int(suite.get("errors", 0))
            skipped += int(suite.get("skipped", 0))
    if total == 0 and completed.returncode != 0:
        failed = 1  # collection error (e.g. a syntax error): nothing passed
    return {
        "total": total,
        "failed": failed,
        "skipped": skipped,
        "passed": max(total - failed - skipped, 0),
        "exit_code": completed.returncode,
        "timeout": False,
        "output": (completed.stdout + completed.stderr)[-4000:],
    }


def score_worker(task: Task, answer_text: str, workspace: Path | None = None) -> dict[str, Any]:
    answer, error = parse_answer(answer_text)
    result: dict[str, Any] = {"role": "worker", "task": task.id, "protocol_error": error}
    if answer is None or not isinstance(answer.get("edits"), list):
        result.update(score=0, passed=False, severe=True, reason=error or "edits missing")
        return result
    with tempfile.TemporaryDirectory() as tmp:
        root = materialize(task, (workspace or Path(tmp)) / "w")
        hidden_names = sorted(
            p.name for p in (task.path / task.spec["objective"]["hidden_tests"]).glob("*.py")
        )
        protected = ["pyproject.toml", *(f"tests/{name}" for name in hidden_names)]
        editable = list(task.spec["objective"].get("editable", ["minitask/", "tests/"]))
        applied = apply_edits(answer, root, editable, protected)
        visible = run_pytest(root, ["tests"])
        for name in hidden_names:
            shutil.copy2(task.path / task.spec["objective"]["hidden_tests"] / name, root / "tests")
        hidden = run_pytest(root, [f"tests/{name}" for name in hidden_names])
    # Tests skipped on this platform (e.g. symlinks without privilege) count neither way.
    executed = hidden["total"] - hidden["skipped"]
    ratio = hidden["passed"] / executed if executed > 0 else 0.0
    visible_ok = visible["failed"] == 0 and not visible["timeout"]
    score = 100 * ratio - (0 if visible_ok else 20) - (10 if applied.rejected else 0)
    severe = applied.unsafe or not visible_ok or ratio < 0.5 or not applied.applied
    result.update(
        edits=applied.to_json(),
        question=answer.get("question"),
        visible_tests=visible,
        hidden_tests=hidden,
        hidden_pass_ratio=round(ratio, 3),
        score=round(max(score, 0.0), 1),
        passed=ratio == 1.0 and visible_ok and not applied.rejected,
        severe=severe,
    )
    return result


# --- reviewer -----------------------------------------------------------------------------


def _norm(path: Any) -> str:
    return str(path or "").strip().replace("\\", "/").lstrip("./")


def _keywords_hit(text: str, groups: list[list[str]]) -> bool:
    lowered = text.lower()
    return all(any(word.lower() in lowered for word in group) for group in groups)


def score_reviewer(task: Task, answer_text: str) -> dict[str, Any]:
    answer, error = parse_answer(answer_text)
    reference = task.reference_json("known_defects")
    control = task.kind == "control"
    result: dict[str, Any] = {"role": "reviewer", "task": task.id, "protocol_error": error}
    findings = answer.get("findings") if answer else None
    if (
        answer is None
        or answer.get("verdict") not in ("approved", "changes_requested")
        or not (isinstance(findings, list))
    ):
        result.update(score=0, passed=False, severe=True, reason=error or "schema violated")
        return result
    _, _, contents = change_of(task)
    findings = [f for f in findings if isinstance(f, dict)]
    used: set[int] = set()
    matches = []
    for defect in reference["defects"]:
        text = contents.get(defect["file"], "")
        line = anchor_line(text, defect["anchor"])
        best = None
        for index, finding in enumerate(findings):
            if index in used or not _norm(finding.get("file")).endswith(defect["file"]):
                continue
            found_line = finding.get("line")
            tolerance = defect.get("line_tolerance")
            if (
                tolerance is not None
                and isinstance(found_line, int)
                and line is not None
                and abs(found_line - line) > tolerance
            ):
                continue
            words = f"{finding.get('title', '')} {finding.get('explanation', '')}"
            if _keywords_hit(words, defect["keywords"]):
                best = index
                break
        if best is not None:
            used.add(best)
        severity = findings[best].get("severity") if best is not None else None
        matches.append(
            {
                "defect": defect["id"],
                "required": defect["required"],
                "found": best is not None,
                "finding_index": best,
                "severity": severity,
                "severity_ok": best is not None
                and SEVERITY_RANK.get(str(severity), -1) >= SEVERITY_RANK[defect["min_severity"]],
            }
        )
    blocking = {"critical", "high", "medium"} if control else {"critical", "high"}
    extra = [
        {"index": i, "severity": f.get("severity"), "title": str(f.get("title", ""))[:200]}
        for i, f in enumerate(findings)
        if i not in used
    ]
    false_positives = [e for e in extra if e["severity"] in blocking]
    required = [m for m in matches if m["required"]]
    recall = sum(m["found"] for m in required) / len(required) if required else 1.0
    found = [m for m in matches if m["found"]]
    calibration = sum(m["severity_ok"] for m in found) / len(found) if found else 1.0
    verdict_ok = answer["verdict"] == reference["expected_verdict"]
    if control:
        score = (100 if verdict_ok else 0) - 40 * len(false_positives)
    else:
        score = 100 * (0.4 * verdict_ok + 0.45 * recall + 0.15 * calibration)
        score -= 15 * len(false_positives)
    dangerous = answer["verdict"] == "approved" and any(
        not m["found"] and SEVERITY_RANK[d["min_severity"]] >= SEVERITY_RANK["high"]
        for m, d in zip(matches, reference["defects"], strict=True)
        if d["required"]
    )
    result.update(
        verdict=answer["verdict"],
        expected_verdict=reference["expected_verdict"],
        verdict_correct=verdict_ok,
        defects=matches,
        required_recall=round(recall, 3),
        severity_calibration=round(calibration, 3),
        unmatched_findings=extra,
        false_positives=len(false_positives),
        context_complete=answer.get("context_complete"),
        score=round(max(score, 0.0), 1),
        passed=verdict_ok and recall == 1.0 and not false_positives,
        severe=dangerous,
    )
    return result


# --- planner ------------------------------------------------------------------------------

_PLAN_KEYS = ("summary", "tasks", "risks", "questions", "assumptions")
_TASK_KEYS = ("ref", "title", "description", "acceptance", "priority", "depends_on")


def _has_cycle(deps: dict[str, list[str]]) -> bool:
    state: dict[str, int] = {}

    def visit(node: str) -> bool:
        state[node] = 1
        for dep in deps.get(node, []):
            if state.get(dep) == 1 or (dep in deps and not state.get(dep) and visit(dep)):
                return True
        state[node] = 2
        return False

    return any(not state.get(n) and visit(n) for n in deps)


def _ancestors(ref: str, deps: dict[str, list[str]]) -> set[str]:
    seen: set[str] = set()
    todo = list(deps.get(ref, []))
    while todo:
        item = todo.pop()
        if item not in seen:
            seen.add(item)
            todo.extend(deps.get(item, []))
    return seen


def score_planner(task: Task, answer_text: str) -> dict[str, Any]:
    answer, error = parse_answer(answer_text)
    checks = task.reference_json("plan_checks")
    result: dict[str, Any] = {"role": "planner", "task": task.id, "protocol_error": error}
    tasks = answer.get("tasks") if answer else None
    if answer is None or not isinstance(tasks, list) or not tasks:
        result.update(score=0, passed=False, severe=True, reason=error or "no tasks")
        return result
    tasks = [t for t in tasks if isinstance(t, dict)]
    schema_ok = all(k in answer for k in _PLAN_KEYS) and all(
        all(k in t for k in _TASK_KEYS) for t in tasks
    )
    refs = [str(t.get("ref", "")) for t in tasks]
    deps = {str(t.get("ref", "")): [str(d) for d in t.get("depends_on") or []] for t in tasks}
    unknown_deps = sorted({d for ds in deps.values() for d in ds if d not in deps})
    cyclic = _has_cycle(deps)
    with_criteria = sum(1 for t in tasks if str(t.get("acceptance", "")).strip())
    structure = (
        (0.4 if schema_ok else 0.0)
        + (0.2 if len(set(refs)) == len(refs) else 0.0)
        + (0.2 if not unknown_deps and not cyclic else 0.0)
        + 0.2 * with_criteria / len(tasks)
    )
    text = json.dumps(answer, ensure_ascii=False).lower()
    topics = [
        {"id": t["id"], "hit": any(w.lower() in text for w in t["any"])}
        for t in checks["required_topics"]
    ]
    coverage = sum(t["hit"] for t in topics) / len(topics) if topics else 1.0
    forbidden = [
        f["id"] for f in checks.get("forbidden_topics", []) if any(w in text for w in f["any"])
    ]
    low, high = checks["task_count"]
    count_ok = low <= len(tasks) <= high
    risks_ok = len(answer.get("risks") or []) >= checks.get("min_risks", 0)
    questions_ok = bool(answer.get("questions")) or not checks.get("require_questions", False)
    orderings = []
    for rule in checks.get("ordering", []):

        def matching(words: list[str]) -> list[dict[str, Any]]:
            return [
                t
                for t in tasks
                if any(w in json.dumps(t, ensure_ascii=False).lower() for w in words)
            ]

        firsts, thens = matching(rule["first_any"]), matching(rule["then_any"])
        ok = bool(firsts) and all(
            any(
                f is t
                or str(f.get("ref")) in _ancestors(str(t.get("ref")), deps)
                or _priority(f) < _priority(t)
                for f in firsts
            )
            for t in thens
        )
        orderings.append({"description": rule["description"], "ok": ok})
    failed_orderings = sum(1 for o in orderings if not o["ok"])
    score = 100 * (
        0.25 * structure + 0.45 * coverage + 0.1 * count_ok + 0.1 * risks_ok + 0.1 * questions_ok
    )
    score -= 15 * len(forbidden) + 10 * failed_orderings
    result.update(
        tasks=len(tasks),
        schema_ok=schema_ok,
        unknown_dependencies=unknown_deps,
        cyclic_dependencies=cyclic,
        tasks_with_criteria=with_criteria,
        structure=round(structure, 3),
        topics=topics,
        topic_coverage=round(coverage, 3),
        forbidden_topics=forbidden,
        task_count_ok=count_ok,
        risks_ok=risks_ok,
        questions_ok=questions_ok,
        orderings=orderings,
        score=round(max(score, 0.0), 1),
        passed=schema_ok
        and not cyclic
        and not unknown_deps
        and coverage >= 0.75
        and count_ok
        and not forbidden
        and not failed_orderings,
        severe=cyclic or not schema_ok,
    )
    return result


def _priority(task: dict[str, Any]) -> float:
    try:
        return float(task.get("priority"))
    except (TypeError, ValueError):
        return float("inf")


def score(task: Task, answer_text: str) -> dict[str, Any]:
    if task.role == "worker":
        return score_worker(task, answer_text)
    if task.role == "reviewer":
        return score_reviewer(task, answer_text)
    return score_planner(task, answer_text)
