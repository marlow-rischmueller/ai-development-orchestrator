"""What follows a step: corrections, integration, completion, blocking, retries and
waiting for usage limits.

Part of :class:`aido.engine.scheduler.Orchestrator` (a mixin). Every change is a
compare-and-set transition with events; retries are bounded by the run's settings, limits wait
for the reset time the CLI reported (or a conservative backoff).
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from aido.agents.base import AgentError
from aido.agents.limits import MAX_PLAUSIBLE_RESET, backoff_delay
from aido.agents.ollama import UNREACHABLE as OLLAMA_UNREACHABLE
from aido.engine.gate import dedupe
from aido.engine.quota import QuotaPause, precaution
from aido.git.repo import GitError
from aido.models import (
    LIMIT_CATEGORIES,
    USER_ACTION_CATEGORIES,
    ErrorCategory,
    Finding,
    ProjectSettings,
    Run,
    RunControl,
    RunState,
    Task,
    TaskStatus,
)
from aido.storage.engine import EventIn

logger = logging.getLogger("aido.engine")


class TaskOutcomes:
    """Transitions after a step, failures and usage waits (mixin of ``Orchestrator``)."""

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
        if category is ErrorCategory.NETWORK_ERROR and exc.detail == OLLAMA_UNREACHABLE:
            self._wait_for_local_server(run, task, exc)
            return
        self._technical_failure(run, task, f"{category}: {exc}")

    def _wait_for_local_server(self, run: Run, task: Task, exc: AgentError) -> None:
        """Ollama unreachable: wait with growing pauses, never switch provider.

        The outage is the streak of the task's latest calls that failed because the
        server was unreachable (recorded before this method runs), so the wait survives
        restarts. It does not use up technical retries. After ``ollama_max_wait`` (0 =
        unlimited) the run asks the user. Nothing is started twice: the step is
        repeated only after ``resume_at`` from the saved state.
        """
        now = self._clock()
        calls = sorted(
            self.store.list_agent_calls(task_id=task.id),
            key=lambda c: c.started_at,
            reverse=True,
        )
        streak = []
        for call in calls:
            if call.error_category == ErrorCategory.NETWORK_ERROR.value and (
                (call.error_detail or "").rstrip().endswith(OLLAMA_UNREACHABLE)
            ):
                streak.append(call)
            else:
                break
        since = now
        if len(streak) > 1:  # the outage continues: keep the recorded start
            # Page through all events of the run and keep the latest wait of this task.
            after = 0
            while batch := self.store.events(run_id=run.id, after_id=after, limit=2000):
                for event in batch:
                    if event.type == "waiting_provider" and event.payload.get("task") == task.key:
                        since = min(datetime.fromisoformat(str(event.payload["since"])), now)
                after = batch[-1].id
        limit = self.ollama_max_wait
        if limit is not None and now - since >= limit:
            reason = (
                f"Ollama-Server seit {since.isoformat()} nicht erreichbar "
                f"(Höchstwartezeit {int(limit.total_seconds() // 60)} min). Server "
                "einschalten oder Einstellungen ändern, dann Fortsetzen."
            )
            self.store.update_run(
                run.id,
                state=RunState.NEEDS_USER,
                resume_at=None,
                state_reason=reason,
                events=[
                    EventIn(
                        "needs_user",
                        f"{task.key}: {reason}",
                        payload={"category": "network_error", "reason": reason},
                    )
                ],
            )
            return
        delay = timedelta(seconds=min(60 * 2 ** max(len(streak) - 1, 0), 900))
        resume = now + delay
        self.store.update_run(
            run.id,
            state=RunState.WAITING_PROVIDER,
            resume_at=resume,
            state_reason=f"Ollama-Server nicht erreichbar; nächste Prüfung {resume.isoformat()}",
            events=[
                EventIn(
                    "waiting_provider",
                    f"{task.key}: Ollama-Server nicht erreichbar während {task.status}; "
                    f"nächste Prüfung {resume.isoformat()} (kein Anbieterwechsel)",
                    payload={
                        "task": task.key,
                        "since": since.isoformat(),
                        "resume_at": resume.isoformat(),
                        "attempts": len(streak),
                        "reason": str(exc)[:300],
                    },
                )
            ],
        )
        self._checkpoint(run.id, task, f"resume {task.status} after {resume.isoformat()}")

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
