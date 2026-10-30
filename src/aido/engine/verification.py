"""Tests, extra checks and the independent review of exactly one commit, and the gate.

Part of :class:`aido.engine.scheduler.Orchestrator` (a mixin). Every command runs on a fresh
detached checkout of the commit; the reviewer gets its own checkout and AIDO's records; the
decision is made by :func:`aido.engine.gate.evaluate_run_gate` from AIDO's own records, never
from agent prose.
"""

from __future__ import annotations

import threading
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING

from aido.agents.base import AgentError, ReviewRequest, ReviewResult
from aido.agents.capabilities import needs_inline_material
from aido.agents.ollama.assessments import binding_local_reviewers
from aido.agents.ollama.assessments import load as load_assessments
from aido.agents.rules import rules_for
from aido.engine.advisory import is_panel_role
from aido.engine.gate import GateDecision, dedupe, evaluate_run_gate
from aido.engine.review_context import ReviewMaterial, build_material, resolve_reload
from aido.engine.testrun import SandboxedTestRunner, TestRunner, summarize_output
from aido.git.repo import GitRepo
from aido.models import (
    BLOCKING_SEVERITIES,
    ErrorCategory,
    Finding,
    ReviewRecord,
    Run,
    Task,
    TaskStatus,
    TestRecord,
    Verdict,
)
from aido.storage.engine import EventIn

if TYPE_CHECKING:
    from aido.engine.scheduler import AgentSet


