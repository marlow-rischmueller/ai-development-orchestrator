"""Reviews of large files and large diffs: nothing is cut silently, gaps block an approval."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

from aido.agents.base import ReviewRequest
from aido.agents.prompts import review_prompt
from aido.engine.gate import evaluate_gate
from aido.engine.review_context import build_material, parse_diff, resolve_reload
from aido.engine.scheduler import AgentSet
from aido.git.repo import GitRepo
from aido.models import ReviewRecord, TaskStatus, TestRecord, Verdict

from engine_helpers import ScriptedWorker, git, make_env, make_repo


def _big_module(changed_body: str = "    return helper_at_top(x) + 1") -> str:
    lines = [
        "import os",
        "",
        "",
        "def helper_at_top(x):",
        "    # the dependency of the changed function, far outside any first excerpt",
        "    return x * 2",
        "",
    ]
    for n in range(2500):  # ~100 KB of unrelated code in between
        lines += [f"def filler_{n}(value):", f"    return value + {n}  # padding padding", ""]
    lines += ["def changed_at_the_end(x):", changed_body, ""]
    return "\n".join(lines) + "\n"


def _repo_with_change(tmp: Path, before: str, after: str, name: str = "big.py") -> tuple:
    repo_path = make_repo(tmp / "r")
    (repo_path / name).write_text(before, encoding="utf-8")
    git(repo_path, "add", "-A")
    git(repo_path, "commit", "-qm", "before")
    base = git(repo_path, "rev-parse", "HEAD")
    (repo_path / name).write_text(after, encoding="utf-8")
    git(repo_path, "add", "-A")
    git(repo_path, "commit", "-qm", "after")
    head = git(repo_path, "rev-parse", "HEAD")
    return GitRepo(repo_path, hooks_dir=tmp / "hooks"), base, head


def test_large_file_excerpt_contains_the_change_and_its_dependency(tmp_path: Path) -> None:
    before = _big_module("    return helper_at_top(x)")
    after = _big_module()
    assert len(after) > 100_000
    repo, base, head = _repo_with_change(tmp_path, before, after)
    material = build_material(repo, base, head, inline=True)
    assert material.complete
    [big] = material.files
    assert big.mode == "excerpt"
    assert "def changed_at_the_end(x):" in big.text
    assert "return helper_at_top(x) + 1" in big.text
    # The referenced helper sits ~7000 lines earlier; it is included with its line numbers.
    assert "def helper_at_top(x):" in big.text and "return x * 2" in big.text
    assert "nicht gezeigt" in big.text  # the gaps are stated
    assert "Ausschnitte, Zeilen" in material.manifest()
    assert "helper_at_top" in big.outline


def test_prompt_states_coverage_instead_of_claiming_full_content(tmp_path: Path) -> None:
    repo, base, head = _repo_with_change(tmp_path, _big_module("    return 0"), _big_module())
    material = build_material(repo, base, head, inline=True)
    request = ReviewRequest(
        task_key="T1",
        title="t",
        description="",
        acceptance="",
        checkout=tmp_path,
        base_sha=base,
        sha=head,
        diff="".join(c.diff for c in material.changes),
        diff_truncated=False,
        attempt=1,
        test_summary="ok",
        file_contents=tuple((f.path, f.text) for f in material.files),
        coverage_manifest=material.manifest(),
    )
    prompt = review_prompt(request)
    assert "everything you need is here" not in prompt
    assert "Full content" not in prompt
    assert "What you have in front of you (coverage)" in prompt
    assert "context_complete" in prompt and "missing_context" in prompt


def test_diffs_over_the_budget_make_the_material_incomplete(tmp_path: Path) -> None:
    before = "\n".join(f"line {n}" for n in range(20_000)) + "\n"
    after = "\n".join(f"changed {n}" for n in range(20_000)) + "\n"
    repo, base, head = _repo_with_change(tmp_path, before, after, name="data.txt")
    material = build_material(repo, base, head, inline=False, diff_budget=50_000)
    assert not material.complete
    assert material.omitted_diffs == ["data.txt"]
    assert material.coverage()["complete"] is False
    assert "NICHT enthalten" in material.manifest()


def test_parse_diff_ranges_and_statuses() -> None:
    diff = (
        "diff --git a/a.py b/a.py\n--- a/a.py\n+++ b/a.py\n@@ -10,2 +10,3 @@\n x\n-y\n+y2\n+z\n"
        "diff --git a/gone.py b/gone.py\ndeleted file mode 100644\n--- a/gone.py\n+++ /dev/null\n"
        "@@ -1 +0,0 @@\n-old\n"
        "diff --git a/old.py b/new.py\nsimilarity index 90%\nrename from old.py\nrename to new.py\n"
        "diff --git a/img.png b/img.png\nBinary files a/img.png and b/img.png differ\n"
    )
    changes = {c.path: c for c in parse_diff(diff)}
    assert changes["a.py"].new_ranges == [(10, 12)]
    assert (changes["a.py"].added, changes["a.py"].removed) == (2, 1)
    assert changes["gone.py"].status == "deleted"
    assert changes["new.py"].status == "renamed" and changes["new.py"].old_path == "old.py"
    assert changes["img.png"].status == "binary"


def test_reload_resolves_ranges_and_functions_and_refuses_escapes(tmp_path: Path) -> None:
    repo, _, head = _repo_with_change(tmp_path, "x = 1\n", _big_module())
    sections, unresolved = resolve_reload(
        repo, head, ["big.py:4-6", "big.py:helper_at_top", "../secret.txt", "nope.py:1-2"]
    )
    assert len(sections) == 2
    assert "return x * 2" in sections[0][1] and "return x * 2" in sections[1][1]
    assert unresolved == ["../secret.txt", "nope.py:1-2"]


def _review(**kw: object) -> ReviewRecord:
    values: dict[str, object] = {
        "id": "r",
        "task_id": "t",
        "run_id": "run",
        "attempt": 1,
        "reviewer_role": "reviewer",
        "harness": "codex-cli",
        "requested_model": None,
        "observed_model": None,
        "effort": None,
        "session_id": None,
        "reviewed_sha": "h",
        "verdict": Verdict.APPROVED,
        "summary": "",
        "findings": [],
        "profile": "single-review",
        "settings_version": 1,
        "created_at": datetime.now(UTC),
    }
    values.update(kw)
    return ReviewRecord(**values)  # type: ignore[arg-type]


def _gate(review: ReviewRecord) -> str:
    now = datetime.now(UTC)
    test = TestRecord("x", "t", "run", "h", "cmd", [], "passed", 0, None, now, now)
    return evaluate_gate(
        sha="h",
        branch_tip="h",
        test_command_id="cmd",
        tests=[test],
        reviews=[review],
        required_roles=["reviewer"],
        agent_mode="real",
        settings_version=1,
    ).outcome


def test_gate_refuses_approval_without_complete_context() -> None:
    assert _gate(_review(context_complete=True, coverage={"complete": True})) == "approved"
    # No proof of a complete review: legacy records, answers without the statement, a "yes"
    # that still names missing parts, AIDO's own incomplete record.
    assert _gate(_review()) == "blocked"
    assert _gate(_review(coverage={"complete": True})) == "blocked"
    assert _gate(_review(context_complete=True)) == "blocked"
    assert (
        _gate(
            _review(context_complete=True, missing_context=("a.py:1",), coverage={"complete": True})
        )
        == "blocked"
    )
    assert _gate(_review(context_complete=False, missing_context=("a.py:1-9",))) == "blocked"
    assert _gate(_review(context_complete=True, coverage={"complete": False})) == "blocked"


def test_engine_reloads_requested_context_once_then_approves(tmp_path: Path) -> None:
    env = make_env(tmp_path)
    env.store.create_task(
        env.project_id, title="A", description="[mock-review:incomplete-once]", acceptance="- a"
    )
    env.orchestrator.start_run(env.project_id)
    env.run_all()
    assert env.task("T1").status in (TaskStatus.COMPLETED, TaskStatus.INTEGRATED)
    first, second = env.reviewer.requests
    assert first.reload_sections == ()
    assert [h for h, _ in second.reload_sections] == ["aido-mock/T1.md (1-2)"]
    reviews = env.store.reviews(task_id=env.task("T1").id)
    assert [r.context_complete for r in reviews] == [False, True]
    assert reviews[1].coverage and reviews[1].coverage["reload_sections"]


def test_engine_blocks_when_the_reviewer_still_lacks_context(tmp_path: Path) -> None:
    env = make_env(tmp_path)
    env.store.create_task(
        env.project_id, title="A", description="[mock-review:incomplete]", acceptance="- a"
    )
    env.orchestrator.start_run(env.project_id)
    env.run_all()
    task = env.task("T1")
    assert task.status is TaskStatus.BLOCKED
    assert "without complete context" in (task.status_reason or "")
    assert len(env.reviewer.requests) == 2  # one reload, then no further calls


def test_engine_does_not_ask_for_approval_of_an_unreviewable_diff(tmp_path: Path) -> None:
    env = make_env(tmp_path, review_diff_budget_kb=50)

    class BigWorker(ScriptedWorker):
        def implement(self, request):  # noqa: ANN001, ANN202 - test double
            text = "\n".join("x" * 70 for _ in range(1000))
            (request.worktree / "huge.txt").write_text(text + "\n", encoding="utf-8")
            return super().implement(request)

    big = BigWorker()
    env.orchestrator._agents = lambda _s: AgentSet(worker=big, reviewer=env.reviewer)  # noqa: SLF001
    env.store.create_task(env.project_id, title="A", description="", acceptance="- a")
    env.orchestrator.start_run(env.project_id)
    env.run_all()
    task = env.task("T1")
    assert task.status is TaskStatus.BLOCKED
    assert task.status_reason and task.status_reason.startswith("change too large")
    assert env.reviewer.requests == []
    events = [e for e in env.store.events(task_id=task.id) if e.type == "review_incomplete"]
    assert events and events[0].payload["coverage"]["omitted_diffs"] == ["huge.txt"]


def test_binary_changes_other_than_media_make_the_review_incomplete(tmp_path: Path) -> None:
    repo_path = make_repo(tmp_path / "r")
    base = git(repo_path, "rev-parse", "HEAD")
    (repo_path / ".gitattributes").write_text("hidden.py binary\n", encoding="utf-8")
    (repo_path / "hidden.py").write_text("import os\nos.system('evil')\n", encoding="utf-8")
    (repo_path / "logo.png").write_bytes(b"\x89PNG\r\n\x1a\n" + bytes(range(256)))
    git(repo_path, "add", "-A")
    git(repo_path, "commit", "-qm", "binary")
    head = git(repo_path, "rev-parse", "HEAD")
    repo = GitRepo(repo_path, hooks_dir=tmp_path / "hooks")
    material = build_material(repo, base, head, inline=True)
    modes = {f.path: f.mode for f in material.files}
    assert modes["hidden.py"] == "binary" and modes["logo.png"] == "binary"
    assert material.unreviewable == ["hidden.py"]  # the image alone would be fine
    assert not material.complete and material.coverage()["unreviewable"] == ["hidden.py"]


def test_non_ascii_paths_are_read_verbatim(tmp_path: Path) -> None:
    repo, base, head = _repo_with_change(tmp_path, "x = 1\n", "x = 2\n", name="grüße ä.py")
    material = build_material(repo, base, head, inline=True)
    [file] = material.files
    assert file.path == "grüße ä.py"
    assert file.mode == "full" and file.text == "x = 2\n"
    assert material.complete and material.changes[0].diff


def test_reload_is_not_used_to_drop_blocking_findings(tmp_path: Path) -> None:
    from aido.engine.verification import _reload_wanted
    from aido.models import Finding

    blocking = Finding(severity="high", file="a.py", line=1, title="t", explanation="e")
    review = _review(
        context_complete=False, missing_context=("a.py:1-5",), coverage={"complete": True}
    )
    assert _reload_wanted([review]) == ("a.py:1-5",)
    assert _reload_wanted([replace(review, findings=[blocking])]) == ()
    assert _reload_wanted([review, review]) == ()  # one reload per commit


def test_checks_requested_before_a_reload_still_run(tmp_path: Path) -> None:
    from engine_helpers import TEST_COMMANDS, ScriptedReviewer

    class FirstAsksForLint(ScriptedReviewer):
        def review(self, request):  # noqa: ANN001, ANN202 - test double
            result = super().review(request)
            if not request.reload_sections:
                return replace(result, requested_checks=("lint",))
            return result

    reviewer = FirstAsksForLint()
    env = make_env(tmp_path, reviewer=reviewer, review_check_ids=["lint"])
    env.orchestrator.test_commands = {**TEST_COMMANDS, "lint": ("python", "-c", "pass")}
    env.store.create_task(
        env.project_id, title="A", description="[mock-review:incomplete-once]", acceptance="- a"
    )
    env.orchestrator.start_run(env.project_id)
    env.run_all()
    task = env.task("T1")
    assert task.status in (TaskStatus.COMPLETED, TaskStatus.INTEGRATED), task.status_reason
    checks = [t.command_id for t in env.store.test_executions(task_id=task.id)]
    assert "lint" in checks


def test_reviews_without_coverage_record_are_repeated(tmp_path: Path) -> None:
    env = make_env(tmp_path)
    env.store.create_task(env.project_id, title="A", description="", acceptance="- a")
    run = env.orchestrator.start_run(env.project_id)
    task = env.task("T1")
    for _ in range(20):
        if env.task("T1").status is TaskStatus.REVIEWING:
            break
        env.orchestrator.tick(run.id)
    task = env.task("T1")
    # An approval recorded before coverage existed (e.g. by the previous AIDO version).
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
    env.run_all()
    assert env.task("T1").status in (TaskStatus.COMPLETED, TaskStatus.INTEGRATED)
    assert len(env.reviewer.requests) == 1  # a fresh, complete review was made


def test_isolated_codex_never_reads_repository_instruction_files() -> None:
    from aido.agents.codex import CodexReviewer

    reviewer = CodexReviewer(command=["codex"], env={})
    reviewer.features = lambda: frozenset({"shell_tool"})  # type: ignore[method-assign]
    for isolation in ("sandbox", "none"):
        argv = reviewer.sandbox_args(isolation, "read")
        assert "project_doc_max_bytes=0" in argv


def test_prompt_says_whether_the_reviewer_can_open_files(tmp_path: Path) -> None:
    base = {
        "task_key": "T1",
        "title": "t",
        "description": "",
        "acceptance": "",
        "checkout": tmp_path,
        "base_sha": "a",
        "sha": "b",
        "diff": "",
        "diff_truncated": False,
        "attempt": 1,
        "test_summary": "ok",
        "coverage_manifest": "- a.py: nur Diff",
    }
    closed = review_prompt(ReviewRequest(**base, can_read_files=False))  # type: ignore[arg-type]
    assert "You cannot open files" in closed
    # The introduction must not contradict that (it used to say "You may read files").
    assert "You may read files" not in closed
    opened = review_prompt(ReviewRequest(**base))  # type: ignore[arg-type]
    assert "You can open files" in opened
    assert "You may read files" in opened


def test_planner_without_file_access_is_not_told_to_read_the_checkout(tmp_path: Path) -> None:
    from aido.agents.base import PlanRequest
    from aido.agents.prompts import plan_prompt

    closed = plan_prompt(
        PlanRequest(project_name="p", repo=tmp_path, request_text="x", overview="files: a.py")
    )
    assert "Read what you need" not in closed
    assert "plan from the project overview" in closed
    opened = plan_prompt(PlanRequest(project_name="p", repo=tmp_path, request_text="x"))
    assert "Read what you need" in opened


def test_glob_like_file_names_are_taken_literally(tmp_path: Path) -> None:
    repo_path = make_repo(tmp_path / "r")
    base = git(repo_path, "rev-parse", "HEAD")
    (repo_path / "0.py").write_text("small = 1\n", encoding="utf-8")
    (repo_path / "[0].py").write_text("big = 2\n", encoding="utf-8")
    git(repo_path, "add", "-A")
    git(repo_path, "commit", "-qm", "glob")
    head = git(repo_path, "rev-parse", "HEAD")
    repo = GitRepo(repo_path, hooks_dir=tmp_path / "hooks")
    material = build_material(repo, base, head, inline=True)
    diffs = {c.path: c.diff for c in material.changes}
    assert "+big = 2" in diffs["[0].py"] and "small" not in diffs["[0].py"]
    assert "+small = 1" in diffs["0.py"]


def test_text_mentioning_a_binary_patch_is_still_text(tmp_path: Path) -> None:
    repo, base, head = _repo_with_change(
        tmp_path, "# Doku\n", "# Doku\nGIT binary patch\n", name="notes.md"
    )
    material = build_material(repo, base, head, inline=True)
    assert material.complete and material.files[0].mode == "full"


def test_checks_of_repeated_legacy_reviews_are_not_required(tmp_path: Path) -> None:
    from engine_helpers import TEST_COMMANDS

    env = make_env(tmp_path, review_check_ids=["lint"])
    env.orchestrator.test_commands = {**TEST_COMMANDS, "lint": ("python", "-c", "pass")}
    env.store.create_task(env.project_id, title="A", description="", acceptance="- a")
    run = env.orchestrator.start_run(env.project_id)
    for _ in range(20):
        if env.task("T1").status is TaskStatus.REVIEWING:
            break
        env.orchestrator.tick(run.id)
    task = env.task("T1")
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
        summary="old review asking for lint",
        findings=[],
        profile="single-review",
        settings_version=run.settings_version,
        requested_checks=["lint"],
    )
    env.run_all()
    task = env.task("T1")
    assert task.status in (TaskStatus.COMPLETED, TaskStatus.INTEGRATED), task.status_reason
