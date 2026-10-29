"""Planning from free-text requirements.

One planner call per request (not per task and not per run): the planner
reads a frozen, read-only checkout of the project and returns a structured
plan (tasks with acceptance criteria, priorities, dependencies, relevant
files, risks, open questions). The plan is a draft: the user sees, edits and
confirms it; only then are tasks created, through the same validation as a
manual import.
"""

from __future__ import annotations

import contextlib
import logging
import shutil
import threading
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any

from aido.agents.base import AgentError, PlanRequest
from aido.agents.capabilities import needs_inline_material
from aido.agents.limits import MAX_PLAUSIBLE_RESET, backoff_delay
from aido.agents.rules import rules_for
from aido.engine import backlog
from aido.engine.narrative import harness as harness_label
from aido.engine.narrative import local_time
from aido.engine.quota import WINDOW_LABELS
from aido.engine.routing import RoutingError
from aido.git.repo import GitError
from aido.models import HARNESS_EFFORTS, LIMIT_CATEGORIES, ErrorCategory, TaskStatus
from aido.storage.database import StorageError, data_operation
from aido.storage.engine import ConflictError, EventIn, ValidationFailed
from aido.updater.launcher import CoordinationError

if TYPE_CHECKING:
    from aido.engine.scheduler import Orchestrator

logger = logging.getLogger("aido.planning")


