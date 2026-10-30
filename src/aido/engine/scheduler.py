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

This module holds the run lifecycle (start, control, recovery, ``tick``) and
the helpers every stage uses. The stages themselves live in mixin modules, so
each file stays small enough to be reviewed as a whole:

- ``run_start``     checks before a run starts (``RunStartChecks``)
- ``worker_step``   worktree, worker call, commit (``WorkerSteps``)
- ``verification``  tests, checks, review, gate (``VerificationSteps``)
- ``advisory_step`` advisory local reviews and their extra review (``AdvisorySteps``)
- ``task_outcome``  corrections, integration, failures, usage waits (``TaskOutcomes``)

They are parts of one class, not layers: they share the orchestrator's state
and call each other's methods; only ``Orchestrator`` is used from outside.
"""

from __future__ import annotations

import logging
import shutil
import threading
import time
import uuid
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from aido.agents.base import AgentError, Planner, Reviewer, Worker
from aido.agents.limits import MAX_PLAUSIBLE_RESET
from aido.engine.advisory_step import AdvisorySteps
from aido.engine.learning import RoutingService
from aido.engine.run_start import QualityStop, RunStartChecks, RunStartError
from aido.engine.task_outcome import TaskOutcomes
from aido.engine.testrun import TestRunner
from aido.engine.verification import VerificationSteps, _reload_wanted, independence
from aido.engine.window import next_window_start, within_window
from aido.engine.worker_step import SELF_TEST_COMMAND, SELF_TEST_ENV, WorkerSteps
from aido.git.repo import GitError, GitRepo
from aido.models import (
    DONE_TASK_STATUSES,
    HARNESS_LABELS,
    ProjectSettings,
    Run,
    RunControl,
    RunLimits,
    RunState,
    Task,
    TaskStatus,
)
from aido.storage.database import data_operation
from aido.storage.engine import ConflictError, EngineStore, EventIn, NotFoundError

logger = logging.getLogger("aido.engine")


@dataclass(frozen=True)
class AgentSet:
    worker: Worker
    reviewer: Reviewer
    planner: Planner | None = None
    # One advisory reviewer per configured slot (aido.engine.advisory), same order.
    advisory: tuple[Reviewer, ...] = ()
    # Providers for an extra advisory review, used only with the user's decision/permission.
    escalation: Mapping[str, Reviewer] = field(default_factory=dict)


AgentFactory = Callable[[ProjectSettings], AgentSet]
GitFactory = Callable[[Path], GitRepo]
Clock = Callable[[], datetime]


def _utcnow() -> datetime:
    return datetime.now(UTC).replace(microsecond=0)


class Orchestrator(RunStartChecks, WorkerSteps, VerificationSteps, AdvisorySteps, TaskOutcomes):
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
        ollama_max_wait_minutes: int = 180,
    ) -> None:
        self.store = store
        # How long a run waits for an unreachable Ollama server (None: until cancelled).
        self.ollama_max_wait = (
            timedelta(minutes=ollama_max_wait_minutes) if ollama_max_wait_minutes else None
        )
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
        # The scheduler lease (scope, owner) of the tick in progress, if a service drives it.
        self._tick_lease: tuple[str, str] | None = None

    def agents_for(self, settings: ProjectSettings) -> AgentSet:
        return self._agents(settings)

    # --- run lifecycle (called from API/CLI) -------------------------------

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
    def tick(
        self,
        run_id: str,
        cancel: threading.Event | None = None,
        *,
        lease: tuple[str, str] | None = None,
    ) -> bool:
        """Perform at most one step of ``run_id``; return True if anything changed.

        ``lease`` = (scope, owner) of the scheduler service: a process that lost the scheduler
        lease to another one - e.g. after being suspended - takes no step, and calls of the
        step are only closed as orphans while it still holds the lease (checked again in the
        same transaction).
        """
        cancel = cancel or threading.Event()
        if self.maintenance:
            return False  # an update is being prepared; the run continues afterwards
        if lease is not None and not self.store.lease_held(*lease):
            return False
        self._tick_lease = lease
        try:
            return self._tick(run_id, cancel)
        finally:
            self._tick_lease = None

    def _tick(self, run_id: str, cancel: threading.Event) -> bool:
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
        if (
            run.state
            in (RunState.WAITING_LIMIT, RunState.WAITING_WINDOW, RunState.WAITING_PROVIDER)
            or run.resume_at
        ):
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
        reason = _time_bound_reached(run, now)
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
        return self._wait_for_window(run, now, "the open task continues at")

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
        if limits.max_tasks is not None and run.tasks_completed >= limits.max_tasks:
            reason: str | None = f"maximum of {limits.max_tasks} task(s) reached"
        else:
            reason = _time_bound_reached(run, now)
        if reason:
            self._finish(run, RunState.COMPLETED, reason)
            return True
        if self._wait_for_window(run, now, "no new task until"):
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

    def _wait_for_window(self, run: Run, now: datetime, consequence: str) -> bool:
        """Outside the run's time window: wait for its next start (True); else False."""
        limits = run.limits
        if within_window(now, limits.window_start, limits.window_end, limits.timezone):
            return False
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
                    f"({limits.timezone}); {consequence} {resume.isoformat()}",
                    dedup_key=f"{run.id}:window:{resume.isoformat()}",
                    payload={"resume_at": resume.isoformat()},
                )
            ],
        )
        return True

    def next_ready_task(self, project_id: str) -> Task | None:
        ready = _ready_tasks(self.store.list_tasks(project_id))
        return ready[0] if ready else None

    def ready_task_ids(self, project_id: str) -> set[str]:
        return {t.id for t in _ready_tasks(self.store.list_tasks(project_id))}

    # --- helpers shared by all stages ------------------------------------------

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


def _ready_tasks(tasks: Sequence[Task]) -> list[Task]:
    """Queued, unlocked tasks whose dependencies are all done, in the given priority order."""
    status = {t.id: t.status for t in tasks}
    return [
        t
        for t in tasks
        if t.status is TaskStatus.QUEUED
        and not t.locked
        and all(status.get(dep) in DONE_TASK_STATUSES for dep in t.depends_on)
    ]


def _time_bound_reached(run: Run, now: datetime) -> str | None:
    """Why the run must not start more work: its maximum duration or deadline passed."""
    limits = run.limits
    if limits.max_duration_minutes is not None and now - run.started_at >= timedelta(
        minutes=limits.max_duration_minutes
    ):
        return f"maximum run time of {limits.max_duration_minutes} min reached"
    if limits.deadline is not None and now >= limits.deadline:
        return "deadline reached"
    return None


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


# Names importable from this module before the split into stage modules stay importable.
__all__ = [
    "HARNESS_LABELS",
    "MAX_PLAUSIBLE_RESET",
    "SELF_TEST_COMMAND",
    "SELF_TEST_ENV",
    "AgentFactory",
    "AgentSet",
    "Clock",
    "GitFactory",
    "Orchestrator",
    "QualityStop",
    "RunStartError",
    "_reload_wanted",
    "independence",
]
