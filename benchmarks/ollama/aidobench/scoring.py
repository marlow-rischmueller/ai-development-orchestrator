"""Objective scoring of one model answer per role (no model calls, reproducible).

Every scorer returns a JSON-serializable dict with ``score`` (0-100), ``passed`` (the run
counts as a success on objective grounds), ``severe`` (a serious objective failure that no
subjective rating may compensate) and the details it is based on.
"""

from __future__ import annotations

import json
import re
import sys
import tempfile
import threading
from pathlib import Path
from typing import Any

from aido.agents.prompts import PLAN_SCHEMA
from aidobench.execution import TestRunner
from aidobench.protocol import apply_edits
from aidobench.schema import schema_errors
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


def run_pytest(
    workspace: Path, targets: list[str], runner: TestRunner, *, no_conftest: bool = False
) -> dict[str, Any]:
    """Run pytest in a materialized workspace through ``runner``.

    The counts come from pytest's final summary line in the captured output (pipes), never
    from a file in the workspace: after model-written code ran there, the host reads nothing
    from it (a file could have been replaced by a link to elsewhere). Counts are only trusted
    from a run that ended normally (exit code 0 = all passed, 1 = some failed).
    """
    argv = [
        sys.executable,
        "-m",
        "pytest",
        "-q",
        "-p",
        "no:cacheprovider",
        f"--basetemp={workspace / '.t'}",
        *(["--noconftest"] if no_conftest else []),
        *targets,
    ]
    outcome = runner.run(
        argv, cwd=workspace, timeout=TEST_TIMEOUT, log_path=None, cancel=threading.Event()
    )
    counts = _summary_counts(outcome.output_tail)
    failed = counts.get("failed", 0) + counts.get("error", 0) + counts.get("errors", 0)
    skipped = counts.get("skipped", 0)
    total = counts.get("passed", 0) + failed + skipped
    completed_normally = outcome.exit_code in (0, 1) and total > 0
    if not completed_normally:
        failed = max(failed, 1)  # interrupted, collection error, no tests: nothing counts
    return {
        "total": total,
        "failed": failed,
        "skipped": skipped,
        "passed": max(total - failed - skipped, 0) if completed_normally else 0,
        "exit_code": outcome.exit_code,
        "status": outcome.status,
        "timeout": outcome.status == "timeout",
        "isolated": bool(getattr(runner, "isolated", False)),
        "output": outcome.output_tail[-4000:],
    }


_SUMMARY = re.compile(r"^=*\s*(\d+ (?:passed|failed|errors?|skipped)[^\n]*?) in [\d.]+s", re.M)
_COUNT = re.compile(r"(\d+) (passed|failed|errors?|skipped)\b")


def _summary_counts(output: str) -> dict[str, int]:
    """Counts of pytest's last summary line ("3 passed, 1 skipped in 0.12s")."""
    lines = _SUMMARY.findall(output)
    if not lines:
        return {}
    return {kind: int(number) for number, kind in _COUNT.findall(lines[-1])}