class VerificationSteps:
    """Test, check, review and gate steps (mixin of ``Orchestrator``)."""

    def _test_runner(self, run: Run) -> TestRunner:
        if run.settings.isolation == "sandbox":
            if self._sandbox_runner is not None:
                return self._sandbox_runner
            if self.sandbox is not None:
                return SandboxedTestRunner(self.sandbox.sandbox)
        return self._tests

    def _check_guard(self, run: Run, task: Task) -> bool:
        """True if project code may be executed for ``task`` now; blocks the task otherwise."""
        if run.settings.isolation == "none" and not run.settings.trusted_local_code:
            self._block(
                run,
                task,
                "tests would execute agent-written code without isolation, but the project is "
                "not marked as trusted local code",
            )
            return False
        if run.settings.isolation == "sandbox":
            problem = self._sandbox_problem()
            if problem:
                self._block(run, task, f"the sandbox is not verified: {problem}")
                return False
        return True

    def _run_check(
        self,
        run: Run,
        task: Task,
        repo: GitRepo,
        sha: str,
        command_id: str,
        origin: str,
        cancel: threading.Event,
    ) -> tuple[TestRecord, str]:
        """Run one allowlisted command on a fresh checkout of ``sha``; record and return it."""
        argv = self.test_commands[command_id]
        suffix = "" if origin == "tests" else f"-{origin}-{command_id}"
        checkout = self.data_dir / "checkouts" / task.id / f"test-a{task.attempt}{suffix}"
        self._fresh_checkout(repo, checkout, sha)
        log = self._log_path(run, task, "tests" if origin == "tests" else f"check-{command_id}")
        self._event(
            run,
            task,
            "tests_started",
            f"{task.key}: running {command_id} on {sha}",
            payload={
                "sha": sha,
                "command_id": command_id,
                "origin": origin,
                "isolation": run.settings.isolation,
            },
        )
        try:
            outcome = self._test_runner(run).run(
                argv,
                cwd=checkout,
                timeout=run.settings.test_timeout_minutes * 60,
                log_path=log,
                cancel=cancel,
            )
        finally:
            repo.remove_worktree(checkout)
        if outcome.status == "cancelled":
            raise AgentError(ErrorCategory.CANCELLED, "test run was stopped")
        summary = summarize_output(outcome.output_tail)
        record = self.store.add_test_execution(
            task_id=task.id,
            run_id=run.id,
            sha=sha,
            command_id=command_id,
            argv=outcome.argv,
            status=outcome.status,
            exit_code=outcome.exit_code,
            log_path=str(outcome.log_path) if outcome.log_path else None,
            started_at=outcome.started_at,
            finished_at=outcome.finished_at,
            origin=origin,
            summary=summary,
        )
        return record, outcome.output_tail

    def _check_finding(self, run: Run, task: Task, record: TestRecord, tail: str) -> Finding:
        what = {"tests": "approved test command", "check": "required check"}.get(
            record.origin, "check requested by the reviewer"
        )
        self._event(
            run,
            task,
            "tests_failed",
            f"{task.key}: {record.command_id} {record.status} on {record.sha}",
            payload={
                "sha": record.sha,
                "command_id": record.command_id,
                "origin": record.origin,
                "status": record.status,
                "exit_code": record.exit_code,
                "summary": record.summary,
                "output_tail": tail[-1500:],
            },
        )
        summary = f"Summary: {record.summary}\n" if record.summary else ""
        return Finding(
            severity="high",
            file="",
            line=None,
            title=f"{what} '{record.command_id}' {record.status} (exit code {record.exit_code})",
            explanation=f"{summary}Output (last lines):\n" + tail[-3000:],
        )

    def _test_step(self, run: Run, task: Task, cancel: threading.Event) -> None:
        command_id = run.settings.test_command_id
        if not command_id or command_id not in self.test_commands:
            self._block(run, task, "no approved test command is configured for this project")
            return
        missing = [c for c in run.settings.extra_check_ids if c not in self.test_commands]
        if missing:
            self._block(run, task, f"required check(s) not in the allowlist: {', '.join(missing)}")
            return
        if not self._check_guard(run, task):
            return
        sha = task.head_sha or ""
        repo = self._project_repo(run)
        if repo.try_rev_parse(f"refs/heads/{task.branch}") != sha:
            self._block(run, task, f"branch {task.branch} moved away from {sha}")
            return
        # All commands run, even after a failure: one consolidated correction gets every problem.
        plan = [(command_id, "tests"), *((c, "check") for c in run.settings.extra_check_ids)]
        results = []
        for check_id, origin in plan:
            record, tail = self._run_check(run, task, repo, sha, check_id, origin, cancel)
            if record.status == "error":
                self._block(run, task, f"the test command could not be started: {tail}")
                return
            results.append((record, tail))
        failed = [(r, t) for r, t in results if r.status != "passed"]
        if not failed:
            main, main_tail = results[0]
            self.store.transition_task(
                task.id,
                TaskStatus.TESTING,
                TaskStatus.REVIEWING,
                run_id=run.id,
                events=[
                    EventIn(
                        "tests_passed",
                        f"{task.key}: {', '.join(c for c, _ in plan)} passed on {sha}",
                        dedup_key=f"{task.id}:{sha}:tests_passed",
                        payload={
                            "sha": sha,
                            "command_id": command_id,
                            "checks": [c for c, o in plan if o == "check"],
                            "isolation": run.settings.isolation,
                            "summary": main.summary,
                            "output_tail": main_tail[-1500:],
                        },
                    )
                ],
            )
            return
        findings = [self._check_finding(run, task, r, t) for r, t in failed]
        self._request_changes(run, task, findings, source="tests")

    def _review_checks(
        self, run: Run, task: Task, review: ReviewRecord, cancel: threading.Event
    ) -> tuple[str, ...] | None:
        """Run the extra checks the reviewer requested; None if the task left REVIEWING.

        What counts is the run's saved permission (``review_check_ids``), not today's
        config: a requested check that is no longer executable blocks instead of being
        dropped. Failures are rebuilt from the stored results, so an interruption between
        recording a failed check and requesting the correction loses nothing.
        """
        allowed = run.settings.review_check_ids
        wanted = [c for c in review.requested_checks if c in allowed]
        ignored = [c for c in review.requested_checks if c not in allowed]
        sha = review.reviewed_sha
        unavailable = [c for c in wanted if c not in self.test_commands]
        if unavailable:
            self._block(
                run,
                task,
                f"requested check(s) no longer in the allowlist: {', '.join(unavailable)}",
            )
            return None

        def latest() -> dict[str, TestRecord]:
            found: dict[str, TestRecord] = {}
            for t in self.store.test_executions(task_id=task.id, sha=sha):
                if t.origin == "review":
                    found[t.command_id] = t
            return found

        done = latest()
        todo = [c for c in wanted if c not in done]
        tails: dict[str, str] = {}
        if todo:
            if ignored:
                self._event(
                    run,
                    task,
                    "review_checks_ignored",
                    f"{task.key}: reviewer asked for unknown check(s) {', '.join(ignored)}; "
                    "ignored",
                    payload={"ignored": ignored, "allowed": list(allowed), "sha": sha},
                )
            if not self._check_guard(run, task):
                return None
            repo = self._project_repo(run)
            for check_id in todo:
                record, tail = self._run_check(run, task, repo, sha, check_id, "review", cancel)
                if record.status == "error":
                    self._block(run, task, f"the test command could not be started: {tail}")
                    return None
                tails[check_id] = tail
                if record.status == "passed":
                    self._event(
                        run,
                        task,
                        "review_check_passed",
                        f"{task.key}: reviewer-requested {check_id} passed on {sha}",
                        payload={"sha": sha, "command_id": check_id, "summary": record.summary},
                    )
            done = latest()
        failed = [done[c] for c in wanted if done[c].status != "passed"]
        if failed:
            findings = [
                self._check_finding(run, task, r, tails.get(r.command_id) or _log_tail(r))
                for r in failed
            ]
            self._request_changes(run, task, findings, source="review-checks")
            return None
        return tuple(wanted)

    def _review_step(self, run: Run, task: Task, cancel: threading.Event) -> None:
        agents = self._agents(run.settings)
        reviewer = agents.reviewer
        sha = task.head_sha or ""
        repo = self._project_repo(run)
        if repo.try_rev_parse(f"refs/heads/{task.branch}") != sha:
            self._block(run, task, f"branch {task.branch} moved away from the reviewed commit")
            return
        # Advisory local reviews first, each in its own context; they never approve anything.
        if not self._advisory_panel(run, task, agents, repo, sha, cancel):
            return
        existing = self._current_reviews(run, task, reviewer.role, sha)
        level = independence(agents.worker.harness, reviewer.harness)
        reload = _reload_wanted(existing)
        called = False
        if not existing or reload:
            inline = needs_inline_material(reviewer.harness, run.settings.isolation)
            material = build_material(
                repo,
                task.base_sha or "",
                sha,
                inline=inline,
                diff_budget=run.settings.review_diff_budget_kb * 1000,
            )
            if not material.complete:
                # Asking for an approval of a change the reviewer cannot see would waste a call.
                self._block(
                    run,
                    task,
                    "change too large for a complete review: the diffs of "
                    f"{len(material.omitted_diffs)} file(s) "
                    f"({', '.join(material.omitted_diffs[:5])}) exceed the limit of "
                    f"{run.settings.review_diff_budget_kb} KB; split the task or raise the "
                    "limit in the settings",
                    event_type="review_incomplete",
                    payload={"coverage": material.coverage()},
                )
                return
            sections: list[tuple[str, str]] = []
            unresolved: list[str] = []
            if reload:
                sections, unresolved = resolve_reload(repo, sha, list(reload))
                if not sections:
                    reload = ()  # nothing to add: the gate decides on the incomplete review
            if not existing or reload:
                self._review_call(
                    run, task, agents, repo, sha, level, material, sections, unresolved, cancel
                )
                called = True
        current = self._current_reviews(run, task, reviewer.role, sha)
        if not current or (called and len(current) == len(existing)):
            return  # the call was not started here (another one is still recorded as running)
        if called and not existing and _reload_wanted(current):
            return  # the next step provides the context the reviewer asked for
        review = current[-1]
        # Checks asked for in the first pass stay requested after a reload (the gate needs all).
        wanted = tuple(
            dict.fromkeys(
                c for r in current if r.verdict is Verdict.APPROVED for c in r.requested_checks
            )
        )
        if (
            review.verdict is Verdict.APPROVED
            and wanted
            and self._review_checks(run, task, replace(review, requested_checks=wanted), cancel)
            is None
        ):
            return
        decision = self._gate(run, task, agents)
        if decision.outcome == "approved" and self._advisory_hold(
            run, task, agents, repo, sha, cancel
        ):
            return
        if decision.outcome == "approved":
            self.store.transition_task(
                task.id,
                TaskStatus.REVIEWING,
                TaskStatus.APPROVED,
                run_id=run.id,
                events=[
                    EventIn(
                        "gate_approved",
                        f"{task.key}: gate passed for {sha}: " + "; ".join(decision.reasons),
                        dedup_key=f"{task.id}:{sha}:gate_approved",
                        payload={"sha": sha, "independence": level},
                    )
                ],
            )
        elif decision.outcome == "changes_requested":
            self._request_changes(run, task, list(decision.findings), source="review")
        elif decision.outcome == "pending":
            self._technical_failure(run, task, "; ".join(decision.reasons))
        else:
            self._block(run, task, "; ".join(decision.reasons))

    def _review_call(
        self,
        run: Run,
        task: Task,
        agents: AgentSet,
        repo: GitRepo,
        sha: str,
        level: str,
        material: ReviewMaterial,
        sections: list[tuple[str, str]],
        unresolved: list[str],
        cancel: threading.Event,
    ) -> None:
        """One reviewer call for ``sha``; records the review (or raises AgentError)."""
        reviewer = agents.reviewer
        decision = self._route(
            lambda: self.routing.reviewer(
                run,
                task,
                [c.path for c in material.changes],
                sum(c.added + c.removed for c in material.changes),
                self._last_decision(run, task, reviewer.role),
            )
        )
        calls = [
            c
            for c in self.store.list_agent_calls(task_id=task.id)
            if c.role == reviewer.role
            and c.idempotency_key.startswith(f"{task.id}:a{task.attempt}:")
        ]
        self._close_orphaned_calls(calls)
        log = self._log_path(run, task, f"review-n{len(calls) + 1}")
        stream = log.with_suffix(".jsonl")
        call, created = self.store.start_agent_call(
            run_id=run.id,
            task_id=task.id,
            idempotency_key=f"{task.id}:a{task.attempt}:{reviewer.role}:n{len(calls) + 1}",
            role=reviewer.role,
            harness=reviewer.harness,
            requested_model=decision.model,
            effort=decision.effort,
            log_path=str(log),
            kind="review-reload" if sections else "review",
            stream_path=str(stream),
            routing=decision.to_json(),
        )
        if not created:
            return
        checkout = self.data_dir / "checkouts" / task.id / f"review-a{task.attempt}"
        coverage = material.coverage()

        def invoke() -> ReviewResult:
            self._fresh_checkout(repo, checkout, sha)
            test_summary = self._test_summary(task, sha)
            available = tuple(
                (c, " ".join(self.test_commands[c]))
                for c in run.settings.review_check_ids
                if c in self.test_commands
            )
            test_output = self._last_test_output(task, sha)
            earlier = self._earlier_reviews(task, sha)
            previous = [f for r in earlier for f in r.findings]
            if sections:
                # A reload repeats the review of this commit: the first pass's findings stay on it.
                previous += [
                    f
                    for r in self._current_reviews(run, task, reviewer.role, sha)
                    for f in r.findings
                ]
            previous_sha = earlier[-1].reviewed_sha if earlier else None
            incremental = None
            incremental_cut = False
            if previous_sha and repo.is_ancestor(previous_sha, sha):
                incremental, incremental_cut = repo.diff(previous_sha, sha, max_bytes=60_000)
            contents = tuple(
                (f.path, (f"Outline:\n{f.outline}\n\n" if f.outline else "") + f.text)
                for f in material.files
                if f.mode in ("full", "excerpt")
            )
            self._event(
                run,
                task,
                "review_started",
                f"{task.key}: independent review of {sha} by {reviewer.harness} "
                f"(model {decision.model}, effort {decision.effort}, {decision.selection})"
                + (f" with {len(sections)} requested context section(s)" if sections else ""),
                payload={
                    "role": reviewer.role,
                    "harness": reviewer.harness,
                    "model": decision.model,
                    "effort": decision.effort,
                    "routing": decision.to_json(),
                    "sha": sha,
                    "independence": level,
                    "incremental": incremental is not None,
                    "call_id": call.id,
                    "reload": len(sections),
                    "coverage": coverage,
                },
            )
            request = ReviewRequest(
                task_key=task.key,
                title=task.title,
                description=task.description,
                acceptance=task.acceptance,
                checkout=checkout,
                base_sha=task.base_sha or "",
                sha=sha,
                diff="".join(c.diff for c in material.changes),
                diff_truncated=not material.diff_complete,
                attempt=task.attempt,
                test_summary=test_summary,
                previous_findings=tuple(dedupe(previous)[-30:]),
                previous_sha=previous_sha,
                incremental_diff=incremental,
                incremental_truncated=incremental_cut,
                test_output=test_output,
                file_contents=contents,
                can_read_files=not material.inline,
                model=decision.model,
                effort=decision.effort,
                timeout_seconds=run.settings.reviewer_timeout_minutes * 60,
                log_path=log,
                stream_path=stream,
                work_dir=self.data_dir / "checkouts" / task.id / f"review-a{task.attempt}-io",
                isolation=run.settings.isolation,
                read_roots=self._runtime_roots(run),
                cancel=cancel,
                available_checks=available,
                project_rules=rules_for(
                    run.settings.project_rules, run.settings.project_rules_roles, "reviewer"
                ),
                coverage_manifest=material.manifest(),
                reload_sections=tuple(sections),
                reload_unresolved=tuple(unresolved),
            )
            return reviewer.review(request)

        try:
            result = self._call_agent(call, reviewer.harness, invoke)
        finally:
            repo.remove_worktree(checkout)
        coverage["reload_sections"] = [heading for heading, _ in sections]
        coverage["reload_unresolved"] = list(unresolved)
        self.store.add_review(
            task_id=task.id,
            run_id=run.id,
            attempt=task.attempt,
            reviewer_role=reviewer.role,
            harness=reviewer.harness,
            requested_model=decision.model,
            observed_model=result.observed_model,
            effort=decision.effort,
            session_id=result.session_id,
            reviewed_sha=sha,
            verdict=result.verdict,
            summary=result.summary,
            findings=result.findings,
            profile=run.settings.review_profile,
            settings_version=run.settings_version,
            independence=level,
            requested_checks=result.requested_checks,
            context_complete=result.context_complete,
            missing_context=result.missing_context,
            coverage=coverage,
        )
        self._event(
            run,
            task,
            "review_recorded",
            f"{task.key}: {reviewer.harness} verdict {result.verdict} for {sha} "
            f"with {len(result.findings)} finding(s)"
            + (
                f"; context incomplete: {'; '.join(result.missing_context) or 'not specified'}"
                if result.context_complete is False
                else ""
            ),
            payload={
                "summary": result.summary[:2000],
                "verdict": result.verdict.value,
                "findings": len(result.findings),
                "blocking": sum(
                    1 for f in result.findings if f.severity in ("critical", "high", "medium")
                ),
                "harness": reviewer.harness,
                "sha": sha,
                "independence": level,
                "usage": result.usage,
                "requested_checks": list(result.requested_checks),
                "context_complete": result.context_complete,
                "missing_context": list(result.missing_context),
            },
        )

    def _current_reviews(self, run: Run, task: Task, role: str, sha: str) -> list[ReviewRecord]:
        """Reviews of ``sha`` under this run's settings that carry a coverage record.

        Reviews recorded before coverage existed may have seen a cut file; they are ignored
        here, so the commit gets a new, complete review.
        """
        return [
            r
            for r in self.store.reviews(task_id=task.id, sha=sha)
            if r.reviewer_role == role
            and r.settings_version == run.settings_version
            and r.coverage is not None
        ]

    def _test_summary(self, task: Task, sha: str) -> str:
        latest: dict[str, TestRecord] = {}
        for record in self.store.test_executions(task_id=task.id, sha=sha):
            latest[record.command_id] = record
        return (
            "\n".join(
                f"- {t.command_id}: {t.status} (exit code {t.exit_code})"
                + (f" - {t.summary}" if t.summary else "")
                for t in latest.values()
            )
            or "no test run recorded"
        )

    def _earlier_reviews(self, task: Task, sha: str) -> list[ReviewRecord]:
        """Reviews of earlier commits of this task whose findings a re-review checks.

        Advisory panel reviews are left out: their findings never went to the worker, and no
        reviewer sees another advisory reviewer's opinion. An extra (escalation) review's
        objections did go back as a correction, so they are checked like the binding ones.
        """
        return [
            r
            for r in self.store.reviews(task_id=task.id)
            if r.reviewed_sha != sha and not is_panel_role(r.reviewer_role)
        ]

    def _last_test_output(self, task: Task, sha: str) -> str:
        for event in reversed(self.store.events(task_id=task.id, limit=5000)):
            if event.type == "tests_passed" and event.payload.get("sha") == sha:
                return str(event.payload.get("output_tail") or "")
        return ""

    def _gate(self, run: Run, task: Task, agents: AgentSet) -> GateDecision:
        sha = task.head_sha or ""
        repo = self._project_repo(run)
        return evaluate_run_gate(
            run=run,
            sha=sha,
            branch_tip=repo.try_rev_parse(f"refs/heads/{task.branch}"),
            tests=self.store.test_executions(task_id=task.id, sha=sha),
            reviews=self.store.reviews(task_id=task.id, sha=sha),
            binding_local_reviewers=binding_local_reviewers(
                run.settings, load_assessments(self.data_dir)
            ),
        )


def independence(worker_harness: str, reviewer_harness: str) -> str:
    return "same-provider" if worker_harness == reviewer_harness else "separate-provider"


def _log_tail(record: TestRecord, chars: int = 3000) -> str:
    """The end of a stored test log (used when the output is no longer in memory)."""
    if not record.log_path:
        return ""
    try:
        return Path(record.log_path).read_text(encoding="utf-8", errors="replace")[-chars:]
    except OSError:
        return ""


def _reload_wanted(reviews: Sequence[ReviewRecord]) -> tuple[str, ...]:
    """Context the reviewer asked for, if AIDO has not provided it yet for this commit.

    Only an approval without complete context is worth a second call (findings stand on their
    own); one reload per commit bounds the cost.
    """
    if len(reviews) != 1:
        return ()
    latest = reviews[0]
    blocking = [f for f in latest.findings if f.severity in BLOCKING_SEVERITIES]
    if latest.verdict is Verdict.APPROVED and latest.context_complete is False and not blocking:
        return latest.missing_context
    return ()
