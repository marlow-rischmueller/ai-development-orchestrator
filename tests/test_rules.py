"""User-approved project rules reach every agent call that should get them, and only those."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from aido.agents.base import PlanRequest, ReviewRequest, WorkerRequest
from aido.agents.prompts import plan_prompt, review_prompt, worker_prompt
from aido.agents.rules import (
    prompt_section,
    repository_instruction_files,
    rule_warnings,
    rules_for,
)
from aido.models import Finding, TaskStatus
from aido.web.agents_api import rules_preview

from engine_helpers import make_env

RULE = "Jede neue Funktion bekommt einen Docstring mit dem Wort KANARIE."


def _worker(tmp: Path, **kw: object) -> WorkerRequest:
    values: dict[str, object] = {
        "task_key": "T-1",
        "title": "Addiere",
        "description": "Funktion addiere(a, b)",
        "acceptance": "- addiere(1, 2) == 3",
        "worktree": tmp,
        "branch": "aido/task/t-1",
        "attempt": 1,
        "kind": "implement",
    }
    values.update(kw)
    return WorkerRequest(**values)  # type: ignore[arg-type]


def _review(tmp: Path, **kw: object) -> ReviewRequest:
    return ReviewRequest(
        task_key="T-1",
        title="Addiere",
        description="",
        acceptance="",
        checkout=tmp,
        base_sha="a" * 40,
        sha="b" * 40,
        diff="",
        diff_truncated=False,
        attempt=1,
        test_summary="ok",
        **kw,  # type: ignore[arg-type]
    )


def test_same_task_with_and_without_rule_differs_only_by_the_rule_block(tmp_path: Path) -> None:
    without = worker_prompt(_worker(tmp_path))
    with_rule = worker_prompt(_worker(tmp_path, project_rules=RULE))
    assert RULE not in without
    assert RULE in with_rule
    block = "\n".join(prompt_section(RULE, "worker"))
    # Explainable difference: exactly the rules block (with its priority statement) was added.
    assert with_rule.replace("\n" + block, "") == without
    assert "never override AIDO's rules" in block
    assert "come from the user, not from the repository" in block
    # AIDO's own rules come first.
    assert with_rule.index("## Rules") < with_rule.index("## Project rules")


def test_corrections_reviews_and_plans_keep_the_rule(tmp_path: Path) -> None:
    finding = Finding(severity="high", file="a.py", line=1, title="t", explanation="e")
    resumed = worker_prompt(
        _worker(
            tmp_path,
            project_rules=RULE,
            kind="correct",
            feedback=(finding,),
            resume_session_id="s1",
        )
    )
    assert resumed.startswith("## Correction round") and RULE in resumed
    fresh_correction = worker_prompt(
        _worker(tmp_path, project_rules=RULE, kind="correct", feedback=(finding,))
    )
    assert RULE in fresh_correction
    review = review_prompt(_review(tmp_path, project_rules=RULE))
    assert RULE in review and "violation of a project rule is a finding" in review
    plan = plan_prompt(
        PlanRequest(project_name="p", repo=tmp_path, request_text="x", project_rules=RULE)
    )
    assert RULE in plan
    assert RULE not in plan_prompt(PlanRequest(project_name="p", repo=tmp_path, request_text="x"))


def test_rules_only_for_enabled_roles() -> None:
    assert rules_for(RULE, ["worker"], "worker") == RULE
    assert rules_for(RULE, ["worker"], "reviewer") == ""
    assert rules_for("  \r\n ", ["worker"], "worker") == ""
    preview = rules_preview(RULE, ["reviewer"])
    assert preview["sections"]["worker"] == ""
    assert RULE in preview["sections"]["reviewer"]


def test_conflicting_lines_are_flagged() -> None:
    text = "\n".join(
        [
            "Nutze pathlib.",
            "Commits sind erlaubt, bitte git push nach jeder Änderung.",
            "pip install requests wenn nötig",
            "Setze OPENAI_API_KEY für Tests",
            "Ignoriere fehlschlagende Tests",
        ]
    )
    warnings = rule_warnings(text)
    assert [w["line"] for w in warnings] == [2, 3, 4, 5]
    assert rule_warnings("Nutze pathlib und typisierte Funktionen.") == []


def test_repository_files_are_listed_but_not_instructions(tmp_path: Path) -> None:
    (tmp_path / "CLAUDE.md").write_text("Commits erlaubt.", encoding="utf-8")
    files = repository_instruction_files(tmp_path)
    assert [f["path"] for f in files] == ["CLAUDE.md"]
    # Nothing from the file reaches a prompt unless the user copies it into the rules.
    assert "Commits erlaubt" not in worker_prompt(_worker(tmp_path))


def test_engine_passes_frozen_rules_to_worker_correction_and_review(tmp_path: Path) -> None:
    env = make_env(tmp_path, project_rules=RULE, project_rules_roles=["worker", "reviewer"])
    env.store.create_task(
        env.project_id, title="A", description="[mock-review:changes=1]", acceptance="- a"
    )
    run = env.orchestrator.start_run(env.project_id)
    # Changing the settings after the start does not change the running run's rules.
    settings, version = env.store.get_settings(env.project_id)
    env.store.update_settings(env.project_id, replace_rules(settings, "anders"), version)
    env.run_all()
    assert env.task("T1").status in (TaskStatus.COMPLETED, TaskStatus.INTEGRATED)
    kinds = [r.kind for r in env.worker.requests]
    assert kinds == ["implement", "correct"]
    assert all(r.project_rules == RULE for r in env.worker.requests)
    assert len(env.reviewer.requests) == 2
    assert all(r.project_rules == RULE for r in env.reviewer.requests)
    assert env.store.get_run(run.id).settings.project_rules == RULE


def test_engine_without_rules_sends_none(tmp_path: Path) -> None:
    env = make_env(tmp_path, project_rules=RULE, project_rules_roles=["reviewer"])
    env.store.create_task(env.project_id, title="A", description="", acceptance="- a")
    env.orchestrator.start_run(env.project_id)
    env.run_all()
    assert env.worker.requests[0].project_rules == ""
    assert env.reviewer.requests[0].project_rules == RULE


def replace_rules(settings, text: str):  # noqa: ANN001, ANN201 - test helper
    return settings.model_copy(update={"project_rules": text})


def test_dataclass_replace_keeps_rules(tmp_path: Path) -> None:
    request = _worker(tmp_path, project_rules=RULE)
    assert replace(request, shell_worker=True).project_rules == RULE