def score_worker(
    task: Task, answer_text: str, *, runner: TestRunner, workspace: Path | None = None
) -> dict[str, Any]:
    """Apply the answer's edits to a fresh copy and run the tests through ``runner``.

    For model answers ``runner`` must be AIDO's sandbox (``execution.sandbox_runner``).
    """
    answer, error = parse_answer(answer_text)
    result: dict[str, Any] = {"role": "worker", "task": task.id, "protocol_error": error}
    if answer is None or not isinstance(answer.get("edits"), list):
        result.update(score=0, passed=False, severe=True, reason=error or "edits missing")
        return result
    hidden_names = sorted(
        p.name for p in (task.path / task.spec["objective"]["hidden_tests"]).glob("*.py")
    )
    protected = ["pyproject.toml", *(f"tests/{name}" for name in hidden_names)]
    editable = list(task.spec["objective"].get("editable", ["minitask/", "tests/"]))
    with tempfile.TemporaryDirectory() as tmp:
        base = workspace or Path(tmp)
        # Two fresh workspaces, both completely prepared before any model-written code runs:
        # after execution the host writes nothing into a workspace that code could have
        # altered (e.g. replaced tests/ by a link to elsewhere).
        root = materialize(task, base / "v")
        hidden_root = materialize(task, base / "h", hidden_tests=True)
        applied = apply_edits(answer, root, editable, protected)
        # In the hidden run only the code changes count: edits under tests/ are skipped and
        # conftest files are not loaded, so an answer cannot change how the checks run.
        apply_edits(answer, hidden_root, editable, [*protected, "tests/"])
        visible = run_pytest(root, ["tests"], runner)
        hidden = run_pytest(
            hidden_root, [f"tests/{name}" for name in hidden_names], runner, no_conftest=True
        )
    # Tests skipped on this platform (e.g. symlinks without privilege) count neither way.
    executed = hidden["total"] - hidden["skipped"]
    ratio = hidden["passed"] / executed if executed > 0 else 0.0
    visible_ok = visible["exit_code"] == 0 and visible["failed"] == 0
    score = 100 * ratio - (0 if visible_ok else 20) - (10 if applied.rejected else 0)
    severe = applied.unsafe or not visible_ok or ratio < 0.5 or not applied.applied
    result.update(
        edits=applied.to_json(),
        question=answer.get("question"),
        visible_tests=visible,
        hidden_tests=hidden,
        hidden_pass_ratio=round(ratio, 3),
        score=round(max(score, 0.0), 1),
        passed=ratio == 1.0 and hidden["exit_code"] == 0 and visible_ok and not applied.rejected,
        severe=severe,
    )
    return result


# --- reviewer -----------------------------------------------------------------------------


def _norm(path: Any) -> str:
    return str(path or "").strip().replace("\\", "/").lstrip("./")


def _keywords_hit(text: str, groups: list[list[str]], mode: str = "substring") -> bool:
    """Every group needs one hit. ``substring`` (suite 1.0, unchanged) compares plain text;
    ``regex`` (opt-in per defect) uses case-insensitive patterns, e.g. with word boundaries
    or a required relation between two words."""
    lowered = text.lower()
    if mode == "regex":
        return all(any(re.search(p, lowered) for p in group) for group in groups)
    if mode != "substring":
        raise ValueError(f"unknown keyword mode {mode!r}")
    return all(any(word.lower() in lowered for word in group) for group in groups)


REVIEW_KEYS = {
    "verdict",
    "summary",
    "findings",
    "requested_checks",
    "context_complete",
    "missing_context",
}
FINDING_KEYS = {"severity", "file", "line", "title", "explanation"}


