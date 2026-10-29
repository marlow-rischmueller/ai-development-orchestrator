"""The implementation step: task worktree, worker call, commit of the worker's result.

Part of :class:`aido.engine.scheduler.Orchestrator` (a mixin). ``_call_agent`` is shared with
the review step: it records how every agent call ended and keeps unexpected adapter failures
on the bounded technical-retry path.
"""

from __future__ import annotations

import json
import logging
import os
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import TypeVar

from aido.agents.base import AgentError, ReviewResult, Worker, WorkerRequest, WorkerResult
from aido.agents.capabilities import capabilities
from aido.agents.process import LaunchError, resolve_command
from aido.agents.rules import rules_for
from aido.engine.routing import Decision, RoutingError
from aido.git.repo import GitError
from aido.models import ErrorCategory, Run, Task, TaskStatus
from aido.sandbox.backend import SandboxError, SandboxSpec, runtime_read_roots
from aido.storage.engine import AgentCallRecord, ConflictError, EngineStore, EventIn

logger = logging.getLogger("aido.engine")
_Result = TypeVar("_Result", WorkerResult, ReviewResult)
SELF_TEST_COMMAND = ("aido", "sandbox-test")
SELF_TEST_ENV = "AIDO_SANDBOX_SPEC"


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


class WorkerSteps:
    """Worker step and agent-call bookkeeping (mixin of ``Orchestrator``)."""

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
            self._close_orphaned_calls(calls)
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

            def invoke() -> WorkerResult:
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
                return worker.implement(request)

            result = self._call_agent(
                call, worker.harness, invoke, cleanup=lambda: self.store.return_messages(call.id)
            )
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

    def _call_agent(
        self,
        call: AgentCallRecord,
        harness: str,
        invoke: Callable[[], _Result],
        *,
        cleanup: Callable[[], None] | None = None,
    ) -> _Result:
        """Prepare and run one adapter call and record how it ended.

        Every failure finishes the call record. An exception that is not an ``AgentError``
        (an adapter bug, a file-system problem) counts as a crash of the tool and so takes the
        bounded technical-retry path; it must not leave the call ``running`` and start the
        agent again on every tick. Git errors keep their own handling in ``tick``. A
        ``ConflictError`` raised inside the call is deliberately not passed on as such: ``tick``
        would only log it and start the agent again without a limit.
        """
        started = time.monotonic()
        try:
            result = invoke()
        except Exception as exc:
            if isinstance(exc, AgentError):
                error = exc
            else:
                prefix = "Git" if isinstance(exc, GitError) else f"unexpected {type(exc).__name__}"
                error = AgentError(
                    ErrorCategory.TOOL_CRASH, f"{prefix} in the {call.role} call: {exc}"
                )
            self.store.finish_agent_call(
                call.id,
                status="cancelled" if error.category is ErrorCategory.CANCELLED else "failed",
                session_id=error.session_id,
                error_category=error.category.value,
                error_detail=f"{error}\n{error.detail or ''}",
                usage=error.usage,
                duration_seconds=round(time.monotonic() - started, 1),
            )
            if cleanup is not None:
                try:
                    cleanup()
                except Exception:  # must not replace the call's own failure
                    logger.exception("clean-up after the %s call %s failed", call.role, call.id)
            if error is exc or isinstance(exc, GitError):
                raise
            logger.exception("unexpected error in the %s call %s", call.role, call.id)
            raise error from exc
        self.store.finish_agent_call(
            call.id,
            status="done",
            observed_model=result.observed_model,
            session_id=result.session_id,
            usage=result.usage,
            duration_seconds=round(time.monotonic() - started, 1),
        )
        if result.rate_limits:
            self.store.add_quota_snapshot(harness, result.rate_limits)
        return result

    def _close_orphaned_calls(self, calls: list[AgentCallRecord]) -> None:
        """Treat a call of this attempt that is still recorded as running as crashed.

        Steps run one at a time in the process that holds the scheduler lease (``tick``
        checks it), and taking over the lease interrupts the calls of the previous holder, so
        such a record is not executing: its outcome could not be saved (e.g. a storage error).
        It becomes a bounded technical retry instead of a silent new start of the agent. The
        update is conditional: a call that finished meanwhile is left alone.
        """
        orphans = [c for c in calls if c.status == "running"]
        if not orphans:
            return
        closed = [
            c
            for c in orphans
            if self.store.interrupt_call(
                c.id, "the outcome of this call was not recorded", lease=self._tick_lease
            )
        ]
        if len(closed) != len(orphans):
            # Finished meanwhile, or this process lost the scheduler lease: change nothing.
            raise ConflictError("an agent call of this task changed meanwhile")
        raise AgentError(
            ErrorCategory.TOOL_CRASH,
            f"the outcome of the previous {orphans[0].role} call was not recorded",
        )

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
        if capabilities(worker.harness).sandboxes_own_commands:
            # E.g. Codex runs every command inside its own sandbox.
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
