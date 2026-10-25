"""Task, run and review endpoints of the dashboard.

Only predefined controls are exposed: task CRUD, project settings that select
from allowlists, and run start/pause/resume/stop. No request can supply a
command line, a file path to execute, or free-form Git arguments. The request
guard in ``aido.web.app`` (loopback Host, same-origin POST) applies to all of
them.
"""

from __future__ import annotations

import functools
import json
import re
from typing import Any, Literal

from fastapi import APIRouter, Query, Response
from fastapi.responses import JSONResponse, PlainTextResponse
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from aido.engine.report import build_report, render_markdown
from aido.engine.scheduler import Orchestrator, RunStartError
from aido.engine.service import LEASE_SCOPE, SchedulerService
from aido.models import ProjectSettings, Run, RunLimits, Task
from aido.storage.engine import ConflictError, NotFoundError, ValidationFailed

MAX_TITLE = 200
MAX_TEXT = 20_000
MAX_IMPORT = 200_000
RUN_ACTIONS = ("pause", "resume", "stop-after-current", "stop", "close")


class TaskIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=MAX_TITLE)
    description: str = Field(default="", max_length=MAX_TEXT)
    acceptance: str = Field(default="", max_length=MAX_TEXT)
    priority: int = Field(default=100, ge=0, le=10_000)
    depends_on: list[str] = Field(default_factory=list, max_length=50)
    locked: bool = False


class TaskPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, min_length=1, max_length=MAX_TITLE)
    description: str | None = Field(default=None, max_length=MAX_TEXT)
    acceptance: str | None = Field(default=None, max_length=MAX_TEXT)
    priority: int | None = Field(default=None, ge=0, le=10_000)
    position: int | None = Field(default=None, ge=0, le=1_000_000)
    depends_on: list[str] | None = Field(default=None, max_length=50)
    locked: bool | None = None


class ImportIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    format: Literal["json", "markdown"]
    content: str = Field(min_length=1, max_length=MAX_IMPORT)


class SettingsPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int = Field(ge=1)
    settings: dict[str, Any]


class RunIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    limits: RunLimits = Field(default_factory=RunLimits)


def _error(status: int, detail: str) -> JSONResponse:
    return JSONResponse({"detail": detail}, status_code=status)


def task_out(task: Task, keys: dict[str, str], ready: set[str]) -> dict[str, Any]:
    return {
        "id": task.id,
        "key": task.key,
        "title": task.title,
        "description": task.description,
        "acceptance": task.acceptance,
        "priority": task.priority,
        "position": task.position,
        "status": task.status.value,
        "ready": task.id in ready,
        "locked": task.locked,
        "depends_on": [keys.get(d, d) for d in task.depends_on],
        "attempt": task.attempt,
        "correction_rounds": task.correction_rounds,
        "technical_retries": task.technical_retries,
        "run_id": task.run_id,
        "branch": task.branch,
        "base_sha": task.base_sha,
        "head_sha": task.head_sha,
        "integrated_sha": task.integrated_sha,
        "feedback": [f.model_dump() for f in task.feedback or []],
        "status_reason": task.status_reason,
        "updated_at": task.updated_at.isoformat(),
    }


def run_out(run: Run) -> dict[str, Any]:
    return {
        "id": run.id,
        "project_id": run.project_id,
        "state": run.state.value,
        "control": run.control.value,
        "state_reason": run.state_reason,
        "agent_mode": run.settings.agent_mode,
        "settings_version": run.settings_version,
        "limits": run.limits.model_dump(mode="json"),
        "base_branch": run.base_branch,
        "base_sha": run.base_sha,
        "integration_branch": run.integration_branch,
        "integration_sha": run.integration_sha,
        "active_task_id": run.active_task_id,
        "resume_at": run.resume_at.isoformat() if run.resume_at else None,
        "tasks_completed": run.tasks_completed,
        "started_at": run.started_at.isoformat(),
        "updated_at": run.updated_at.isoformat(),
        "finished_at": run.finished_at.isoformat() if run.finished_at else None,
    }


def parse_markdown_backlog(text: str) -> list[TaskIn]:
    """``## Title`` sections; optional ``Priority:``, ``Depends:`` and ``Acceptance:`` lines."""
    tasks: list[TaskIn] = []
    for block in re.split(r"(?m)^##\s+", text)[1:]:
        lines = block.splitlines()
        title = lines[0].strip()
        description: list[str] = []
        acceptance: list[str] = []
        priority = 100
        depends: list[str] = []
        target = description
        for line in lines[1:]:
            stripped = line.strip()
            lowered = stripped.lower()
            if lowered.startswith("priority:"):
                value = stripped.split(":", 1)[1].strip()
                priority = int(value) if value.isdigit() else priority
            elif lowered.startswith(("depends:", "depends on:")):
                value = stripped.split(":", 1)[1]
                depends = [d.strip() for d in value.split(",") if d.strip()]
            elif lowered.startswith(("acceptance:", "acceptance criteria:")):
                target = acceptance
                rest = stripped.split(":", 1)[1].strip()
                if rest:
                    acceptance.append(rest)
            else:
                target.append(line)
        tasks.append(
            TaskIn(
                title=title[:MAX_TITLE],
                description="\n".join(description).strip(),
                acceptance="\n".join(acceptance).strip(),
                priority=priority,
                depends_on=depends,
            )
        )
    return tasks