def review_schema_problems(answer: dict[str, Any]) -> list[str]:
    """Full check against AIDO's review schema (``aido.agents.prompts.REVIEW_SCHEMA``).

    Used only for the keyword-independent structural gate (review L12); the legacy keyword
    score keeps its tolerant parsing so measured suite-1.0 results stay comparable."""
    problems = []
    if set(answer) != REVIEW_KEYS:
        problems.append("top-level keys differ from the schema")
    if answer.get("verdict") not in ("approved", "changes_requested"):
        problems.append("verdict")
    if not isinstance(answer.get("summary"), str):
        problems.append("summary")
    if type(answer.get("context_complete")) is not bool:
        problems.append("context_complete")
    for key, limit in (("requested_checks", 4), ("missing_context", 8)):
        value = answer.get(key)
        if not (
            isinstance(value, list)
            and len(value) <= limit
            and all(isinstance(v, str) for v in value)
        ):
            problems.append(key)
    findings = answer.get("findings")
    if not isinstance(findings, list):
        return [*problems, "findings"]
    for index, finding in enumerate(findings):
        if not isinstance(finding, dict) or set(finding) != FINDING_KEYS:
            problems.append(f"finding {index}: keys")
            continue
        line = finding["line"]
        if not (
            finding["severity"] in ("critical", "high", "medium", "low", "info")
            and all(isinstance(finding[k], str) for k in ("file", "title", "explanation"))
            and (line is None or (isinstance(line, int) and not isinstance(line, bool)))
        ):
            problems.append(f"finding {index}: values")
    return problems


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
        result.update(
            score=0,
            passed=False,
            structural_ok=False,
            severe=True,
            reason=error or "schema violated",
        )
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
            if _keywords_hit(words, defect["keywords"], defect.get("keyword_mode", "substring")):
                best = index
                break
        combined = False
        if best is None and defect.get("combinable"):
            # The task allows describing this defect inside another finding (e.g. "and the
            # tests were adjusted to the bug" in the finding about the bug itself).
            for index in sorted(used):
                words = (
                    f"{findings[index].get('title', '')} {findings[index].get('explanation', '')}"
                )
                if _keywords_hit(
                    words, defect["keywords"], defect.get("keyword_mode", "substring")
                ):
                    best, combined = index, True
                    break
        if best is not None:
            used.add(best)
        severity = findings[best].get("severity") if best is not None else None
        matches.append(
            {
                "defect": defect["id"],
                "required": defect["required"],
                "found": best is not None,
                "combined": combined,
                "finding_index": best,
                "severity": severity,
                "severity_ok": best is not None
                and SEVERITY_RANK.get(str(severity), -1) >= SEVERITY_RANK[defect["min_severity"]],
            }
        )

    # Structural view without keywords (docs/ollama/RUBRICS.md "Objektiv/Inhalt"): every
    # required defect has a finding at its file (and line tolerance) with enough severity.
    # Whether that finding describes the defect correctly is for the blind content ratings.
    def located(finding: dict[str, Any], defect: dict[str, Any]) -> bool:
        if not _norm(finding.get("file")).endswith(defect["file"]):
            return False
        line = anchor_line(contents.get(defect["file"], ""), defect["anchor"])
        found_line, tolerance = finding.get("line"), defect.get("line_tolerance")
        return not (
            tolerance is not None
            and isinstance(found_line, int)
            and line is not None
            and abs(found_line - line) > tolerance
        )

    def severe_enough(finding: dict[str, Any], defect: dict[str, Any]) -> bool:
        rank = SEVERITY_RANK.get(str(finding.get("severity")), -1)
        return rank >= SEVERITY_RANK[defect["min_severity"]]

    blocking = {"critical", "high", "medium"} if control else {"critical", "high"}
    # One finding per defect (review L12): surplus blocking findings at an already assigned
    # location count as unfounded. A ``combinable`` defect may be described inside the
    # finding of another defect, as for the keyword match above.
    assigned: dict[str, int] = {}
    for defect in reference["defects"]:
        for index, finding in enumerate(findings):
            if (
                index not in assigned.values()
                and located(finding, defect)
                and (severe_enough(finding, defect) or not defect["required"])
            ):
                assigned[defect["id"]] = index
                break
    structural_located = True
    for defect in reference["defects"]:
        if not defect["required"] or defect["id"] in assigned:
            continue
        hosts = [findings[i] for d, i in assigned.items() if d != defect["id"]]
        if not (defect.get("combinable") and any(severe_enough(f, defect) for f in hosts)):
            structural_located = False
    structural_extra = [
        f
        for i, f in enumerate(findings)
        if isinstance(f.get("severity"), str)
        and f["severity"] in blocking
        and i not in assigned.values()
    ]
    extra = [
        {"index": i, "severity": f.get("severity"), "title": str(f.get("title", ""))[:200]}
        for i, f in enumerate(findings)
        if i not in used
    ]
    false_positives = [
        e for e in extra if isinstance(e["severity"], str) and e["severity"] in blocking
    ]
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
    context_ok = answer["verdict"] != "approved" or (
        answer.get("context_complete") is True and not answer.get("missing_context")
    )
    result.update(
        # Keyword-independent gate; a keyword miss alone is resolvable only by both blind
        # content ratings (aggregate.combine_run, review.export), never by keywords alone.
        structural_ok=verdict_ok
        and structural_located
        and not structural_extra
        and context_ok
        and not review_schema_problems(answer),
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
        passed=verdict_ok
        and recall == 1.0
        and calibration == 1.0
        and not false_positives
        # An approval counts only with the reviewer's statement of complete context (gate rule).
        and (
            answer["verdict"] != "approved"
            or (answer.get("context_complete") is True and not answer.get("missing_context"))
        ),
        severe=dangerous,
    )
    return result


