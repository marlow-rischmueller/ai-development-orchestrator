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

The orchestrator itself is deliberately not an AI agent: coordination
decisions (which task, which step, when to correct, when to stop) are cheap,
reproducible rules. Model calls are spent only where they add value:
implementation, independent review and (on request) planning.
"""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import threading
import time
import uuid
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from aido.agents.base import (
    AgentError,
    Planner,
    Reviewer,
    ReviewRequest,
    Worker,
    WorkerRequest,
)
from aido.agents.limits import backoff_delay
from aido.agents.process import LaunchError, api_key_violations, resolve_command
from aido.agents.rules import rules_for
from aido.engine.gate import GateDecision, dedupe, evaluate_gate
from aido.engine.learning import RoutingService
from aido.engine.quality import check_task, duplicate_issue, near_duplicates
from aido.engine.quota import QuotaPause, precaution
from aido.engine.review_context import ReviewMaterial, build_material, resolve_reload
from aido.engine.routing import Decision, RoutingError
from aido.engine.testrun import SandboxedTestRunner, TestRunner, summarize_output
from aido.engine.window import next_window_start, within_window
from aido.git.repo import GitError, GitRepo
from aido.models import (
    BLOCKING_SEVERITIES,
    DONE_TASK_STATUSES,
    HARNESS_LABELS,
    LIMIT_CATEGORIES,
    USER_ACTION_CATEGORIES,
    ErrorCategory,
    Finding,
    ProjectSettings,
    ReviewRecord,
    Run,
    RunControl,
    RunLimits,
    RunState,
    Task,
    TaskStatus,
    TestRecord,
    Verdict,
)
from aido.sandbox.backend import SandboxError, SandboxSpec, runtime_read_roots
from aido.storage.database import data_operation
from aido.storage.engine import ConflictError, EngineStore, EventIn, NotFoundError

logger = logging.getLogger("aido.engine")

MAX_PLAUSIBLE_RESET = timedelta(days=8)
REQUIRED_ROLES = {"single-review": ("reviewer",)}
SELF_TEST_COMMAND = ("aido", "sandbox-test")
SELF_TEST_ENV = "AIDO_SANDBOX_SPEC"


class QualityStop(Exception):
    """Queued tasks look too large or have no acceptance criteria; the user may confirm once."""

    def __init__(self, message: str, tasks: list[dict[str, Any]]) -> None:
        super().__init__(message)
        self.tasks = tasks


class RunStartError(Exception):
    """A run cannot be started; the message is safe to show to the user."""


@dataclass(frozen=True)
class AgentSet:
    worker: Worker
    reviewer: Reviewer
    planner: Planner | None = None


AgentFactory = Callable[[ProjectSettings], AgentSet]
GitFactory = Callable[[Path], GitRepo]
Clock = Callable[[], datetime]


def _utcnow() -> datetime:
    return datetime.now(UTC).replace(microsecond=0)


def independence(worker_harness: str, reviewer_harness: str) -> str:
    return "same-provider" if worker_harness == reviewer_harness else "separate-provider"


class _StoreChannel:
    """Live delivery of pending user messages into the running worker session."""

    def __init__(self, store: EngineStore, task_id: str, call_id: str) -> None:
        self.store = store
        self.task_id = task_id
        self.call_id = call_id

    def pending(self) -> list[tuple[str, str]]:
        return [
            (m["id"], m["text"])
            for m in self.store.messages(task_id=self.task_id, status="pending")
        ]

    def delivered(self, message_id: str) -> None:
        self.store.mark_message(message_id, "delivered_live", self.call_id)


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
        sandbox: Any = None,  # aido.sandbox.provider.SandboxProvider
        sandbox_runner: TestRunner | None = None,
        catalog: Any = None,  # aido.agents.catalog.ModelCatalog
        self_test_bin: Path | None = None,
        on_run_finished: Callable[[Run], None] | None = None,
        quota_reader: Any = None,  # aido.agents.codex_quota.CodexQuotaReader
        on_task_integrated: Callable[[Run], None] | None = None,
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
        self.sandbox = sandbox
        self._sandbox_runner = sandbox_runner
        self.catalog = catalog
        self._self_test_bin = self_test_bin
        self.on_run_finished = on_run_finished
        self.quota_reader = quota_reader
        self.on_task_integrated = on_task_integrated
        self._stored_codex_quota: object = None
        self.routing = RoutingService(self)
        # Set by the updater while it prepares a switch: no run starts or takes a step.
        self.maintenance: str | None = None
        # Held while new work is admitted (run start, plan start) and while the updater reserves
        # its maintenance window, so the two cannot interleave.
        self.work_lock = threading.Lock()

    def agents_for(self, settings: ProjectSettings) -> AgentSet:
        return self._agents(settings)

    # --- run lifecycle (called from API/CLI) -------------------------------

    def quality_report(self, project_id: str) -> list[dict[str, Any]]:
        """Quality hints for the tasks a run would work on (queued), without a model call."""
        queued = [t for t in self.store.list_tasks(project_id) if t.status is TaskStatus.QUEUED]
        similar = near_duplicates(
            [(t.key, t.title) for t in queued],
            [
                (t.key, t.title)
                for t in self.store.list_tasks(project_id)
                if t.status not in (TaskStatus.QUEUED, TaskStatus.CANCELLED)
            ],
            include_identical=True,
        )
        report = []
        for task in queued:
            _, marker, listed = task.description.partition("Relevante Dateien:")
            first = listed.splitlines()[0] if marker and listed.strip() else ""
            files = len([f for f in first.split(",") if f.strip()])
            size = re.search(r"Geschätzte Größe: ([SML])\b", task.description)
            found = check_task(
                task.title,
                task.description,
                task.acceptance,
                size=size.group(1) if size else None,
                relevant_files=files,
            )
            if task.key in similar:
                found.append(duplicate_issue(similar[task.key]))
            if found:
                report.append(
                    {
                        "key": task.key,
                        "title": task.title,
                        "issues": [
                            {"code": q.code, "level": q.level, "message": q.message} for q in found
                        ],
                    }
                )
        return report

    @data_operation
    def start_run(
        self,
        project_id: str,
        limits: RunLimits | None = None,
        *,
        accept_quality_warnings: bool = False,
    ) -> Run:
        if self.maintenance:
            raise RunStartError(self.maintenance + " Bitte danach erneut starten.")
        limits = limits or RunLimits()
        settings, version = self.store.get_settings(project_id)
        project_path = Path(self.store.project_path(project_id))
        self._preflight(settings, project_path)
        # Protects the subscription quota, so only for real agents (mock runs cost nothing).
        if settings.agent_mode == "real" and not accept_quality_warnings:
            stops = [
                t
                for t in self.quality_report(project_id)
                if any(i["level"] == "stop" for i in t["issues"])
            ]
            if stops:
                raise QualityStop(
                    "Vor dem Start bitte prüfen: "
                    + "; ".join(
                        f"{t['key']}: "
                        + " ".join(i["message"] for i in t["issues"] if i["level"] == "stop")
                        for t in stops
                    ),
                    stops,
                )
        with self.work_lock:
            return self._create_run(project_id, settings, version, limits, project_path)

    def _create_run(
        self,
        project_id: str,
        settings: ProjectSettings,
        version: int,
        limits: RunLimits,
        project_path: Path,
    ) -> Run:
        if self.maintenance:
            raise RunStartError(self.maintenance + " Bitte danach erneut starten.")
        if self.store.open_run_for_project(project_id) is not None:
            raise RunStartError(
                "Für dieses Projekt läuft bereits ein Run. Beenden oder schließen Sie ihn zuerst."
            )
        repo = self._git(project_path)
        try:
            base_branch = settings.base_branch or repo.current_branch()
            if not base_branch:
                raise RunStartError(
                    "Im Repository ist kein Branch ausgecheckt. Bitte in den Einstellungen "
                    "einen Basis-Branch eintragen."
                )
            base_sha = repo.rev_parse(f"refs/heads/{base_branch}")
            base_sha, continued = self._continuation_base(project_id, repo, base_sha)
        except GitError as exc:
            raise RunStartError(f"Der Basis-Branch kann nicht gelesen werden: {exc}") from exc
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
            raise RunStartError(f"{integration} kann nicht angelegt werden: {exc}") from exc
        if continued:
            self.store.add_event(
                project_id,
                EventIn(
                    "run_continues",
                    f"{integration} starts from the previous integration head {base_sha[:12]}, "
                    f"which is not yet merged into {base_branch}",
                    payload={"base_sha": base_sha, "continued": True},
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

    @data_operation
    def recover(self) -> None:
        """After a scheduler restart: calls left running were interrupted by the crash."""
        self._heal_worktrees()
        from aido.engine.checkpoints import reconcile

        try:
            for run_id in reconcile(self):
                logger.warning("finished an interrupted checkpoint restore of run %s", run_id)
        except Exception:  # recovery must never stop the scheduler
            logger.exception("checking for interrupted restores failed")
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
                    payload={"role": call.role, "harness": call.harness},
                ),
                run_id=call.run_id,
                task_id=call.task_id,
            )

    def _heal_worktrees(self, max_age_seconds: float = 600) -> list[str]:
        """Remove stale Git ``index.lock`` files left by a killed process - AIDO's own only.

        Only worktrees below AIDO's data directory qualify (task worktrees and frozen
        checkouts); the user's repository is never touched. A lock younger than
        ``max_age_seconds`` may belong to a running Git and stays.
        """
        healed: list[str] = []
        root = self.data_dir.resolve()
        now = time.time()
        # Task worktrees: worktrees/<project>/<name>; frozen checkouts: checkouts/<task>/<name>.
        markers = [*root.glob("worktrees/*/*/.git"), *root.glob("checkouts/*/*/.git")]
        for marker in markers:
            if not marker.is_file():
                continue
            text = marker.read_text(encoding="utf-8", errors="replace").strip()
            if not text.startswith("gitdir:"):
                continue
            gitdir = Path(text.removeprefix("gitdir:").strip())
            # Only a registered linked worktree: its metadata dir lives in ".../worktrees/" and
            # points back to exactly this marker (never a repository's own index).
            try:
                back = (gitdir / "gitdir").read_text(encoding="utf-8").strip()
            except OSError:
                continue
            if gitdir.parent.name != "worktrees" or Path(back).resolve() != marker.resolve():
                continue
            lock = gitdir / "index.lock"
            try:
                if now - lock.stat().st_mtime < max_age_seconds:
                    continue
                lock.unlink()
            except OSError:
                continue
            healed.append(str(marker.parent))
            logger.warning("removed stale git lock of AIDO worktree %s", marker.parent)
        return healed

    # --- scheduling ----------------------------------------------------------

    @data_operation
    def tick(self, run_id: str, cancel: threading.Event | None = None) -> bool:
        """Perform at most one step of ``run_id``; return True if anything changed."""
        cancel = cancel or threading.Event()
        if self.maintenance:
            return False  # an update is being prepared; the run continues afterwards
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
            if run.active_task_id is not None and self._boundary_after_wait(run, now):
                return True
            run = self.store.update_run(
                run.id,
                state=RunState.RUNNING,
                resume_at=None,
                events=[
                    EventIn(
                        "run_continues",
                        f"continuing after {run.state}",
                        payload={"after": run.state.value},
                    )
                ],
            )

        if run.active_task_id is None:
            return self._between_tasks(run, now)
        task = self.store.get_task(run.active_task_id)
        if self._quota_precaution(run, task):
            return True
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

    def _boundary_after_wait(self, run: Run, now: datetime) -> bool:
        """After a limit/window wait with a task in flight: respect the run's own bounds.

        A paused task is kept as it is (nothing is lost); the run waits for its next time
        window or stops when its deadline or maximum duration passed during the wait.
        """
        limits = run.limits
        reason = None
        if limits.max_duration_minutes is not None and now - run.started_at >= timedelta(
            minutes=limits.max_duration_minutes
        ):
            reason = f"maximum run time of {limits.max_duration_minutes} min reached"
        elif limits.deadline is not None and now >= limits.deadline:
            reason = "deadline reached"
        if reason:
            self.store.update_run(
                run.id,
                state=RunState.STOPPED,
                resume_at=None,
                state_reason=f"{reason} while waiting; the open task continues on resume",
                events=[
                    EventIn(
                        "run_stopped",
                        f"{reason} while waiting; no new agent call, the open task keeps its "
                        "state and continues when the run is resumed",
                        payload={"reason": reason},
                    )
                ],
            )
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
                        f"({limits.timezone}); the open task continues at {resume.isoformat()}",
                        dedup_key=f"{run.id}:window:{resume.isoformat()}",
                        payload={"resume_at": resume.isoformat()},
                    )
                ],
            )
            return True
        return False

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
                        payload={"resume_at": resume.isoformat()},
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
        try:
            self._start_task(run, task)
        except GitError as exc:
            self._setup_failure(run, task, f"Git: {exc} {exc.detail or ''}".strip())
        except OSError as exc:
            self._setup_failure(run, task, f"Dateisystem: {exc}")
        return True

    def _setup_failure(self, run: Run, task: Task, message: str) -> None:
        """A task could not be set up (worktree/branch): bounded retries, then blocked."""
        limit = run.settings.max_technical_retries
        if task.technical_retries >= limit:
            self.store.transition_task(
                task.id,
                TaskStatus.QUEUED,
                TaskStatus.BLOCKED,
                run_id=run.id,
                status_reason=f"technical failure after {limit} retries: {message[:500]}",
                events=[
                    EventIn(
                        "task_blocked",
                        f"{task.key} blocked: setup failed {limit + 1} times: {message[:500]}",
                        payload={
                            "reason": f"technical failure after {limit} retries: {message[:300]}",
                            "status": "queued",
                        },
                    )
                ],
            )
            return
        self.store.add_technical_retry(task.id)
        resume = self._clock() + backoff_delay(ErrorCategory.UNKNOWN, task.technical_retries)
        self.store.update_run(
            run.id,
            resume_at=resume,
            state_reason=f"retrying: {message[:300]}",
            events=[
                EventIn(
                    "technical_retry",
                    f"{task.key}: setup failed ({message[:300]}); technical retry "
                    f"{task.technical_retries + 1}/{limit} at {resume.isoformat()}",
                    payload={
                        "retry": task.technical_retries + 1,
                        "limit": limit,
                        "resume_at": resume.isoformat(),
                        "reason": message[:300],
                    },
                )
            ],
        )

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
            bind_run=True,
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
            decision = self._route(
                lambda: self.routing.worker(run, task, kind, self._last_decision(run, task, role))
            )
            log = self._log_path(run, task, f"worker-n{len(calls) + 1}")
            stream = log.with_suffix(".jsonl")
            call, created = self.store.start_agent_call(
                run_id=run.id,
                task_id=task.id,
                idempotency_key=f"{task.id}:a{task.attempt}:{role}:n{len(calls) + 1}",
                role=role,
                harness=worker.harness,
                requested_model=decision.model,
                effort=decision.effort,
                log_path=str(log),
                kind=kind,
                stream_path=str(stream),
                routing=decision.to_json(),
            )
            if not created:
                return
            resume = self._resume_session(run, task, worker, kind)
            notes = self._take_notes(task, call.id)
            self_test, extra_env = self._self_test(run, task, worker)
            self._event(
                run,
                task,
                f"{role}_started",
                f"{task.key}: {worker.harness} {kind} attempt {task.attempt} started "
                f"(model {decision.model}, effort {decision.effort}, {decision.selection})"
                + (f", continuing session {resume}" if resume else ""),
                payload={
                    "role": role,
                    "kind": kind,
                    "harness": worker.harness,
                    "model": decision.model,
                    "effort": decision.effort,
                    "routing": decision.to_json(),
                    "attempt": task.attempt,
                    "round": task.correction_rounds,
                    "max_rounds": run.settings.max_correction_rounds,
                    "resumed": bool(resume),
                    "notes": len(notes),
                    "call_id": call.id,
                },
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
                model=decision.model,
                effort=decision.effort,
                timeout_seconds=run.settings.worker_timeout_minutes * 60,
                log_path=log,
                stream_path=stream,
                resume_session_id=resume,
                isolation=run.settings.isolation,
                self_test=self_test,
                extra_env=extra_env,
                read_roots=self._runtime_roots(run),
                user_notes=tuple(notes),
                messages=_StoreChannel(self.store, task.id, call.id)
                if getattr(worker, "live_messages", False)
                else None,
                project_rules=rules_for(
                    run.settings.project_rules, run.settings.project_rules_roles, "worker"
                ),
                cancel=cancel,
            )
            started = time.monotonic()
            try:
                result = worker.implement(request)
            except AgentError as exc:
                self.store.return_messages(call.id)
                self.store.finish_agent_call(
                    call.id,
                    status="cancelled" if exc.category is ErrorCategory.CANCELLED else "failed",
                    session_id=exc.session_id,
                    error_category=exc.category.value,
                    error_detail=f"{exc}\n{exc.detail or ''}",
                    usage=exc.usage,
                    duration_seconds=round(time.monotonic() - started, 1),
                )
                raise
            self.store.finish_agent_call(
                call.id,
                status="done",
                observed_model=result.observed_model,
                session_id=result.session_id,
                usage=result.usage,
                duration_seconds=round(time.monotonic() - started, 1),
            )
            if result.rate_limits:
                self.store.add_quota_snapshot(worker.harness, result.rate_limits)
            self._event(
                run,
                task,
                f"{role}_finished",
                f"{task.key}: worker finished attempt {task.attempt}",
                payload={
                    "summary": result.summary[:2000],
                    "session_id": result.session_id,
                    "question": result.question,
                    "usage": result.usage,
                    "harness": worker.harness,
                    "call_id": call.id,
                },
            )
        self._commit_worker_result(run, task, kind)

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

    @staticmethod
    def _route(choose: Callable[[], Decision]) -> Decision:
        """Model/effort choice; no usable model of the user's provider pauses the run."""
        try:
            return choose()
        except RoutingError as exc:
            # The provider stays the user's decision: wait for a change instead of switching.
            raise AgentError(ErrorCategory.POLICY_BLOCK, str(exc)) from exc

    def _last_decision(self, run: Run, task: Task, role: str) -> Decision | None:
        """The routing of the task's latest finished call of ``role`` in this run."""
        done = [
            c
            for c in self.store.list_agent_calls(task_id=task.id)
            if c.role == role and c.run_id == run.id and c.status == "done" and c.routing
        ]
        return Decision.from_json(done[-1].routing) if done else None

    def _resume_session(self, run: Run, task: Task, worker: Worker, kind: str) -> str | None:
        """For corrections: the session of the task's last successful worker call."""
        if kind != "correct" or not run.settings.resume_worker_session:
            return None
        done = [
            c
            for c in self.store.list_agent_calls(task_id=task.id)
            if c.role == "worker"
            and c.status == "done"
            and c.harness == worker.harness
            and c.run_id == run.id
            and c.session_id
        ]
        return done[-1].session_id if done else None

    def _take_notes(self, task: Task, call_id: str) -> list[str]:
        """Pending user messages go into the next agent call of the task."""
        notes = []
        for message in self.store.messages(task_id=task.id, status="pending"):
            if self.store.mark_message(message["id"], "delivered_with_call", call_id):
                notes.append(message["text"])
        return notes

    def _self_test(
        self, run: Run, task: Task, worker: Worker
    ) -> tuple[tuple[str, ...] | None, dict[str, str]]:
        argv = self.test_commands.get(run.settings.test_command_id or "")
        if not argv or not run.settings.worker_self_test:
            return None, {}
        if worker.harness == "codex-cli":
            # Codex runs every command inside its own sandbox (AIDO's profile when isolated).
            return tuple(argv), {}
        if run.settings.isolation != "sandbox":
            return tuple(argv), {}
        if self.sandbox is None or self._self_test_bin is None:
            return None, {}
        worktree = Path(task.worktree_path or "")
        try:
            wrapped = self.sandbox.sandbox.wrap(
                list(argv), SandboxSpec(workspace=worktree, workspace_access="write")
            )
        except SandboxError:
            return None, {}
        spec_dir = self.data_dir / "selftest"
        spec_dir.mkdir(parents=True, exist_ok=True)
        spec = spec_dir / f"{task.id}-a{task.attempt}.json"
        spec.write_text(
            json.dumps(
                {
                    "argv": wrapped,
                    "cwd": str(worktree),
                    "timeout": run.settings.test_timeout_minutes * 60,
                }
            ),
            encoding="utf-8",
        )
        path = f"{self._self_test_bin}{os.pathsep}"
        return SELF_TEST_COMMAND, {
            SELF_TEST_ENV: str(spec),
            "PATH": path + os.environ.get("PATH", ""),
        }

    def _runtime_roots(self, run: Run) -> tuple[Path, ...]:
        argv = self.test_commands.get(run.settings.test_command_id or "")
        if not argv:
            return ()
        try:
            program = argv[0]
            prefix = [program] if Path(program).is_absolute() else resolve_command(program)
        except LaunchError:
            return ()
        roots: list[Path] = []
        for part in prefix[:2]:
            path = Path(part)
            if path.is_absolute() and path.exists():
                roots.extend(runtime_read_roots(path))
        return tuple(dict.fromkeys(roots))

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
            question = self._worker_question(task)
            if question:
                self._block(
                    run,
                    task,
                    f"question: {question}",
                    event_type="worker_question",
                    payload={"question": question},
                )
                return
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
        files = worktree.changed_files(previous, head)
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
                    payload={"sha": head, "files": files[:200], "kind": kind},
                )
            ],
        )

    def _worker_question(self, task: Task) -> str | None:
        for event in reversed(self.store.events(task_id=task.id, limit=5000)):
            if event.type == "worker_finished":
                question = event.payload.get("question")
                return str(question) if question else None
        return None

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
        existing = self._current_reviews(run, task, reviewer.role, sha)
        level = independence(agents.worker.harness, reviewer.harness)
        reload = _reload_wanted(existing)
        called = False
        if not existing or reload:
            inline = reviewer.harness == "codex-cli" and run.settings.isolation == "sandbox"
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
        self._fresh_checkout(repo, checkout, sha)
        latest: dict[str, TestRecord] = {}
        for record in self.store.test_executions(task_id=task.id, sha=sha):
            latest[record.command_id] = record
        test_summary = (
            "\n".join(
                f"- {t.command_id}: {t.status} (exit code {t.exit_code})"
                + (f" - {t.summary}" if t.summary else "")
                for t in latest.values()
            )
            or "no test run recorded"
        )
        available = tuple(
            (c, " ".join(self.test_commands[c]))
            for c in run.settings.review_check_ids
            if c in self.test_commands
        )
        test_output = self._last_test_output(task, sha)
        earlier = [r for r in self.store.reviews(task_id=task.id) if r.reviewed_sha != sha]
        previous = [f for r in earlier for f in r.findings]
        if sections:
            # A reload repeats the review of this commit: the first pass's findings stay on it.
            previous += [
                f for r in self._current_reviews(run, task, reviewer.role, sha) for f in r.findings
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
        coverage = material.coverage()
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
        started = time.monotonic()
        try:
            result = reviewer.review(request)
        except AgentError as exc:
            self.store.finish_agent_call(
                call.id,
                status="cancelled" if exc.category is ErrorCategory.CANCELLED else "failed",
                session_id=exc.session_id,
                error_category=exc.category.value,
                error_detail=f"{exc}\n{exc.detail or ''}",
                usage=exc.usage,
                duration_seconds=round(time.monotonic() - started, 1),
            )
            raise
        finally:
            repo.remove_worktree(checkout)
        self.store.finish_agent_call(
            call.id,
            status="done",
            observed_model=result.observed_model,
            session_id=result.session_id,
            usage=result.usage,
            duration_seconds=round(time.monotonic() - started, 1),
        )
        if result.rate_limits:
            self.store.add_quota_snapshot(reviewer.harness, result.rate_limits)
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

    def _last_test_output(self, task: Task, sha: str) -> str:
        for event in reversed(self.store.events(task_id=task.id, limit=5000)):
            if event.type == "tests_passed" and event.payload.get("sha") == sha:
                return str(event.payload.get("output_tail") or "")
        return ""

    def _gate(self, run: Run, task: Task, agents: AgentSet) -> GateDecision:
        sha = task.head_sha or ""
        repo = self._project_repo(run)
        reviews = self.store.reviews(task_id=task.id, sha=sha)
        allowed = set(run.settings.review_check_ids)
        # Checks an approving reviewer asked for are part of the approval of exactly this SHA.
        # Same set _review_step runs: approvals of this SHA that carry a coverage record
        # (older reviews are repeated and their requests do not count any more).
        requested = [
            c
            for r in reviews
            if r.verdict is Verdict.APPROVED
            and r.settings_version == run.settings_version
            and r.coverage is not None
            for c in r.requested_checks
            if c in allowed
        ]
        return evaluate_gate(
            sha=sha,
            branch_tip=repo.try_rev_parse(f"refs/heads/{task.branch}"),
            test_command_id=run.settings.test_command_id,
            required_checks=[*run.settings.extra_check_ids, *requested],
            tests=self.store.test_executions(task_id=task.id, sha=sha),
            reviews=reviews,
            required_roles=REQUIRED_ROLES[run.settings.review_profile],
            agent_mode=run.settings.agent_mode,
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
                event_type="corrections_exhausted",
                payload={"source": source, "rounds": task.correction_rounds, "limit": limit},
            )
            self._record_outcome(run, task, "blocked")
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
                    payload={
                        "findings": [f.model_dump() for f in findings],
                        "source": source,
                        "round": task.correction_rounds + 1,
                        "limit": limit,
                        "sha": sha,
                    },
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
                    payload={
                        "round": task.correction_rounds + 1,
                        "limit": run.settings.max_correction_rounds,
                        "findings": len(task.feedback or []),
                    },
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
                    payload={"sha": task.head_sha, "branch": run.integration_branch},
                )
            ],
        )

    def _integrate_step(self, run: Run, task: Task) -> None:
        repo = self._project_repo(run)
        sha = task.head_sha or ""
        current = repo.try_rev_parse(f"refs/heads/{run.integration_branch}")
        if current != sha:
            # Before the first fast-forward the current gate must hold again - a task left in
            # "integrating" by a crash (or by an older AIDO without review coverage) is not
            # integrated on an approval that no longer counts.
            decision = self._gate(run, task, self._agents(run.settings))
            if decision.outcome != "approved":
                self._block(run, task, "gate re-check failed: " + "; ".join(decision.reasons))
                return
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
                    payload={
                        "branch": run.integration_branch,
                        "sha": sha,
                        "base_branch": run.base_branch,
                    },
                )
            ],
        )
        self._record_outcome(
            run, task, "first_pass" if task.correction_rounds == 0 else "corrected"
        )
        if self.on_task_integrated is not None:
            try:
                self.on_task_integrated(self.store.get_run(run.id))
            except Exception:  # an optional remote backup must never break the run
                logger.exception("post-integration hook failed for %s", task.key)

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
                    payload={"rounds": task.correction_rounds, "sha": task.integrated_sha},
                )
            ],
        )
        for message in self.store.messages(task_id=task.id, status="pending"):
            self.store.mark_message(message["id"], "undelivered", None)
        if task.worktree_path:
            path = Path(task.worktree_path)
            try:
                worktree = self._project_repo(run).at(path)
                dirty = path.exists() and worktree.has_any_local_files()
                # Git refuses the (non-forced) removal itself if something appears meanwhile.
                project = self._project_repo(run)
                if dirty or (path.exists() and not project.remove_clean_worktree(path)):
                    # Changes after the reviewed commit (by someone, or an interrupted tool),
                    # including ignored files: keep them and say where, never delete them.
                    self._event(
                        run,
                        task,
                        "worktree_kept",
                        f"{task.key}: worktree {path} has changes after the reviewed commit; "
                        "kept for you, nothing was deleted",
                        payload={"path": str(path)},
                    )
            except GitError:
                logger.info("could not remove worktree of %s", task.key)

    # --- failures ---------------------------------------------------------------

    def _block(
        self,
        run: Run,
        task: Task,
        reason: str,
        feedback: list[Finding] | None = None,
        *,
        event_type: str = "task_blocked",
        payload: Mapping[str, Any] | None = None,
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
                    event_type,
                    f"{task.key} blocked: {reason}",
                    dedup_key=f"{task.id}:a{task.attempt}:{task.status}:blocked",
                    payload={"reason": reason, "status": task.status.value, **(payload or {})},
                )
            ],
            **fields,  # type: ignore[arg-type]
        )

    def _record_outcome(self, run: Run, task: Task, outcome: str) -> None:
        """Feed the learning routing rules; never allowed to disturb the run itself."""
        try:
            self.routing.record_outcome(run, self.store.get_task(task.id), outcome)
        except Exception:
            logger.exception("routing outcome of %s could not be recorded", task.key)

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
                    payload={
                        "retry": task.technical_retries + 1,
                        "limit": limit,
                        "resume_at": resume.isoformat(),
                        "reason": message[:300],
                    },
                )
            ],
        )

    def _observed_reset(self, harness: str, now: datetime) -> datetime | None:
        """The reset time of an exhausted window from the CLI's own rate-limit report."""
        snapshot = self.store.latest_quota(harness)
        if not snapshot:
            return None
        candidates = []
        for window in (snapshot.get("windows") or {}).values():
            if window.get("status") not in (None, "allowed") and window.get("resets_at"):
                candidates.append(datetime.fromisoformat(window["resets_at"]))
        if snapshot.get("status") not in (None, "allowed") and snapshot.get("resets_at"):
            candidates.append(datetime.fromisoformat(snapshot["resets_at"]))
        future = [c for c in candidates if now < c < now + MAX_PLAUSIBLE_RESET]
        return max(future) if future else None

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
            harness = self._harness_for(run, task)
            if not observed and harness:
                reset = self._observed_reset(harness, now)
                observed = reset is not None
            if not observed:
                waits = sum(
                    1
                    for c in self.store.list_agent_calls(task_id=task.id)
                    if c.error_category in {cat.value for cat in LIMIT_CATEGORIES}
                )
                reset = now + backoff_delay(category, max(waits - 1, 0))
            assert reset is not None  # noqa: S101 - set above in every branch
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
                        payload={
                            "category": category.value,
                            "observed": observed,
                            "resume_at": reset.isoformat(),
                            "harness": harness,
                        },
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
                        payload={"category": category.value, "reason": str(exc)},
                    )
                ],
            )
            return
        self._technical_failure(run, task, f"{category}: {exc}")

    def refresh_quota(
        self, harness: str, settings: ProjectSettings, *, fresh: bool = False
    ) -> dict[str, Any] | None:
        """Latest usage snapshot of ``harness``; Codex is asked directly (no model call)."""
        if (
            harness == "codex-cli"
            and self.quota_reader is not None
            and settings.agent_mode == "real"
        ):
            snapshot = self.quota_reader.read(fresh=fresh)
            if snapshot is not None and snapshot is not self._stored_codex_quota:
                self.store.add_quota_snapshot(harness, snapshot)
                self._stored_codex_quota = snapshot
        return self.store.latest_quota(harness)

    def quota_pause_for(
        self,
        harness: str,
        settings: ProjectSettings,
        now: datetime | None = None,
        *,
        fresh: bool = False,
    ) -> QuotaPause | None:
        threshold = settings.claude_pause_percent
        if harness == "codex-cli":
            threshold = settings.codex_pause_percent
        snapshot = self.refresh_quota(harness, settings, fresh=fresh)
        return precaution(harness, snapshot, threshold, now or self._clock())

    def _quota_precaution(self, run: Run, task: Task) -> bool:
        """Pause before the next agent call if its provider's window is over the threshold."""
        harness = self._harness_for(run, task)
        if harness is None:
            return False
        # Fresh numbers before every call: the previous call may have used a lot.
        pause = self.quota_pause_for(harness, run.settings, fresh=True)
        if pause is None:
            return False
        percent = round(pause.utilization * 100)
        self.store.update_run(
            run.id,
            state=RunState.WAITING_LIMIT,
            resume_at=pause.resume_at,
            state_reason=f"usage precaution: {pause.window} at {percent}% "
            f"(threshold {pause.threshold}%) until {pause.resume_at.isoformat()}",
            events=[
                EventIn(
                    "waiting_limit",
                    f"{task.key}: {harness} {pause.window} window at {percent}% "
                    f"(threshold {pause.threshold}%); no new agent call before "
                    f"{pause.resume_at.isoformat()}, {task.status} resumes from the saved state",
                    payload=pause.payload(),
                )
            ],
        )
        self._checkpoint(run.id, task, f"resume {task.status} after {pause.resume_at.isoformat()}")
        return True

    def _harness_for(self, run: Run, task: Task) -> str | None:
        if task.status in (TaskStatus.IMPLEMENTING, TaskStatus.CORRECTING):
            return run.settings.worker_harness
        if task.status is TaskStatus.REVIEWING:
            return run.settings.reviewer_harness
        return None

    # --- helpers --------------------------------------------------------------

    def _sandbox_problem(self) -> str | None:
        if self.sandbox is None and self._sandbox_runner is None:
            return "keine Sandbox verfügbar"
        if self.sandbox is None:
            return None  # an injected (test) runner counts as verified
        status = self.sandbox.ensure_verified()
        return None if status["ok"] else status["summary"]

    def _preflight(self, settings: ProjectSettings, project_path: Path) -> None:
        if not settings.test_command_id or settings.test_command_id not in self.test_commands:
            raise RunStartError(
                "Bitte zuerst in den Projekteinstellungen einen freigegebenen Testbefehl "
                "wählen (Tests sind für jede Freigabe Pflicht)."
            )
        unknown = [
            c
            for c in (*settings.extra_check_ids, *settings.review_check_ids)
            if c not in self.test_commands
        ]
        if unknown:
            raise RunStartError(
                "Diese Prüfbefehle sind nicht (mehr) freigegeben: " + ", ".join(unknown) + ". "
                "Bitte in den Projekteinstellungen entfernen oder in config.yaml eintragen."
            )
        if settings.isolation == "none" and not settings.trusted_local_code:
            raise RunStartError(
                "Ohne Isolation muss das Projekt ausdrücklich als vertrauenswürdig markiert "
                "werden: Tests würden agentengeschriebenen Code ungeschützt auf diesem Rechner "
                "ausführen. Empfohlen: Sicherheitsstufe 'Sandbox'."
            )
        if (
            settings.agent_mode == "real"
            and settings.isolation == "sandbox"
            and settings.worker_harness == "codex-cli"
        ):
            from aido.agents.codex import NOT_ISOLATABLE

            raise RunStartError(NOT_ISOLATABLE)
        if settings.isolation == "sandbox":
            problem = self._sandbox_problem()
            if problem:
                raise RunStartError(
                    "Die Sandbox ist auf diesem Rechner nicht nachweisbar sicher: "
                    f"{problem}. Unter 'Sicherheit' die Prüfung ansehen oder für ein "
                    "vertrauenswürdiges Projekt bewusst 'Ohne Isolation' wählen."
                )
        if settings.agent_mode == "real":
            if not self._allow_real:
                raise RunStartError(
                    "Echte Agentenaufrufe sind ausgeschaltet. Zum Einschalten in config.yaml "
                    "'allow_real_agent_calls: true' setzen und AIDO neu starten."
                )
            if names := api_key_violations():
                raise RunStartError(
                    "Echte Runs sind gesperrt, solange " + ", ".join(names) + " gesetzt ist "
                    "(nur Abonnement-Anmeldungen, keine kostenpflichtige API-Nutzung)."
                )
            if self.catalog is not None:
                problems = []
                for role in ("worker", "reviewer"):
                    try:
                        # Fixed values are checked as they are; "auto" needs a usable model of
                        # the role's provider (the provider itself is never changed).
                        self.routing.preview(settings, role)
                    except RoutingError as exc:
                        role_label = "Worker" if role == "worker" else "Reviewer"
                        problems.append(f"{role_label}: {exc}")
                if problems:
                    raise RunStartError(" ".join(problems))
            if self._login_check is not None:
                try:
                    self._login_check(self._agents(settings), project_path)
                except AgentError as exc:
                    raise RunStartError(f"Anmeldeprüfung fehlgeschlagen: {exc}") from exc

    def _continuation_base(self, project_id: str, repo: GitRepo, base_sha: str) -> tuple[str, bool]:
        """Start from the previous run's integration head if it is not merged yet."""
        previous = self.store.last_finished_run(project_id)
        if previous is None or previous.integration_sha == previous.base_sha:
            return base_sha, False
        head = repo.try_rev_parse(f"refs/heads/{previous.integration_branch}")
        if head is None or repo.is_ancestor(head, base_sha):
            return base_sha, False
        if head != previous.integration_sha:
            # Something else was committed onto AIDO's branch: building on it would carry
            # unreviewed code into the next run (and its completion).
            raise RunStartError(
                f"{previous.integration_branch} steht nicht mehr auf dem geprüften Stand "
                f"{previous.integration_sha[:12]} (gefunden {head[:12]}). AIDO setzt darauf nicht "
                "auf. Bitte die fremden Commits entfernen oder als eigene Aufgabe prüfen lassen."
            )
        if not repo.is_ancestor(base_sha, head):
            # The base branch moved independently; continuing would hide its new commits.
            raise RunStartError(
                f"{previous.integration_branch} enthält integrierte Arbeit, die nicht im "
                "Basis-Branch ist, und der Basis-Branch hat neue Commits. Bitte zuerst einen "
                "Stand in den anderen übernehmen."
            )
        return head, True

    def _finish(self, run: Run, state: RunState, reason: str) -> None:
        run = self.store.update_run(
            run.id,
            state=state,
            control=RunControl.NONE,
            finished_at=self._clock(),
            state_reason=reason,
            events=[
                EventIn(
                    "run_finished",
                    f"run {state}: {reason}",
                    payload={"state": state.value, "tasks_completed": run.tasks_completed},
                )
            ],
        )
        self._checkpoint(run.id, None, "none (run finished)")
        if self.on_run_finished is not None:
            try:
                self.on_run_finished(run)
            except Exception:  # finalization problems are recorded there; never break the run
                logger.exception("post-run step failed for %s", run.id)
        self._write_report(run)

    def git_state(self, run: Run) -> dict[str, Any] | None:
        from aido.engine.finalize import run_git_state

        try:
            return run_git_state(self, self.store.get_run(run.id), self._project_repo(run))
        except GitError:
            return None

    def _write_report(self, run: Run) -> None:
        from aido.engine.report import write_report

        try:
            write_report(self.store, run.id, self.data_dir / "reports", self.git_state(run))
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
            if path.exists():
                shutil.rmtree(path, ignore_errors=True)
        repo.add_detached_worktree(path, sha)

    def _log_path(self, run: Run, task: Task, name: str) -> Path:
        return self.data_dir / "logs" / run.id / f"{task.key}-a{task.attempt}-{name}.log"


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


__all__ = ["HARNESS_LABELS", "AgentSet", "Orchestrator", "RunStartError", "independence"]