def engine_router(orchestrator: Orchestrator, service: SchedulerService | None) -> APIRouter:
    router = APIRouter(prefix="/api")
    store = orchestrator.store

    def tasks_payload(project_id: str) -> dict[str, Any]:
        tasks = store.list_tasks(project_id)
        keys = {t.id: t.key for t in tasks}
        ready = orchestrator.ready_task_ids(project_id)
        return {"tasks": [task_out(t, keys, ready) for t in tasks]}

    def guard(func: Any) -> Any:
        """Map domain errors to HTTP answers with safe messages."""

        @functools.wraps(func)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            try:
                return func(*args, **kwargs)
            except NotFoundError as exc:
                return _error(404, str(exc))
            except (ConflictError, RunStartError) as exc:
                return _error(409, str(exc))
            except ValidationFailed as exc:
                return _error(422, str(exc))

        return wrapper

    @router.get("/test-commands")
    def test_commands() -> dict[str, Any]:
        return {
            "commands": [
                {"id": key, "argv": list(argv)} for key, argv in orchestrator.test_commands.items()
            ]
        }

    @router.get("/scheduler")
    def scheduler_status() -> dict[str, Any]:
        lease = store.lease_info(LEASE_SCOPE)
        return {
            "embedded": service is not None,
            "holds_lease": bool(service and service.holds_lease),
            "lease_owner": lease["owner_id"] if lease else None,
            "lease_expires_at": lease["expires_at"] if lease else None,
            "last_error": service.last_error if service else None,
        }

    @router.get("/projects/{project_id}/settings", response_model=None)
    @guard
    def get_settings(project_id: str) -> dict[str, Any]:
        settings, version = store.get_settings(project_id)
        return {"version": version, "settings": settings.model_dump()}

    @router.patch("/projects/{project_id}/settings", response_model=None)
    @guard
    def patch_settings(project_id: str, payload: SettingsPatch) -> Any:
        current, _ = store.get_settings(project_id)
        merged = {**current.model_dump(), **payload.settings}
        try:
            settings = ProjectSettings.model_validate(merged)
        except ValidationError as exc:
            errors = [
                {"loc": [str(p) for p in e.get("loc", ())], "msg": str(e.get("msg", ""))}
                for e in exc.errors()
            ]
            return JSONResponse({"detail": errors}, status_code=422)
        if settings.test_command_id and settings.test_command_id not in orchestrator.test_commands:
            return _error(422, "unknown test command id; add it to config.yaml first")
        version = store.update_settings(project_id, settings, payload.version)
        return {"version": version, "settings": settings.model_dump()}

    @router.get("/projects/{project_id}/tasks", response_model=None)
    @guard
    def list_tasks(project_id: str) -> Any:
        if not store.project_exists(project_id):
            return _error(404, "project not found")
        return tasks_payload(project_id)

    @router.post("/projects/{project_id}/tasks", status_code=201, response_model=None)
    @guard
    def create_task(project_id: str, payload: TaskIn) -> Any:
        task = store.create_task(project_id, **payload.model_dump())
        if service:
            service.wake()
        return task_out(task, {t.id: t.key for t in store.list_tasks(project_id)}, set())

    @router.post("/projects/{project_id}/tasks/import", status_code=201, response_model=None)
    @guard
    def import_tasks(project_id: str, payload: ImportIn) -> Any:
        if not store.project_exists(project_id):
            return _error(404, "project not found")
        try:
            if payload.format == "json":
                raw = json.loads(payload.content)
                items = raw.get("tasks", raw) if isinstance(raw, dict) else raw
                if not isinstance(items, list):
                    return _error(422, 'JSON must be a list of tasks or {"tasks": [...]}')
                parsed = [TaskIn.model_validate(item) for item in items]
            else:
                parsed = parse_markdown_backlog(payload.content)
        except (json.JSONDecodeError, ValidationError, ValueError):
            return _error(422, "the backlog could not be parsed")
        if not parsed:
            return _error(422, "no tasks found")
        created = [store.create_task(project_id, **item.model_dump()).key for item in parsed]
        return {"created": created}

    @router.patch("/tasks/{task_id}", response_model=None)
    @guard
    def patch_task(task_id: str, payload: TaskPatch) -> Any:
        task = store.update_task(task_id, **payload.model_dump(exclude_none=True))
        return tasks_payload(task.project_id)

    @router.post("/tasks/{task_id}/{action}", response_model=None)
    @guard
    def task_action(task_id: str, action: str) -> Any:
        if action == "requeue":
            task = store.requeue_task(task_id)
        elif action == "cancel":
            task = store.cancel_task(task_id)
        else:
            return _error(404, "unknown action")
        if service:
            service.wake()
        return tasks_payload(task.project_id)

    @router.get("/projects/{project_id}/runs", response_model=None)
    @guard
    def list_runs(project_id: str) -> Any:
        if not store.project_exists(project_id):
            return _error(404, "project not found")
        return {"runs": [run_out(r) for r in store.list_runs(project_id)]}

    @router.post("/projects/{project_id}/runs", status_code=201, response_model=None)
    @guard
    def start_run(project_id: str, payload: RunIn | None = None) -> Any:
        if not store.project_exists(project_id):
            return _error(404, "project not found")
        run = orchestrator.start_run(project_id, (payload or RunIn()).limits)
        if service:
            service.wake()
        return run_out(run)

    @router.get("/runs/{run_id}", response_model=None)
    @guard
    def get_run(run_id: str) -> Any:
        run = store.get_run(run_id)
        active = None
        if run.active_task_id:
            task = store.get_task(run.active_task_id)
            active = {
                "id": task.id,
                "key": task.key,
                "title": task.title,
                "status": task.status.value,
                "attempt": task.attempt,
                "head_sha": task.head_sha,
            }
        calls = store.list_agent_calls(run_id=run_id)
        running = [
            {
                "role": c.role,
                "harness": c.harness,
                "model": c.requested_model,
                "started_at": c.started_at.isoformat(),
            }
            for c in calls
            if c.status == "running"
        ]
        return {
            **run_out(run),
            "active_task": active,
            "running_calls": running,
            "checkpoint": store.latest_checkpoint(run_id),
        }

    @router.post("/runs/{run_id}/{action}", response_model=None)
    @guard
    def run_action(run_id: str, action: str) -> Any:
        if action not in RUN_ACTIONS:
            return _error(404, "unknown action")
        run = orchestrator.control(run_id, action)
        if service:
            service.wake()
        return run_out(run)

    @router.get("/runs/{run_id}/events", response_model=None)
    @guard
    def run_events(run_id: str, after: int = Query(default=0, ge=0)) -> Any:
        run = store.get_run(run_id)
        keys = {t.id: t.key for t in store.list_tasks(run.project_id)}
        events = store.events(project_id=run.project_id, after_id=after, limit=500)
        return {
            "events": [
                {
                    "id": e.id,
                    "run_id": e.run_id,
                    "task": keys.get(e.task_id or ""),
                    "type": e.type,
                    "message": e.message,
                    "at": e.observed_at.isoformat() if e.observed_at else None,
                }
                for e in events
                if e.run_id in (None, run_id)
            ]
        }

    @router.get("/runs/{run_id}/reviews", response_model=None)
    @guard
    def run_reviews(run_id: str) -> Any:
        run = store.get_run(run_id)
        keys = {t.id: t.key for t in store.list_tasks(run.project_id)}
        return {
            "reviews": [
                {
                    "task": keys.get(r.task_id, r.task_id),
                    "attempt": r.attempt,
                    "reviewer": r.harness,
                    "role": r.reviewer_role,
                    "requested_model": r.requested_model,
                    "observed_model": r.observed_model,
                    "sha": r.reviewed_sha,
                    "verdict": r.verdict.value,
                    "summary": r.summary,
                    "findings": [f.model_dump() for f in r.findings],
                    "created_at": r.created_at.isoformat(),
                }
                for r in store.reviews(run_id=run_id)
            ],
            "tests": [
                {
                    "task": keys.get(t.task_id, t.task_id),
                    "sha": t.sha,
                    "command_id": t.command_id,
                    "status": t.status,
                    "exit_code": t.exit_code,
                    "finished_at": t.finished_at.isoformat(),
                }
                for t in store.test_executions(run_id=run_id)
            ],
        }

    @router.get("/runs/{run_id}/report", response_model=None)
    @guard
    def run_report(
        run_id: str, format: Literal["json", "md"] = Query(default="json")
    ) -> Response | dict[str, Any]:
        report = build_report(store, run_id)
        if format == "md":
            return PlainTextResponse(
                render_markdown(report),
                media_type="text/markdown; charset=utf-8",
                headers={"Content-Disposition": f'attachment; filename="run-{run_id}.md"'},
            )
        return report

    return router
