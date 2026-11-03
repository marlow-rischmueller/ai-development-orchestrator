"""Worker stage 2 (suite worker-v2): structure, references, variants and analysis.

Only the suite's own reference code runs (trusted host runner, minimal environment); no
model is called and no model answer is executed.
"""

from __future__ import annotations

import json
from collections import Counter

import pytest

from aidobench import workerv2
from aidobench.execution import TrustedHostRunner
from aidobench.scoring import score_worker
from aidobench.suite import load_tasks, suite_digest

TASKS = {t.id: t for t in workerv2.load()}
MODELS = ["qwen3-coder:30b", "qwen3.8:27b"]


def test_the_suite_is_complete_and_valid() -> None:
    assert len(TASKS) == 18
    assert workerv2.validate() == []
    counts = Counter(t.difficulty for t in TASKS.values())
    assert counts == {"easy": 6, "medium": 6, "hard": 6}
    pairs = workerv2.families(TASKS.values())
    assert len(pairs) == 9 and all(len(group) == 2 for group in pairs.values())
    assert workerv2.manifest()["suite_version"] == "2.0-prepared"


def test_the_main_suite_is_untouched() -> None:
    assert len(load_tasks()) == 20
    assert suite_digest().startswith("8dc9e2ca344b")  # suite 1.0 as measured
    assert not set(TASKS) & {t.id for t in load_tasks()}


@pytest.mark.parametrize("task_id", sorted(TASKS))
def test_start_is_unsolved_and_the_reference_solves_everything(task_id: str) -> None:
    result = workerv2.self_check(TASKS[task_id], TrustedHostRunner())
    assert result["ok"], result


def test_a_partial_solution_is_not_a_pass() -> None:
    task = TASKS["W2-E5-config-validation"]
    reference = json.loads(workerv2.reference_answer(task))
    content = reference["edits"][0]["content"].replace(
        "if not (math.isfinite(value) and value > 0):",
        "if value < 0:",  # forgets 0, NaN and infinity
    )
    assert content != reference["edits"][0]["content"]
    reference["edits"][0]["content"] = content
    result = score_worker(task, json.dumps(reference), runner=TrustedHostRunner())
    assert not result["passed"] and 0.5 < result["hidden_pass_ratio"] < 1.0


EVENT_SQL = "sql = f\"SELECT * FROM events WHERE {' AND '.join(clauses)} ORDER BY id LIMIT ?\""
EVENT_FETCH = "return conn.execute(sql, (*params, limit)).fetchall()"
PY_MATCH = (
    "(kind is None or r['kind'] == kind or (kind.endswith(':') and r['kind'].startswith(kind)))"
)


@pytest.mark.parametrize(
    ("old", "new", "passes"),
    [
        # Correct alternatives the database check must accept (reviews W5/W6).
        (EVENT_SQL, EVENT_SQL.replace("FROM events", "FROM /* event feed */ main . events"), True),
        (EVENT_SQL, EVENT_SQL.replace("FROM events", "FROM (main.events)"), True),
        (EVENT_SQL, EVENT_SQL.replace("FROM events", "FROM [events]"), True),
        (
            EVENT_FETCH,
            "cols = [r[1] for r in conn.execute('PRAGMA table_info(events)')]\n"
            "    assert cols\n"
            "    return conn.execute(sql, (*params, limit + 1)).fetchall()[:limit]",
            True,
        ),
        (
            EVENT_FETCH,
            "cur = conn.cursor()\n"
            "    cur.row_factory = sqlite3.Row\n"
            "    return [r for r in cur.execute(sql, (*params, limit))]",
            True,
        ),
        # Plausible wrong ones: limit in Python, everything loaded, own row factory hiding
        # a full load, filtering while streaming (stops after ``limit`` matches).
        (
            EVENT_FETCH,
            "return conn.execute(sql[: -len(' LIMIT ?')], params).fetchall()[:limit]",
            False,
        ),
        (
            EVENT_FETCH,
            "rows = conn.execute('SELECT * FROM events ORDER BY id').fetchall()\n"  # noqa: S608 - code text of a wrong answer
            f"    return [r for r in rows if r['id'] > since and {PY_MATCH}][:limit]",
            False,
        ),
        (
            EVENT_FETCH,
            "cur = conn.cursor()\n"  # noqa: S608 - code text of a wrong answer
            "    cur.row_factory = sqlite3.Row\n"
            "    rows = cur.execute('SELECT * FROM events ORDER BY id').fetchall()\n"
            f"    return [r for r in rows if r['id'] > since and {PY_MATCH}][:limit]",
            False,
        ),
        (
            EVENT_FETCH,
            "out = []\n"  # noqa: S608 - code text of a wrong answer
            "    for r in conn.execute(\n"
            "        'SELECT * FROM events WHERE id > ? ORDER BY id', (since,)\n"
            "    ):\n"
            f"        if {PY_MATCH}:\n"
            "            out.append(r)\n"
            "            if len(out) == limit:\n"
            "                break\n"
            "    return out",
            False,
        ),
    ],
)
def test_event_feed_database_check_judges_behaviour_not_sql_text(
    old: str, new: str, passes: bool
) -> None:
    task = TASKS["W2-M5-event-feed"]
    answer = json.loads(workerv2.reference_answer(task))
    edit = next(e for e in answer["edits"] if e["path"] == "taskhub/store.py")
    assert old in edit["content"]
    edit["content"] = edit["content"].replace(old, new)
    result = score_worker(task, json.dumps(answer), runner=TrustedHostRunner())
    assert result["passed"] is passes, result["hidden_tests"]
    if not passes:
        assert result["hidden_pass_ratio"] > 0.8  # only the database check fails