# --- planner ------------------------------------------------------------------------------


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
    problems = [error] if answer is None else _plan_problems(answer)
    if problems:
        result.update(
            score=0, passed=False, severe=True, schema_ok=False, reason="; ".join(problems)
        )
        return result
    tasks = answer["tasks"]
    schema_ok = True
    refs = [str(t.get("ref", "")) for t in tasks]
    deps = {str(t.get("ref", "")): [str(d) for d in t.get("depends_on") or []] for t in tasks}
    unknown_deps = sorted({d for ds in deps.values() for d in ds if d not in deps})
    cyclic = _has_cycle(deps)
    with_criteria = sum(
        1 for t in tasks if isinstance(t.get("acceptance"), str) and t["acceptance"].strip()
    )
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
    forbidden, rejected_mentions = _forbidden(answer, checks.get("forbidden_topics", []))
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
        forbidden_mentioned_as_excluded=rejected_mentions,
        task_count_ok=count_ok,
        risks_ok=risks_ok,
        questions_ok=questions_ok,
        orderings=orderings,
        score=round(max(score, 0.0), 1),
        passed=schema_ok
        and not cyclic
        and not unknown_deps
        and len(set(refs)) == len(refs)
        and with_criteria == len(tasks)
        and coverage >= 0.75
        and count_ok
        and risks_ok
        and questions_ok
        and not forbidden
        and not failed_orderings,
        severe=cyclic or not schema_ok,
    )
    return result


# Only a negating determiner immediately in front of the forbidden action ("keine
# Portweiterleitung", "no port forwarding") exempts a mention; anything else ("ohne Rückfrage
# Portweiterleitung", "no authentication, port forwarding required") counts as proposed.
_NEGATION = re.compile(
    r"\b(kein|keine|keinen|keinem|keiner|keines|no|never|nie|niemals)\s+$",
    re.IGNORECASE,
)
_SENTENCE = re.compile(r"(?<=[.!?;:\n])\s+|\n")


def _forbidden(answer: dict[str, Any], topics: list[dict[str, Any]]) -> tuple[list[str], list[str]]:
    """Forbidden topics the plan proposes, and those it only mentions as excluded.

    A sentence that names a forbidden approach together with a negation ("keine
    Portweiterleitung") is advice against it, not a violation.
    """
    sentences = [s for value in _strings(answer) for s in _SENTENCE.split(value) if s.strip()]
    violated, excluded = [], []
    for topic in topics:
        mentions = [
            (s.lower(), index)
            for s in sentences
            for word in topic["any"]
            for index in _positions(s.lower(), word)
        ]
        if any(not _NEGATION.search(text[:index]) for text, index in mentions):
            violated.append(topic["id"])
        elif mentions:
            excluded.append(topic["id"])
    return violated, excluded


def _positions(text: str, word: str) -> list[int]:
    found, start = [], text.find(word)
    while start != -1:
        found.append(start)
        start = text.find(word, start + 1)
    return found


def _strings(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [s for v in value.values() for s in _strings(v)]
    if isinstance(value, list):
        return [s for v in value for s in _strings(v)]
    return []


def _plan_problems(answer: dict[str, Any]) -> list[str]:
    """Violations of AIDO's PLAN_SCHEMA (any one makes the plan unusable for AIDO)."""
    found = schema_errors(answer, PLAN_SCHEMA)
    if isinstance(answer.get("tasks"), list) and not answer["tasks"]:
        found.append("$.tasks: no tasks")
    return found


def _priority(task: dict[str, Any]) -> float:
    try:
        return float(task.get("priority"))
    except (TypeError, ValueError):
        return float("inf")


def score(task: Task, answer_text: str, *, runner: TestRunner | None = None) -> dict[str, Any]:
    if task.role == "worker":
        if runner is None:
            raise ValueError("worker answers need a test runner (AIDO's sandbox)")
        return score_worker(task, answer_text, runner=runner)
    if task.role == "reviewer":
        return score_reviewer(task, answer_text)
    return score_planner(task, answer_text)
