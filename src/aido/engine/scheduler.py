"""The deterministic orchestrator.

``Orchestrator.tick(run_id)`` performs at most one step of one run, chosen
only from persisted state:

    queued -> implementing -> testing -> reviewing -> approved -> integrating
           -> integrated -> completed
    reviewing/testing -> changes_requested -> correcting -> testing -> ...

Every step re-reads its inputs, does its side effect (agent call, Git, tests)
and then records the outcome with a compare-and-set status transition plus
events. A step interrupted by a crash or stop is simply repeated: worker
calls continue on the existing worktree, commits and fast-forwards are
detected from the actual Git state, and a finished agent call (``done``) is
never started again. No AI output decides what runs next.
"""

from __future__ import annotations

import logging
import threading
import uuid
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from aido.agents.base import AgentError, Reviewer, ReviewRequest, Worker, WorkerRequest
from aido.agents.limits import backoff_delay
from aido.agents.process import api_key_violations
from aido.engine.gate import GateDecision, dedupe, evaluate_gate
from aido.engine.testrun import TestRunner
from aido.engine.window import next_window_start, within_window
from aido.git.repo import GitError, GitRepo
from aido.models import (
    DONE_TASK_STATUSES,
    LIMIT_CATEGORIES,
    USER_ACTION_CATEGORIES,
    ErrorCategory,
    Finding,
    ProjectSettings,
    Run,
    RunControl,
    RunLimits,
    RunState,
    Task,
    TaskStatus,
)
from aido.storage.engine import ConflictError, EngineStore, EventIn, NotFoundError

logger = logging.getLogger("aido.engine")

MAX_PLAUSIBLE_RESET = timedelta(days=8)
REQUIRED_ROLES = {"single-review": ("reviewer",)}


class RunStartError(Exception):
    """A run cannot be started; the message is safe to show to the user."""


@dataclass(frozen=True)
class AgentSet:
    worker: Worker
    reviewer: Reviewer


AgentFactory = Callable[[ProjectSettings], AgentSet]
GitFactory = Callable[[Path], GitRepo]
Clock = Callable[[], datetime]


def _utcnow() -> datetime:
    return datetime.now(UTC).replace(microsecond=0)