class PlanningService:
    def __init__(self, orchestrator: Orchestrator) -> None:
        self.orch = orchestrator
        self.store = orchestrator.store
        self._threads: dict[str, tuple[threading.Thread, threading.Event]] = {}
        self._lock = threading.Lock()

    def recover(self) -> None:
        # HTTP planners do not own the scheduler lease. Only exclusive admission
        # proves that no live planner still holds its operation lease (including
        # the handoff to its background thread). Run this at process startup,
        # never on scheduler acquisition while HTTP planning may be active.
        gate = self.store.database.gate
        try:
            with gate.lock(exclusive=True, wait=2), gate.operation(read_only=True) as state:
                # An unconfirmed target may serve health checks, but must not
                # modify business data before the launcher confirms the switch.
                if not state["blocked"]:
                    self.store.interrupt_running_plans()
        except CoordinationError as exc:
            raise StorageError(str(exc)) from exc

    @data_operation
    def start(
        self, project_id: str, request_text: str, context_text: str = "", *, wait: bool = False
    ) -> dict[str, Any]:
        if self.orch.maintenance:
            raise ValidationFailed(self.orch.maintenance + " Bitte danach erneut planen.")
        settings, version = self.store.get_settings(project_id)
        real = settings.agent_mode == "real"
        harness = settings.planner_harness if real else "mock-planner"
        existing = [
            t for t in self.store.list_tasks(project_id) if t.status is not TaskStatus.CANCELLED
        ]
        try:
            decision = self.orch.routing.planner(settings, request_text, len(existing))
        except RoutingError as exc:
            raise ValidationFailed(f"Planer: {exc}") from exc
        agents = self.orch.agents_for(settings)  # raises if real calls are disabled
        if agents.planner is None:
            raise ValidationFailed("Für diese Einstellungen ist kein Planer verfügbar.")
        pause = (
            self.orch.quota_pause_for(settings.planner_harness, settings, fresh=True)
            if settings.agent_mode == "real"
            else None
        )
        with self.orch.work_lock:
            if self.orch.maintenance:
                raise ValidationFailed(self.orch.maintenance + " Bitte danach erneut planen.")
            plan = self._create(
                project_id, request_text, context_text, harness, decision, settings, version, pause
            )
        if pause is not None:
            # Saved, not rejected: the scheduler starts it after the reset (resume_due).
            self._event(project_id, plan["id"], "plan_waiting", _pause_text(pause))
            return plan
        return self._launch(plan["id"], wait=wait)

    def _create(
        self,
        project_id: str,
        request_text: str,
        context_text: str,
        harness: str,
        decision: Any,
        settings: Any,
        version: int,
        pause: Any,
    ) -> dict[str, Any]:
        real = settings.agent_mode == "real"
        return self.store.create_plan(
            project_id,
            request_text=request_text,
            context_text=context_text,
            harness=harness,
            model=decision.model if real else None,
            effort=decision.effort if real else None,
            status="waiting_limit" if pause else "running",
            resume_at=pause.resume_at if pause else None,
            error=_pause_text(pause) if pause else None,
            # Frozen with the request: the plan is made under exactly these rules and this choice,
            # also when it starts later after a usage pause.
            routing={
                **decision.to_json(),
                "project_rules": rules_for(
                    settings.project_rules, settings.project_rules_roles, "planner"
                ),
                "settings_version": version,
            },
        )

    def _launch(
        self, plan_id: str, *, wait: bool = False, cancel: threading.Event | None = None
    ) -> dict[str, Any]:
        cancel = cancel or threading.Event()
        # Acquire BEFORE Thread.start: no gap between accepted work and its background writer.
        lease = self.store.database.gate.operation()
        lease.__enter__()

        def run() -> None:
            try:
                self._run(plan_id, cancel)
            finally:
                lease.__exit__(None, None, None)

        thread = threading.Thread(target=run, name=f"aido-plan-{plan_id}", daemon=True)
        with self._lock:
            self._threads[plan_id] = (thread, cancel)
        try:
            thread.start()
        except BaseException:
            lease.__exit__(None, None, None)
            raise
        if wait:
            thread.join()
        return self.store.get_plan(plan_id)

    @data_operation
    def resume_due(self, *, wait: bool = False) -> int:
        """Start plans whose usage window has reset; called by the scheduler loop."""
        started = 0
        if self.orch.maintenance:
            return 0
        for plan in self.store.due_plans(self.orch._clock()):  # noqa: SLF001
            settings, _ = self.store.get_settings(plan["project_id"])
            pause = None
            if settings.agent_mode == "real":
                planned = _plan_settings(plan, settings)
                pause = self.orch.quota_pause_for(planned.planner_harness, planned, fresh=True)
            cancel = threading.Event()
            try:
                if pause is not None:
                    self.store.update_plan(
                        plan["id"],
                        expected_status="waiting_limit",
                        resume_at=pause.resume_at,
                        error=_pause_text(pause),
                    )
                    continue
                # Claim and register under the lock cancel() takes: a cancellation either
                # wins before the claim (the claim then fails) or finds the cancel event. The
                # work lock keeps the claim and the updater's maintenance window apart.
                with self.orch.work_lock, self._lock:
                    if self.orch.maintenance:
                        return started
                    self.store.update_plan(
                        plan["id"], expected_status="waiting_limit", status="running", error=None
                    )
                    self._threads[plan["id"]] = (None, cancel)  # type: ignore[assignment]
            except ConflictError:
                continue  # cancelled meanwhile
            self._event(
                plan["project_id"], plan["id"], "plan_resumed", "planning continues after the reset"
            )
            self._launch(plan["id"], wait=wait, cancel=cancel)
            started += 1
        return started

    def cancel(self, plan_id: str) -> dict[str, Any]:
        with self._lock:
            entry = self._threads.get(plan_id)
            if entry is not None:
                entry[1].set()
            # A waiting plan is cancelled here; a running one stops through its cancel event.
            with contextlib.suppress(ConflictError):
                self.store.update_plan(
                    plan_id, expected_status="waiting_limit", status="cancelled", finished_at=_now()
                )
        return self.store.get_plan(plan_id)

    def _run(self, plan_id: str, cancel: threading.Event) -> None:
        plan = self.store.get_plan(plan_id)
        project_id = plan["project_id"]
        settings, _ = self.store.get_settings(project_id)
        checkout = self.orch.data_dir / "checkouts" / f"plan-{plan_id}"
        log = self.orch.data_dir / "logs" / "plans" / f"{plan_id}.log"
        stream = log.with_suffix(".jsonl")
        repo = self.orch._git(Path(self.store.project_path(project_id)))  # noqa: SLF001
        started = time.monotonic()
        try:
            self.store.update_plan(plan_id, stream_path=str(stream))
            base = settings.base_branch or repo.current_branch() or "HEAD"
            sha = repo.rev_parse(f"refs/heads/{base}" if base != "HEAD" else "HEAD")
            self.orch._fresh_checkout(repo, checkout, sha)  # noqa: SLF001
            existing = [
                f"{t.key}: {t.title} ({t.status.value})"
                for t in self.store.list_tasks(project_id)
                if t.status is not TaskStatus.CANCELLED
            ]
            overview = ""
            if needs_inline_material(plan["harness"], settings.isolation):
                overview = _overview(repo, sha)
            request = PlanRequest(
                project_name=Path(self.store.project_path(project_id)).name,
                overview=overview,
                repo=checkout,
                request_text=plan["request_text"],
                context_text=plan["context_text"],
                existing_tasks=tuple(existing[:100]),
                model=plan["requested_model"],
                effort=plan["effort"],
                timeout_seconds=settings.planner_timeout_minutes * 60,
                log_path=log,
                stream_path=stream,
                work_dir=self.orch.data_dir / "checkouts" / f"plan-{plan_id}-io",
                isolation=settings.isolation,
                project_rules=_plan_rules(plan, settings),
                cancel=cancel,
            )
            # The provider/model stored with the request is what runs, even if the
            # settings changed while the plan waited for a usage reset.
            planner = self.orch.agents_for(_plan_settings(plan, settings)).planner
            assert planner is not None  # noqa: S101 - checked in start()
            if cancel.is_set():
                raise AgentError(
                    ErrorCategory.CANCELLED, "planning was cancelled before it started"
                )
            result = planner.plan(request)
        except AgentError as exc:
            if exc.category in LIMIT_CATEGORIES and not cancel.is_set():
                now = self.orch._clock()  # noqa: SLF001
                reset = exc.reset_at
                if reset is None or not now < reset < now + MAX_PLAUSIBLE_RESET:
                    reset = now + backoff_delay(exc.category, 0)
                self.store.update_plan(
                    plan_id,
                    status="waiting_limit",
                    resume_at=reset,
                    usage=exc.usage,
                    error=f"Nutzungslimit erreicht – der Plan startet selbstständig ab "
                    f"{local_time(reset, with_date=True)} neu.",
                )
                self._event(project_id, plan_id, "plan_waiting", f"planning waits: {exc}")
                return
            status = "cancelled" if cancel.is_set() else "failed"
            self.store.update_plan(
                plan_id,
                status=status,
                error=f"{exc}",
                usage=exc.usage,
                finished_at=_now(),
            )
            self._event(project_id, plan_id, "plan_failed", f"planning {status}: {exc}")
            return
        except (GitError, OSError, ConflictError) as exc:
            self.store.update_plan(plan_id, status="failed", error=str(exc), finished_at=_now())
            self._event(project_id, plan_id, "plan_failed", f"planning failed: {exc}")
            return
        except Exception as exc:  # an adapter bug must not leave the plan "running"
            logger.exception("planning %s failed unexpectedly", plan_id)
            error = f"unexpected {type(exc).__name__}: {exc}"
            self.store.update_plan(plan_id, status="failed", error=error, finished_at=_now())
            self._event(project_id, plan_id, "plan_failed", f"planning failed: {error}")
            return
        finally:
            try:
                repo.remove_worktree(checkout)
            except GitError:
                logger.info("could not remove planning checkout %s", checkout)
            shutil.rmtree(checkout, ignore_errors=True)
        if result.rate_limits:
            self.store.add_quota_snapshot(plan["harness"], result.rate_limits)
        usage = dict(result.usage or {})
        usage["duration_seconds"] = round(time.monotonic() - started, 1)
        self.store.update_plan(
            plan_id,
            status="ready",
            result=result.plan,
            session_id=result.session_id,
            usage=usage,
            finished_at=_now(),
        )
        self._event(
            project_id,
            plan_id,
            "plan_ready",
            f"plan with {len(result.plan.get('tasks') or [])} task(s) is ready for review",
        )

    def preview(self, plan_id: str, tasks: list[dict[str, Any]] | None = None) -> dict[str, Any]:
        plan = self.store.get_plan(plan_id)
        if plan["status"] not in ("ready", "applied"):
            raise ConflictError(f"plan is {plan['status']}")
        source = {"tasks": tasks} if tasks is not None else (plan["result"] or {})
        items, issues = backlog.items_from_plan(source)
        return backlog.preview(items, issues, self.store.list_tasks(plan["project_id"]))

    def apply(self, plan_id: str, tasks: list[dict[str, Any]] | None = None) -> dict[str, Any]:
        plan = self.store.get_plan(plan_id)
        if plan["status"] != "ready":
            raise ConflictError(f"plan is {plan['status']}")
        result = self.preview(plan_id, tasks)
        if not result["can_import"]:
            errors = [i["message"] for i in result["issues"] if i["level"] == "error"]
            raise ValidationFailed("; ".join(errors) or "nothing to create")
        created = self.store.create_tasks_bulk(plan["project_id"], backlog.bulk_items(result))
        keys = [t.key for t in created]
        if tasks is not None:
            edited = dict(plan["result"] or {})
            edited["tasks"] = tasks
            self.store.update_plan(plan_id, result=edited)
        self.store.update_plan(
            plan_id, expected_status="ready", status="applied", applied_keys=keys
        )
        self._event(plan["project_id"], plan_id, "plan_applied", f"plan applied: {', '.join(keys)}")
        return {"created": keys, "plan": self.store.get_plan(plan_id)}

    def discard(self, plan_id: str) -> dict[str, Any]:
        return self.store.update_plan(
            plan_id, expected_status=("ready", "failed", "cancelled"), status="discarded"
        )

    def _event(self, project_id: str, plan_id: str, kind: str, message: str) -> None:
        self.store.add_event(project_id, EventIn(kind, message, payload={"plan_id": plan_id}))