def test_edits_outside_the_project_are_rejected() -> None:
    task = TASKS["W2-E3-backoff-bug"]
    answer = {
        "summary": "x",
        "question": None,
        "edits": [{"action": "write_file", "path": "../outside.py", "content": "x = 1\n"}],
    }
    result = score_worker(task, json.dumps(answer), runner=TrustedHostRunner())
    assert not result["passed"] and result["edits"]["unsafe"]


def test_prompts_carry_one_variant_and_the_whole_project() -> None:
    task = TASKS["W2-E1-config-env"]
    goal, schema = workerv2.render(task, "goal")
    detailed, _ = workerv2.render(task, "detailed")
    assert "## Betroffene Dateien" in detailed and "## Betroffene Dateien" not in goal
    assert "### taskhub/config.py" in goal and "### tests/test_store.py" in goal
    assert "`taskhub/`, `tests/` oder `README.md`" in goal
    assert "edits" in json.dumps(schema)
    with pytest.raises(ValueError):
        _ = task.statement  # a task with variants has no default statement


def test_statements_do_not_contain_the_solution() -> None:
    assert all(workerv2.leaks(t) == [] for t in TASKS.values())
    task = TASKS["W2-E3-backoff-bug"]
    reference = (task.path / "reference" / "taskhub" / "retry.py").read_text(encoding="utf-8")
    line = next(x.strip() for x in reference.splitlines() if "raise ValueError" in x)

    class Leaky:
        id, path, spec = task.id, task.path, task.spec
        variants, fixture, role = task.variants, task.fixture, task.role

        def statement_for(self, variant: str) -> str:
            return task.statement_for(variant) + f"\n{line}\n"

    assert workerv2.leaks(Leaky())  # type: ignore[arg-type]


def test_the_variant_plan_is_counterbalanced() -> None:
    plan = workerv2.assignment(MODELS)
    first, second = (plan[m] for m in MODELS)
    assert set(first) == set(second) == set(TASKS)  # every model sees every task once
    for task_id in TASKS:
        assert {first[task_id], second[task_id]} == {"goal", "detailed"}
    for cells in (first, second):
        per = Counter((TASKS[t].difficulty, v) for t, v in cells.items())
        assert set(per.values()) == {3}
        for group in workerv2.families(TASKS.values()).values():
            assert {cells[t.id] for t in group} == {"goal", "detailed"}
    with pytest.raises(ValueError):
        workerv2.assignment(["same", "same"])


def test_summary_counts_and_pairs_without_inventing_significance() -> None:
    results = [
        {
            "model": "m",
            "task": "x1",
            "variant": "goal",
            "difficulty": "easy",
            "family": "bugfix",
            "passed": False,
        },
        {
            "model": "m",
            "task": "x2",
            "variant": "detailed",
            "difficulty": "easy",
            "family": "bugfix",
            "passed": True,
        },
        {
            "model": "m",
            "task": "y1",
            "variant": "goal",
            "difficulty": "easy",
            "family": "validation",
            "passed": True,
        },
        {
            "model": "m",
            "task": "y2",
            "variant": "detailed",
            "difficulty": "easy",
            "family": "validation",
            "passed": None,
        },
    ]
    summary = workerv2.summarize(results)
    cells = {(c["variant"]): c for c in summary["cells"]}
    assert cells["goal"]["n"] == 2 and cells["goal"]["passed"] == 1
    assert cells["detailed"]["n"] == 1 and cells["detailed"]["unscored"] == 1
    assert summary["pairs"]["m"] == {
        "both": 0,
        "only_detailed": 1,
        "only_goal": 0,
        "neither": 0,
        "incomplete": 1,
    }
    assert "p_value" not in json.dumps(summary)


def test_tasks_with_a_known_objective_limit_are_reported_apart() -> None:
    rows = [
        {"model": "m", "task": "W2-M5-event-feed", "variant": "goal", "difficulty": "medium",
         "family": "query-api", "passed": True},
        {"model": "m", "task": "W2-M3-cursor-pagination", "variant": "detailed",
         "difficulty": "medium", "family": "query-api", "passed": False},
    ]  # fmt: skip
    summary = workerv2.summarize(rows)
    assert [c["n"] for c in summary["cells"]] == [1]  # only W2-M3 counts
    assert summary["cells"][0]["passed"] == 0
    assert [r["task"] for r in summary["limited"]] == ["W2-M5-event-feed"]
    assert summary["pairs"]["m"]["incomplete"] == 1
    assert len(workerv2.summarize(rows, limited={})["cells"]) == 2  # explicit opt-out