class Orchestrator:
    def __init__(
        self,
        *,
        store: EngineStore,
        data_dir: Path,
        test_commands: Mapping[str, Sequence[str]],
        agents: AgentFactory,
        test_runner: TestRunner,
        git: GitFactory,
        allow_real_agent_calls: bool,
        clock: Clock = _utcnow,
        login_check: Callable[[AgentSet, Path], None] | None = None,
    ) -> None:
        self.store = store
        self.data_dir = data_dir
        self.test_commands = test_commands
        self._agents = agents
        self._tests = test_runner
        self._git = git
        self._allow_real = allow_real_agent_calls
        self._clock = clock
        self._login_check = login_check

    # --- run lifecycle (called from API/CLI) -------------------------------

    def start_run(self, project_id: str, limits: RunLimits | None = None) -> Run:
        limits = limits or RunLimits()
        settings, version = self.store.get_settings(project_id)
        project_path = Path(self.store.project_path(project_id))
        self._preflight(settings, project_path)
        if self.store.open_run_for_project(project_id) is not None:
            raise RunStartError("this project already has an open run")
        repo = self._git(project_path)
        try:
            base_branch = settings.base_branch or repo.current_branch()
            if not base_branch:
                raise RunStartError("the repository has no checked-out branch; set base_branch")
            base_sha = repo.rev_parse(f"refs/heads/{base_branch}")
            base_sha, continued = self._continuation_base(project_id, repo, base_sha)
        except GitError as exc:
            raise RunStartError(f"cannot read the base branch: {exc}") from exc
        now = self._clock()
        run_id = now.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:4]
        integration = f"aido/integration/{run_id}"
        try:
            run = self.store.create_run(
                project_id,
                settings=settings,
                settings_version=version,
                limits=limits,
                base_branch=base_branch,
                base_sha=base_sha,
                integration_branch=integration,
                run_id=run_id,
                now=now,
            )
        except ConflictError as exc:
            raise RunStartError(str(exc)) from exc
        try:
            repo.create_branch(integration, base_sha)
        except GitError as exc:
            self.store.update_run(
                run.id,
                state=RunState.CANCELLED,
                finished_at=now,
                state_reason=f"integration branch could not be created: {exc}",
            )
            raise RunStartError(f"cannot create {integration}: {exc}") from exc
        if continued:
            self.store.add_event(
                project_id,
                EventIn(
                    "run_continues",
                    f"{integration} starts from the previous integration head {base_sha[:12]}, "
                    f"which is not yet merged into {base_branch}",
                ),
                run_id=run.id,
            )
        self._checkpoint(run.id, None, "select next ready task")
        return run

    def control(self, run_id: str, action: str) -> Run:
        run = self.store.get_run(run_id)
        if not run.is_open:
            raise ConflictError("the run is already finished")
        now = self._clock()
        if action == "pause":
            return self.store.update_run(
                run_id,
                control=RunControl.PAUSE,
                events=[
                    EventIn(
                        "pause_requested", "pause requested; takes effect after the current step"
                    )
                ],
            )
        if action == "stop-after-current":
            return self.store.update_run(
                run_id,
                control=RunControl.STOP_AFTER_CURRENT,
                events=[
                    EventIn("stop_after_current_requested", "stop requested after the current task")
                ],
            )
        if action == "stop":
            return self.store.update_run(
                run_id,
                control=RunControl.STOP_NOW,
                events=[
                    EventIn(
                        "stop_requested",
                        "stop now requested; the running step is "
                        "cancelled and will be repeated on resume",
                    )
                ],
            )
        if action == "resume":
            if run.state is RunState.RUNNING and run.control is RunControl.NONE:
                return run
            return self.store.update_run(
                run_id,
                state=RunState.RUNNING,
                control=RunControl.NONE,
                resume_at=None,
                state_reason="resumed by user",
                events=[EventIn("run_resumed", f"resumed by user (was {run.state})")],
            )
        if action == "close":
            if run.state is RunState.RUNNING and run.active_task_id:
                raise ConflictError("stop or pause the run before closing it")
            if run.active_task_id:
                task = self.store.get_task(run.active_task_id)
                if task.status not in DONE_TASK_STATUSES and task.status not in (
                    TaskStatus.BLOCKED,
                    TaskStatus.QUEUED,
                ):
                    self.store.transition_task(
                        task.id,
                        task.status,
                        TaskStatus.BLOCKED,
                        run_id=run_id,
                        status_reason="run closed by user before the task finished; "
                        "re-queue it to start a fresh attempt",
                        events=[EventIn("task_blocked", f"{task.key} blocked: run closed")],
                    )
            run = self.store.update_run(
                run_id,
                state=RunState.CANCELLED,
                control=RunControl.NONE,
                active_task_id=None,
                finished_at=now,
                state_reason="closed by user",
                events=[EventIn("run_closed", "run closed by user")],
            )
            self._write_report(run)
            return run
        raise ValueError(f"unknown action {action!r}")

    def recover(self) -> None:
        """After a scheduler restart: calls left running were interrupted by the crash."""
        for call in self.store.interrupt_running_calls(self._clock()):
            try:
                task = self.store.get_task(call.task_id)
            except NotFoundError:
                continue
            self.store.add_technical_retry(call.task_id)
            self.store.add_event(
                task.project_id,
                EventIn(
                    "call_interrupted",
                    f"{task.key}: {call.role} call was interrupted by a scheduler restart; "
                    "the step will be repeated from the persisted Git state",
                    dedup_key=f"interrupted:{call.id}",
                ),
                run_id=call.run_id,
                task_id=call.task_id,
            )

    # --- scheduling ----------------------------------------------------------

    def tick(self, run_id: str, cancel: threading.Event | None = None) -> bool:
        """Perform at most one step of ``run_id``; return True if anything changed."""
        cancel = cancel or threading.Event()
        run = self.store.get_run(run_id)
        if not run.is_open:
            return False
        now = self._clock()
        if run.control is RunControl.STOP_NOW:
            self.store.update_run(
                run.id,
                state=RunState.STOPPED,
                control=RunControl.NONE,
                state_reason="stopped by user",
                events=[EventIn("run_stopped", "run stopped by user")],
            )
            return True
        if run.state in (RunState.PAUSED, RunState.STOPPED, RunState.NEEDS_USER):
            return False
        if run.resume_at is not None and now < run.resume_at:
            return False
        if run.control is RunControl.PAUSE:
            self.store.update_run(
                run.id,
                state=RunState.PAUSED,
                control=RunControl.NONE,
                state_reason="paused by user",
                events=[EventIn("run_paused", "run paused at a safe checkpoint")],
            )
            return True
        if run.state in (RunState.WAITING_LIMIT, RunState.WAITING_WINDOW) or run.resume_at:
            run = self.store.update_run(
                run.id,
                state=RunState.RUNNING,
                resume_at=None,
                events=[EventIn("run_continues", f"continuing after {run.state}")],
            )

        if run.active_task_id is None:
            return self._between_tasks(run, now)
        task = self.store.get_task(run.active_task_id)
        try:
            self._step(run, task, cancel)
        except AgentError as exc:
            self._agent_failure(run, task, exc)
        except GitError as exc:
            logger.warning("git error in %s: %s (%s)", task.key, exc, exc.detail)
            self._technical_failure(run, task, f"Git: {exc}")
        except ConflictError as exc:
            # Someone else changed the task meanwhile; re-read on the next tick.
            logger.info("state changed concurrently for %s: %s", task.key, exc)
        return True

    def _step(self, run: Run, task: Task, cancel: threading.Event) -> None:
        match task.status:
            case TaskStatus.IMPLEMENTING:
                self._worker_step(run, task, cancel, "implement")
            case TaskStatus.CORRECTING:
                self._worker_step(run, task, cancel, "correct")
            case TaskStatus.TESTING:
                self._test_step(run, task, cancel)
            case TaskStatus.REVIEWING:
                self._review_step(run, task, cancel)
            case TaskStatus.CHANGES_REQUESTED:
                self._start_correction(run, task)
            case TaskStatus.APPROVED:
                self._approved_step(run, task)
            case TaskStatus.INTEGRATING:
                self._integrate_step(run, task)
            case TaskStatus.INTEGRATED:
                self._complete_step(run, task)
            case _:
                # Task left the run (blocked, cancelled, completed): free the slot.
                self.store.update_run(run.id, active_task_id=None)
        self._checkpoint(run.id, self.store.get_task(task.id), None)

    def _between_tasks(self, run: Run, now: datetime) -> bool:
        if run.control is RunControl.STOP_AFTER_CURRENT:
            self.store.update_run(
                run.id,
                state=RunState.STOPPED,
                control=RunControl.NONE,
                state_reason="stopped after the current task",
                events=[EventIn("run_stopped", "stopped after the current task as requested")],
            )
            return True
        limits = run.limits
        reason = None
        if limits.max_tasks is not None and run.tasks_completed >= limits.max_tasks:
            reason = f"maximum of {limits.max_tasks} task(s) reached"
        elif limits.max_duration_minutes is not None and now - run.started_at >= timedelta(
            minutes=limits.max_duration_minutes
        ):
            reason = f"maximum run time of {limits.max_duration_minutes} min reached"
        elif limits.deadline is not None and now >= limits.deadline:
            reason = "deadline reached"
        if reason:
            self._finish(run, RunState.COMPLETED, reason)
            return True
        if not within_window(now, limits.window_start, limits.window_end, limits.timezone):
            resume = next_window_start(now, limits.window_start or "00:00", limits.timezone)
            self.store.update_run(
                run.id,
                state=RunState.WAITING_WINDOW,
                resume_at=resume,
                state_reason=f"outside the time window; next start {resume.isoformat()}",
                events=[
                    EventIn(
                        "waiting_window",
                        f"outside the time window {limits.window_start}-{limits.window_end} "
                        f"({limits.timezone}); no new task until {resume.isoformat()}",
                        dedup_key=f"{run.id}:window:{resume.isoformat()}",
                    )
                ],
            )
            return True
        task = self.next_ready_task(run.project_id)
        if task is None:
            waiting = [
                t.key
                for t in self.store.list_tasks(run.project_id)
                if t.status is TaskStatus.QUEUED
            ]
            reason = "all executable tasks are done"
            if waiting:
                reason += "; waiting on blocked dependencies or locked: " + ", ".join(waiting)
            self._finish(run, RunState.COMPLETED, reason)
            return True
        self._start_task(run, task)
        return True

    def next_ready_task(self, project_id: str) -> Task | None:
        tasks = self.store.list_tasks(project_id)
        status = {t.id: t.status for t in tasks}
        for task in tasks:  # already ordered by priority, position
            if task.status is not TaskStatus.QUEUED or task.locked:
                continue
            if all(status.get(dep) in DONE_TASK_STATUSES for dep in task.depends_on):
                return task
        return None

    def ready_task_ids(self, project_id: str) -> set[str]:
        tasks = self.store.list_tasks(project_id)
        status = {t.id: t.status for t in tasks}
        return {
            t.id
            for t in tasks
            if t.status is TaskStatus.QUEUED
            and not t.locked
            and all(status.get(dep) in DONE_TASK_STATUSES for dep in t.depends_on)
        }

    # --- steps ----------------------------------------------------------------

    def _start_task(self, run: Run, task: Task) -> None:
        attempt = task.attempt + 1
        slug = task.key.lower()
        branch = f"aido/task/{slug}-{run.id}-a{attempt}"
        worktree = self.data_dir / "worktrees" / run.project_id / f"{slug}-{run.id}-a{attempt}"
        repo = self._project_repo(run)
        if repo.branch_exists(branch):
            # A crash happened after Git created it; reuse instead of creating twice.
            if not (worktree / ".git").exists():
                repo.add_existing_branch_worktree(worktree, branch)
        else:
            repo.add_worktree(worktree, branch, run.integration_sha)
        self.store.transition_task(
            task.id,
            TaskStatus.QUEUED,
            TaskStatus.IMPLEMENTING,
            run_id=run.id,
            run_updates={"active_task_id": task.id},
            attempt=attempt,
            correction_rounds=0,
            technical_retries=0,
            branch=branch,
            worktree_path=str(worktree),
            base_sha=run.integration_sha,
            head_sha=None,
            feedback=None,
            status_reason=None,
            events=[
                EventIn(
                    "task_started",
                    f"{task.key} started automatically: highest-priority ready task; "
                    f"branch {branch} from {run.integration_sha[:12]}",
                    dedup_key=f"{task.id}:{run.id}:a{attempt}:started",
                    payload={"branch": branch, "base_sha": run.integration_sha},
                )
            ],
        )

    def _worker_step(self, run: Run, task: Task, cancel: threading.Event, kind: str) -> None:
        agents = self._agents(run.settings)
        worker = agents.worker
        role = "worker"
        calls = [
            c
            for c in self.store.list_agent_calls(task_id=task.id)
            if c.role == role and c.idempotency_key.startswith(f"{task.id}:a{task.attempt}:")
        ]
        if not any(c.status == "done" for c in calls):
            log = self._log_path(run, task, f"worker-n{len(calls) + 1}")
            call, created = self.store.start_agent_call(
                run_id=run.id,
                task_id=task.id,
                idempotency_key=f"{task.id}:a{task.attempt}:{role}:n{len(calls) + 1}",
                role=role,
                harness=worker.harness,
                requested_model=run.settings.worker_model,
                effort=run.settings.worker_effort,
                log_path=str(log),
            )
            if not created:
                return
            self._event(
                run,
                task,
                f"{role}_started",
                f"{task.key}: {worker.harness} {kind} attempt {task.attempt} started "
                f"(model {run.settings.worker_model}, effort {run.settings.worker_effort})",
            )
            argv = self.test_commands.get(run.settings.test_command_id or "")
            request = WorkerRequest(
                task_key=task.key,
                title=task.title,
                description=task.description,
                acceptance=task.acceptance,
                worktree=Path(task.worktree_path or ""),
                branch=task.branch or "",
                attempt=task.attempt,
                kind=kind,
                feedback=tuple(task.feedback or ()),
                test_command=tuple(argv) if argv else None,
                model=run.settings.worker_model,
                effort=run.settings.worker_effort,
                timeout_seconds=run.settings.worker_timeout_minutes * 60,
                log_path=log,
                cancel=cancel,
            )
            try:
                result = worker.implement(request)
            except AgentError as exc:
                self.store.finish_agent_call(
                    call.id,
                    status="cancelled" if exc.category is ErrorCategory.CANCELLED else "failed",
                    session_id=exc.session_id,
                    error_category=exc.category.value,
                    error_detail=f"{exc}\n{exc.detail or ''}",
                )
                raise
            self.store.finish_agent_call(
                call.id,
                status="done",
                observed_model=result.observed_model,
                session_id=result.session_id,
            )
            self._event(
                run,
                task,
                f"{role}_finished",
                f"{task.key}: worker finished attempt {task.attempt}",
                payload={"summary": result.summary[:2000], "session_id": result.session_id},
            )
        self._commit_worker_result(run, task, kind)

    def _commit_worker_result(self, run: Run, task: Task, kind: str) -> None:
        worktree = self._task_repo(run, task)
        if worktree.current_branch() != task.branch:
            self._block(run, task, f"the worker left branch {task.branch}; refusing to continue")
            return
        previous = task.head_sha or task.base_sha or ""
        commit = worktree.commit_all(
            f"aido({task.key}): {task.title} [{kind} attempt {task.attempt}]"
        )
        head = commit.sha
        if head == previous:
            self._block(
                run,
                task,
                "the worker produced no changes"
                + (" for the requested corrections" if kind == "correct" else ""),
            )
            return
        if not worktree.is_ancestor(task.base_sha or "", head):
            self._block(run, task, "the task branch no longer contains its base commit")
            return
        self.store.add_revision(
            task_id=task.id,
            run_id=run.id,
            attempt=task.attempt,
            kind=kind,
            base_sha=previous,
            head_sha=head,
            branch=task.branch or "",
        )
        self.store.transition_task(
            task.id,
            task.status,
            TaskStatus.TESTING,
            run_id=run.id,
            head_sha=head,
            technical_retries=0,
            events=[
                EventIn(
                    "commit_recorded",
                    f"{task.key}: attempt {task.attempt} is commit {head}"
                    + ("" if commit.created else " (committed by the worker)"),
                    dedup_key=f"{task.id}:a{task.attempt}:commit",
                    payload={"sha": head, "files": worktree.changed_files(previous, head)[:200]},
                )
            ],
        )

    def _test_step(self, run: Run, task: Task, cancel: threading.Event) -> None:
        command_id = run.settings.test_command_id
        argv = self.test_commands.get(command_id or "")
        if not command_id or not argv:
            self._block(run, task, "no approved test command is configured for this project")
            return
        if not run.settings.trusted_local_code:
            self._block(
                run,
                task,
                "tests would execute agent-written code, but the project is not marked as "
                "trusted local code (no verified isolation is available)",
            )
            return
        sha = task.head_sha or ""
        repo = self._project_repo(run)
        if repo.try_rev_parse(f"refs/heads/{task.branch}") != sha:
            self._block(run, task, f"branch {task.branch} moved away from {sha}")
            return
        checkout = self.data_dir / "checkouts" / task.id / f"test-a{task.attempt}"
        self._fresh_checkout(repo, checkout, sha)
        log = self._log_path(run, task, "tests")
        self._event(run, task, "tests_started", f"{task.key}: running {command_id} on {sha}")
        try:
            outcome = self._tests.run(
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
        self.store.add_test_execution(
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
        )
        if outcome.status == "passed":
            self.store.transition_task(
                task.id,
                TaskStatus.TESTING,
                TaskStatus.REVIEWING,
                run_id=run.id,
                events=[
                    EventIn(
                        "tests_passed",
                        f"{task.key}: {command_id} passed on {sha}",
                        dedup_key=f"{task.id}:{sha}:tests_passed",
                    )
                ],
            )
            return
        if outcome.status == "error":
            self._block(run, task, f"the test command could not be started: {outcome.output_tail}")
            return
        finding = Finding(
            severity="high",
            file="",
            line=None,
            title=f"approved test command '{command_id}' {outcome.status} "
            f"(exit code {outcome.exit_code})",
            explanation="Output (last lines):\n" + outcome.output_tail[-3000:],
        )
        self._event(
            run, task, "tests_failed", f"{task.key}: {command_id} {outcome.status} on {sha}"
        )
        self._request_changes(run, task, [finding], source="tests")

    def _review_step(self, run: Run, task: Task, cancel: threading.Event) -> None:
        agents = self._agents(run.settings)
        reviewer = agents.reviewer
        sha = task.head_sha or ""
        repo = self._project_repo(run)
        if repo.try_rev_parse(f"refs/heads/{task.branch}") != sha:
            self._block(run, task, f"branch {task.branch} moved away from the reviewed commit")
            return
        existing = [
            r
            for r in self.store.reviews(task_id=task.id, sha=sha)
            if r.reviewer_role == reviewer.role and r.settings_version == run.settings_version
        ]
        if not existing:
            calls = [
                c
                for c in self.store.list_agent_calls(task_id=task.id)
                if c.role == reviewer.role
                and c.idempotency_key.startswith(f"{task.id}:a{task.attempt}:")
            ]
            log = self._log_path(run, task, f"review-n{len(calls) + 1}")
            call, created = self.store.start_agent_call(
                run_id=run.id,
                task_id=task.id,
                idempotency_key=f"{task.id}:a{task.attempt}:{reviewer.role}:n{len(calls) + 1}",
                role=reviewer.role,
                harness=reviewer.harness,
                requested_model=run.settings.reviewer_model,
                effort=run.settings.reviewer_effort,
                log_path=str(log),
            )
            if not created:
                return
            checkout = self.data_dir / "checkouts" / task.id / f"review-a{task.attempt}"
            self._fresh_checkout(repo, checkout, sha)
            diff, truncated = repo.diff(task.base_sha or "", sha)
            tests = self.store.test_executions(task_id=task.id, sha=sha)
            test_summary = (
                f"{tests[-1].command_id}: {tests[-1].status} (exit code {tests[-1].exit_code})"
                if tests
                else "no test run recorded"
            )
            previous = [
                f
                for r in self.store.reviews(task_id=task.id)
                if r.reviewed_sha != sha
                for f in r.findings
            ]
            self._event(
                run,
                task,
                "review_started",
                f"{task.key}: independent review of {sha} by {reviewer.harness} "
                f"(model {run.settings.reviewer_model}, effort {run.settings.reviewer_effort})",
            )
            request = ReviewRequest(
                task_key=task.key,
                title=task.title,
                description=task.description,
                acceptance=task.acceptance,
                checkout=checkout,
                base_sha=task.base_sha or "",
                sha=sha,
                diff=diff,
                diff_truncated=truncated,
                attempt=task.attempt,
                test_summary=test_summary,
                previous_findings=tuple(dedupe(previous)[-30:]),
                model=run.settings.reviewer_model,
                effort=run.settings.reviewer_effort,
                timeout_seconds=run.settings.reviewer_timeout_minutes * 60,
                log_path=log,
                work_dir=self.data_dir / "checkouts" / task.id / f"review-a{task.attempt}-io",
                cancel=cancel,
            )
            try:
                result = reviewer.review(request)
            except AgentError as exc:
                self.store.finish_agent_call(
                    call.id,
                    status="cancelled" if exc.category is ErrorCategory.CANCELLED else "failed",
                    session_id=exc.session_id,
                    error_category=exc.category.value,
                    error_detail=f"{exc}\n{exc.detail or ''}",
                )
                raise
            finally:
                repo.remove_worktree(checkout)
            self.store.finish_agent_call(
                call.id,
                status="done",
                observed_model=result.observed_model,
                session_id=result.session_id,
            )
            self.store.add_review(
                task_id=task.id,
                run_id=run.id,
                attempt=task.attempt,
                reviewer_role=reviewer.role,
                harness=reviewer.harness,
                requested_model=run.settings.reviewer_model,
                observed_model=result.observed_model,
                effort=run.settings.reviewer_effort,
                session_id=result.session_id,
                reviewed_sha=sha,
                verdict=result.verdict,
                summary=result.summary,
                findings=result.findings,
                profile=run.settings.review_profile,
                settings_version=run.settings_version,
            )
            self._event(
                run,
                task,
                "review_recorded",
                f"{task.key}: {reviewer.harness} verdict {result.verdict} for {sha} "
                f"with {len(result.findings)} finding(s)",
                payload={"summary": result.summary[:2000]},
            )
        decision = self._gate(run, task, agents)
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
                    )
                ],
            )
        elif decision.outcome == "changes_requested":
            self._request_changes(run, task, list(decision.findings), source="review")
        elif decision.outcome == "pending":
            self._technical_failure(run, task, "; ".join(decision.reasons))
        else:
            self._block(run, task, "; ".join(decision.reasons))

    def _gate(self, run: Run, task: Task, agents: AgentSet) -> GateDecision:
        sha = task.head_sha or ""
        repo = self._project_repo(run)
        return evaluate_gate(
            sha=sha,
            branch_tip=repo.try_rev_parse(f"refs/heads/{task.branch}"),
            test_command_id=run.settings.test_command_id,
            tests=self.store.test_executions(task_id=task.id, sha=sha),
            reviews=self.store.reviews(task_id=task.id, sha=sha),
            required_roles=REQUIRED_ROLES[run.settings.review_profile],
            agent_mode=run.settings.agent_mode,
            worker_harness=agents.worker.harness,
            settings_version=run.settings_version,
        )

    def _request_changes(
        self, run: Run, task: Task, findings: list[Finding], *, source: str
    ) -> None:
        findings = dedupe(findings)
        sha = task.head_sha or ""
        limit = run.settings.max_correction_rounds
        if task.correction_rounds >= limit:
            self._block(
                run,
                task,
                f"{source} still not passing for {sha} after {task.correction_rounds} "
                f"correction round(s) (limit {limit})",
                feedback=findings,
            )
            return
        self.store.transition_task(
            task.id,
            task.status,
            TaskStatus.CHANGES_REQUESTED,
            run_id=run.id,
            feedback=findings,
            events=[
                EventIn(
                    "changes_requested",
                    f"{task.key}: {len(findings)} finding(s) from {source} on {sha}; one "
                    f"consolidated correction will follow (round {task.correction_rounds + 1} "
                    f"of {limit})",
                    dedup_key=f"{task.id}:{sha}:changes_requested",
                    payload={"findings": [f.model_dump() for f in findings]},
                )
            ],
        )

    def _start_correction(self, run: Run, task: Task) -> None:
        attempt = task.attempt + 1
        self.store.transition_task(
            task.id,
            TaskStatus.CHANGES_REQUESTED,
            TaskStatus.CORRECTING,
            run_id=run.id,
            attempt=attempt,
            correction_rounds=task.correction_rounds + 1,
            technical_retries=0,
            events=[
                EventIn(
                    "correction_started",
                    f"{task.key}: correction round {task.correction_rounds + 1} started "
                    f"automatically with {len(task.feedback or [])} consolidated finding(s)",
                    dedup_key=f"{task.id}:a{attempt}:correction_started",
                )
            ],
        )

    def _approved_step(self, run: Run, task: Task) -> None:
        decision = self._gate(run, task, self._agents(run.settings))
        if decision.outcome != "approved":
            self._block(run, task, "gate re-check failed: " + "; ".join(decision.reasons))
            return
        self.store.transition_task(
            task.id,
            TaskStatus.APPROVED,
            TaskStatus.INTEGRATING,
            run_id=run.id,
            events=[
                EventIn(
                    "integration_started",
                    f"{task.key}: integrating {task.head_sha} into {run.integration_branch}",
                    dedup_key=f"{task.id}:{task.head_sha}:integration_started",
                )
            ],
        )

    def _integrate_step(self, run: Run, task: Task) -> None:
        repo = self._project_repo(run)
        sha = task.head_sha or ""
        current = repo.try_rev_parse(f"refs/heads/{run.integration_branch}")
        if current != sha:
            if current != run.integration_sha:
                self._block(
                    run,
                    task,
                    f"{run.integration_branch} is at {current}, expected "
                    f"{run.integration_sha}; refusing to integrate",
                )
                return
            if not repo.is_ancestor(run.integration_sha, sha):
                self._block(
                    run,
                    task,
                    f"{sha} is not a fast-forward of {run.integration_branch}; a manual merge "
                    "is required",
                )
                return
            repo.fast_forward_branch(run.integration_branch, sha, run.integration_sha)
        self.store.transition_task(
            task.id,
            TaskStatus.INTEGRATING,
            TaskStatus.INTEGRATED,
            run_id=run.id,
            run_updates={"integration_sha": sha},
            integrated_sha=sha,
            events=[
                EventIn(
                    "integrated",
                    f"{task.key}: {run.integration_branch} fast-forwarded to the approved, "
                    f"tested commit {sha} ({run.base_branch} unchanged)",
                    dedup_key=f"{task.id}:{sha}:integrated",
                    payload={"branch": run.integration_branch, "sha": sha},
                )
            ],
        )

    def _complete_step(self, run: Run, task: Task) -> None:
        self.store.transition_task(
            task.id,
            TaskStatus.INTEGRATED,
            TaskStatus.COMPLETED,
            run_id=run.id,
            run_updates={"active_task_id": None, "tasks_completed": run.tasks_completed + 1},
            status_reason=f"integrated as {task.integrated_sha}",
            events=[
                EventIn(
                    "task_completed",
                    f"{task.key} completed after {task.correction_rounds} correction round(s)",
                    dedup_key=f"{task.id}:{run.id}:completed",
                )
            ],
        )
        if task.worktree_path:
            try:
                self._project_repo(run).remove_worktree(Path(task.worktree_path))
            except GitError:
                logger.info("could not remove worktree of %s", task.key)

    # --- failures ---------------------------------------------------------------

    def _block(
        self, run: Run, task: Task, reason: str, feedback: list[Finding] | None = None
    ) -> None:
        fields: dict[str, object] = {"status_reason": reason}
        if feedback is not None:
            fields["feedback"] = feedback
        self.store.transition_task(
            task.id,
            task.status,
            TaskStatus.BLOCKED,
            run_id=run.id,
            run_updates={"active_task_id": None},
            events=[
                EventIn(
                    "task_blocked",
                    f"{task.key} blocked: {reason}",
                    dedup_key=f"{task.id}:a{task.attempt}:{task.status}:blocked",
                )
            ],
            **fields,  # type: ignore[arg-type]
        )

    def _technical_failure(self, run: Run, task: Task, message: str) -> None:
        limit = run.settings.max_technical_retries
        if task.technical_retries >= limit:
            self._block(run, task, f"technical failure after {limit} retries: {message}")
            return
        delay = backoff_delay(ErrorCategory.UNKNOWN, task.technical_retries)
        resume = self._clock() + delay
        self.store.transition_task(
            task.id,
            task.status,
            task.status,
            run_id=run.id,
            run_updates={"resume_at": resume, "state_reason": f"retrying: {message[:300]}"},
            technical_retries=task.technical_retries + 1,
            events=[
                EventIn(
                    "technical_retry",
                    f"{task.key}: {message[:500]}; technical retry "
                    f"{task.technical_retries + 1}/{limit} at {resume.isoformat()} "
                    "(does not count as a correction round)",
                )
            ],
        )

    def _agent_failure(self, run: Run, task: Task, exc: AgentError) -> None:
        category = exc.category
        if category is ErrorCategory.CANCELLED:
            current = self.store.get_run(run.id)
            if current.control is RunControl.STOP_NOW:
                self.store.update_run(
                    run.id,
                    state=RunState.STOPPED,
                    control=RunControl.NONE,
                    state_reason=f"stopped by user during {task.status} of {task.key}",
                    events=[
                        EventIn(
                            "run_stopped",
                            f"stopped by user; {task.key} stays in {task.status}, the step "
                            "is repeated on resume",
                        )
                    ],
                )
            return
        if category in LIMIT_CATEGORIES:
            now = self._clock()
            reset = exc.reset_at
            observed = reset is not None and now < reset < now + MAX_PLAUSIBLE_RESET
            if not observed:
                waits = sum(
                    1
                    for c in self.store.list_agent_calls(task_id=task.id)
                    if c.error_category in {cat.value for cat in LIMIT_CATEGORIES}
                )
                reset = now + backoff_delay(category, max(waits - 1, 0))
            source = "reset time reported by the CLI" if observed else "conservative backoff"
            label = "weekly limit" if category is ErrorCategory.WEEKLY_LIMIT else "usage limit"
            self.store.update_run(
                run.id,
                state=RunState.WAITING_LIMIT,
                resume_at=reset,
                state_reason=f"{label} ({'reported' if observed else 'unknown, backoff'}) "
                f"until {reset.isoformat()}",
                events=[
                    EventIn(
                        "waiting_limit",
                        f"{task.key}: {label} hit during {task.status}; no agent calls until "
                        f"{reset.isoformat()} "
                        f"({source}); the step resumes from the saved state",
                        payload={"category": category.value, "observed": observed},
                    )
                ],
            )
            self._checkpoint(run.id, task, f"resume {task.status} after {reset.isoformat()}")
            return
        if category in USER_ACTION_CATEGORIES:
            self.store.update_run(
                run.id,
                state=RunState.NEEDS_USER,
                state_reason=str(exc),
                events=[
                    EventIn(
                        "needs_user",
                        f"{task.key}: {exc} - fix this, then press Resume",
                        payload={"category": category.value},
                    )
                ],
            )
            return
        self._technical_failure(run, task, f"{category}: {exc}")

    # --- helpers --------------------------------------------------------------

    def _preflight(self, settings: ProjectSettings, project_path: Path) -> None:
        if not settings.test_command_id or settings.test_command_id not in self.test_commands:
            raise RunStartError(
                "choose an approved test command in the project settings first "
                "(tests are mandatory for approval)"
            )
        if not settings.trusted_local_code:
            raise RunStartError(
                "the project must be marked as trusted local code: tests run agent-written "
                "code on this computer without verified isolation"
            )
        if settings.agent_mode == "real":
            if not self._allow_real:
                raise RunStartError(
                    "real agent calls are disabled; set allow_real_agent_calls: true in config.yaml"
                )
            if names := api_key_violations():
                raise RunStartError(
                    "refusing real agent runs while " + ", ".join(names) + " is set "
                    "(subscription logins only; no paid API usage)"
                )
            if self._login_check is not None:
                try:
                    self._login_check(self._agents(settings), project_path)
                except AgentError as exc:
                    raise RunStartError(f"login check failed: {exc}") from exc

    def _continuation_base(self, project_id: str, repo: GitRepo, base_sha: str) -> tuple[str, bool]:
        """Start from the previous run's integration head if it is not merged yet."""
        previous = self.store.last_finished_run(project_id)
        if previous is None or previous.integration_sha == previous.base_sha:
            return base_sha, False
        head = repo.try_rev_parse(f"refs/heads/{previous.integration_branch}")
        if head is None or repo.is_ancestor(head, base_sha):
            return base_sha, False
        if not repo.is_ancestor(base_sha, head):
            # The base branch moved independently; continuing would hide its new commits.
            raise RunStartError(
                f"{previous.integration_branch} holds integrated work that is not on the base "
                "branch, and the base branch has new commits; merge one into the other first"
            )
        return head, True

    def _finish(self, run: Run, state: RunState, reason: str) -> None:
        run = self.store.update_run(
            run.id,
            state=state,
            control=RunControl.NONE,
            finished_at=self._clock(),
            state_reason=reason,
            events=[EventIn("run_finished", f"run {state}: {reason}")],
        )
        self._checkpoint(run.id, None, "none (run finished)")
        self._write_report(run)

    def _write_report(self, run: Run) -> None:
        from aido.engine.report import write_report

        try:
            write_report(self.store, run.id, self.data_dir / "reports")
        except OSError as exc:
            logger.warning("cannot write report for run %s: %s", run.id, exc)

    def _checkpoint(self, run_id: str, task: Task | None, next_action: str | None) -> None:
        run = self.store.get_run(run_id)
        payload = {
            "run_state": run.state,
            "integration_branch": run.integration_branch,
            "integration_sha": run.integration_sha,
            "resume_at": run.resume_at.isoformat() if run.resume_at else None,
            "reason": run.state_reason,
        }
        if task is not None:
            payload.update(
                task_id=task.id,
                task_key=task.key,
                task_status=task.status,
                attempt=task.attempt,
                correction_rounds=task.correction_rounds,
                branch=task.branch,
                head_sha=task.head_sha,
            )
            next_action = next_action or _next_action(task)
        payload["next_action"] = next_action or "select next ready task"
        self.store.add_checkpoint(run_id, payload)

    def _event(
        self,
        run: Run,
        task: Task,
        kind: str,
        message: str,
        payload: Mapping[str, object] | None = None,
    ) -> None:
        self.store.add_event(
            run.project_id,
            EventIn(kind, message, payload=dict(payload or {})),
            run_id=run.id,
            task_id=task.id,
        )

    def _project_repo(self, run: Run) -> GitRepo:
        return self._git(Path(self.store.project_path(run.project_id)))

    def _task_repo(self, run: Run, task: Task) -> GitRepo:
        return self._project_repo(run).at(Path(task.worktree_path or ""))

    def _fresh_checkout(self, repo: GitRepo, path: Path, sha: str) -> None:
        if path.exists():
            repo.remove_worktree(path)
        repo.add_detached_worktree(path, sha)

    def _log_path(self, run: Run, task: Task, name: str) -> Path:
        return self.data_dir / "logs" / run.id / f"{task.key}-a{task.attempt}-{name}.log"


def _next_action(task: Task) -> str:
    return {
        TaskStatus.IMPLEMENTING: f"run worker for {task.key} attempt {task.attempt}",
        TaskStatus.CORRECTING: f"run correction for {task.key} attempt {task.attempt}",
        TaskStatus.TESTING: f"run approved tests on {task.head_sha}",
        TaskStatus.REVIEWING: f"independent review of {task.head_sha}",
        TaskStatus.CHANGES_REQUESTED: f"start correction round {task.correction_rounds + 1}",
        TaskStatus.APPROVED: f"re-check gate and integrate {task.head_sha}",
        TaskStatus.INTEGRATING: f"fast-forward integration branch to {task.head_sha}",
        TaskStatus.INTEGRATED: f"mark {task.key} completed",
    }.get(task.status, "select next ready task")