def _plan_settings(plan: dict[str, Any], settings: Any) -> Any:
    """Settings with the planner provider/model/effort recorded when the plan was requested."""
    if plan.get("harness") not in HARNESS_EFFORTS:
        return settings
    return settings.model_copy(
        update={
            "planner_harness": plan["harness"],
            "planner_model": plan.get("requested_model") or settings.planner_model,
            "planner_effort": plan.get("effort") or settings.planner_effort,
        }
    )


def _plan_rules(plan: dict[str, Any], settings: Any) -> str:
    """Rules frozen with the request; plans saved before that existed use today's rules."""
    routing = plan.get("routing") or {}
    if "project_rules" in routing:
        return str(routing["project_rules"] or "")
    return rules_for(settings.project_rules, settings.project_rules_roles, "planner")


def _overview(repo: Any, sha: str) -> str:
    """File list and README excerpt for planners that cannot read the project."""
    files = repo.tracked_files(sha, limit=400)
    parts = ["Files:", *files]
    for name in ("README.md", "README.rst", "README.txt", "readme.md"):
        if name in files:
            text = repo.show_file(sha, name, max_bytes=8000) or ""
            parts += ["", f"{name}:", text]
            break
    return "\n".join(parts)


def _pause_text(pause: Any) -> str:
    return (
        f"Vorsorgliche Pause: {harness_label(pause.harness)} "
        f"{WINDOW_LABELS.get(pause.window, pause.window)} bei {round(pause.utilization * 100)} % "
        f"(Schwelle {pause.threshold} %). Der Plan ist gespeichert und startet selbstständig ab "
        f"{local_time(pause.resume_at, with_date=True)}."
    )


def _now() -> Any:
    from datetime import UTC, datetime

    return datetime.now(UTC).replace(microsecond=0)
