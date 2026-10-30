"""Task, run, agent, planning and Git endpoints of the dashboard.

Only predefined controls are exposed: task CRUD, project settings that select
from allowlists, run controls, messages to agents, plans that the user
confirms, and Git completion steps with explicit confirmation. No request can
supply a command line, a file path to execute, or free-form Git arguments.
The request guard in ``aido.web.app`` (loopback Host, same-origin POST)
applies to all of them. Error texts are German and say what to do.
"""

from __future__ import annotations

import functools
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, Query, Response
from fastapi.responses import JSONResponse, PlainTextResponse
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from aido.agents.process import redact
from aido.agents.transcript import entries_for
from aido.engine import backlog, checkpoints, handoff
from aido.engine.advisory import is_advisory_role
from aido.engine.advisory_step import advisory_view
from aido.engine.checkpoints import RestoreError
from aido.engine.finalize import FinalizeError, cleanup, finalize_run, git_overview
from aido.engine.github import GitHubService, RemoteError
from aido.engine.narrative import STATE_LABELS, describe, harness, reason_de
from aido.engine.overview import agent_lanes, attention, board, quota, usage_totals
from aido.engine.planning import PlanningService
from aido.engine.report import build_report, render_markdown
from aido.engine.routing import RoutingError
from aido.engine.scheduler import Orchestrator, QualityStop, RunStartError
from aido.engine.service import LEASE_SCOPE, SchedulerService
from aido.git.repo import GitError
from aido.models import (
    ACTIVE_TASK_STATUSES,
    CLAUDE_EFFORTS,
    CODEX_EFFORTS,
    ProjectSettings,
    Run,
    RunLimits,
    Task,
    TaskStatus,
)
from aido.storage.engine import ConflictError, NotFoundError, ValidationFailed

MAX_TITLE = 200
MAX_TEXT = 20_000
MAX_IMPORT = 200_000
MAX_MESSAGE = 4000
RUN_ACTIONS = ("pause", "resume", "stop-after-current", "stop", "close")
OUTPUT_CHUNK = 400_000

FIELD_LABELS = {
    "base_branch": "Basis-Branch",
    "agent_mode": "Agentenmodus",
    "test_command_id": "Testbefehl",
    "isolation": "Sicherheitsstufe",
    "trusted_local_code": "Vertrauenswürdig",
    "max_correction_rounds": "Max. Korrekturrunden",
    "max_technical_retries": "Max. technische Wiederholungen",
    "worker_harness": "Worker-Anbieter",
    "worker_model": "Worker-Modell",
    "worker_effort": "Worker-Effort",
    "reviewer_harness": "Reviewer-Anbieter",
    "reviewer_model": "Reviewer-Modell",
    "reviewer_effort": "Reviewer-Effort",
    "planner_harness": "Planer-Anbieter",
    "planner_model": "Planer-Modell",
    "planner_effort": "Planer-Effort",
    "merge_mode": "Übernahme-Modus",
    "target_branch": "Zielbranch",
    "worker_timeout_minutes": "Worker-Zeitlimit",
    "reviewer_timeout_minutes": "Reviewer-Zeitlimit",
    "planner_timeout_minutes": "Planer-Zeitlimit",
    "test_timeout_minutes": "Test-Zeitlimit",
    "review_diff_budget_kb": "Review: max. Änderungsumfang",
    "project_rules": "Projektregeln",
    "project_rules_roles": "Projektregeln für Rollen",
}

PROFILES = {
    "automatisch": {
        "label": "Automatisch (lernend)",
        "explain": "AIDO wählt Modell und Effort je Aufgabe innerhalb Ihrer Anbieter: sparsam bei "
        "kleinen, stärker bei großen oder sensiblen Aufgaben, und passt das anhand der "
        "Ergebnisse an. Ihre Anbieterwahl bleibt unverändert.",
        "settings": {
            "worker_model": "auto",
            "worker_effort": "auto",
            "reviewer_model": "auto",
            "reviewer_effort": "auto",
            "planner_model": "auto",
            "planner_effort": "auto",
            "max_correction_rounds": 2,
        },
    },
    "sparsam": {
        "label": "Sparsam",
        "explain": "Weniger Kontingent je Aufgabe: mittlerer Effort, eine Korrekturrunde. Für "
        "klar beschriebene, kleine Aufgaben.",
        "settings": {
            "worker_model": "sonnet",
            "worker_effort": "medium",
            "reviewer_effort": "medium",
            "max_correction_rounds": 1,
        },
    },
    "ausgewogen": {
        "label": "Ausgewogen (Standard)",
        "explain": "Gründliche Erstumsetzung, damit selten nachgebessert werden muss; zwei "
        "Korrekturrunden.",
        "settings": {
            "worker_model": "sonnet",
            "worker_effort": "high",
            "reviewer_effort": "high",
            "max_correction_rounds": 2,
        },
    },
    "gruendlich": {
        "label": "Gründlich",
        "explain": "Stärkstes Modell und höchster Effort für schwierige Aufgaben; verbraucht "
        "deutlich mehr Kontingent.",
        "settings": {
            "worker_model": "opus",
            "worker_effort": "xhigh",
            "reviewer_effort": "xhigh",
            "max_correction_rounds": 3,
        },
    },
}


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
    # The user saw the quality hints (too large, no acceptance criteria) and starts anyway.
    accept_quality_warnings: bool = False


class MessageIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str = Field(min_length=1, max_length=MAX_MESSAGE)


class AdvisoryDecisionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sha: str = Field(pattern=r"^[0-9a-f]{40}$")
    choice: Literal["claude-code", "codex-cli", "continue"]


class MoveIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    column: Literal["planned", "ready", "blocked", "cancelled"]


class PlanIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    request: str = Field(min_length=10, max_length=MAX_TEXT)
    context: str = Field(default="", max_length=MAX_TEXT)


class PlanTasksIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tasks: list[dict[str, Any]] | None = Field(default=None, max_length=200)


class FinalizeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    target_branch: str | None = Field(default=None, max_length=200)
    confirm: bool = False


class PushIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    branch: str = Field(min_length=1, max_length=200)
    confirm: bool = False


class GitHubActionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    confirm: bool = False
    expected_sha: str | None = Field(default=None, pattern=r"^[0-9a-f]{40}$")


class RestoreIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sha: str = Field(pattern=r"^[0-9a-f]{40}$")
    expected_head: str | None = Field(default=None, pattern=r"^[0-9a-f]{40}$")
    confirm: bool = False


class ConfirmIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    confirm: bool = False


class CleanupIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    branches: list[str] = Field(min_length=1, max_length=500)
    confirm: bool = False


class ModelCheckIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    harness: Literal["claude-code", "codex-cli"]
    model: str = Field(min_length=1, max_length=64)
    effort: str | None = Field(default=None, max_length=16)


def _error(status: int, detail: str, **extra: Any) -> JSONResponse:
    return JSONResponse({"detail": detail, **extra}, status_code=status)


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
        "reason_de": reason_de(task.status_reason),
        "updated_at": task.updated_at.isoformat(),
    }


def run_out(run: Run) -> dict[str, Any]:
    return {
        "id": run.id,
        "project_id": run.project_id,
        "state": run.state.value,
        "state_label": STATE_LABELS.get(run.state.value, run.state.value),
        "control": run.control.value,
        "state_reason": run.state_reason,
        "reason_de": reason_de(run.state_reason),
        "agent_mode": run.settings.agent_mode,
        "isolation": run.settings.isolation,
        "max_correction_rounds": run.settings.max_correction_rounds,
        "worker": f"{harness(run.settings.worker_harness)} {run.settings.worker_model}",
        "reviewer": f"{harness(run.settings.reviewer_harness)} {run.settings.reviewer_model}",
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


def call_out(call: Any, keys: dict[str, str]) -> dict[str, Any]:
    return {
        "id": call.id,
        "run_id": call.run_id,
        "task": keys.get(call.task_id, call.task_id),
        "task_id": call.task_id,
        "role": call.role,
        "kind": call.kind,
        "harness": call.harness,
        "harness_label": harness(call.harness),
        "model": call.requested_model,
        "observed_model": call.observed_model,
        "effort": call.effort,
        "status": call.status,
        "error_category": call.error_category,
        "error": (call.error_detail or "").splitlines()[0][:300] if call.error_detail else None,
        "session_id": call.session_id,
        "started_at": call.started_at.isoformat(),
        "finished_at": call.finished_at.isoformat() if call.finished_at else None,
        "duration_seconds": call.duration_seconds,
        "usage": call.usage,
        "has_output": bool(call.stream_path and Path(call.stream_path).is_file()),
        # Provider (the user's setting), model/effort and why (aido.engine.routing).
        "routing": call.routing,
    }


def settings_errors(exc: ValidationError) -> list[dict[str, str]]:
    errors = []
    for error in exc.errors():
        loc = [str(p) for p in error.get("loc", ())]
        field = loc[-1] if loc else ""
        message = str(error.get("msg", "")).removeprefix("Value error, ")
        errors.append(
            {
                "field": field,
                "label": FIELD_LABELS.get(field, field or "Einstellung"),
                "message": _german(message),
            }
        )
    return errors


def _german(message: str) -> str:
    replacements = (
        (r"^Input should be greater than or equal to (\d+)$", r"Wert muss mindestens \1 sein"),
        (r"^Input should be less than or equal to (\d+)$", r"Wert darf höchstens \1 sein"),
        (r"^Input should be a valid integer.*$", "bitte eine ganze Zahl eingeben"),
        (r"^Input should be a valid boolean.*$", "bitte Ja oder Nein wählen"),
        (r"^Input should be (.+)$", r"erlaubt ist: \1"),
        (r"^Extra inputs are not permitted$", "unbekannte Einstellung"),
        (r"^invalid branch name$", "ungültiger Branch-Name"),
        (
            r"^(\w+) effort '(.+)' is not supported by (.+); choose one of (.+)$",
            r"Effort '\2' wird von \3 nicht unterstützt; möglich: \4",
        ),
    )
    for pattern, replacement in replacements:
        if re.match(pattern, message):
            return re.sub(pattern, replacement, message)
    return message


def power_status() -> dict[str, Any]:
    """Whether Windows may go to sleep while AIDO works (read-only query)."""
    if sys.platform != "win32":
        return {"supported": False, "note": "Nur unter Windows geprüft."}
    try:
        completed = subprocess.run(  # noqa: S603 - fixed argument list
            ["powercfg", "/query", "SCHEME_CURRENT", "SUB_SLEEP", "STANDBYIDLE"],  # noqa: S607
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return {"supported": False, "note": "Energieeinstellungen nicht lesbar."}
    values = re.findall(r"0x([0-9a-fA-F]{8})", completed.stdout)
    if len(values) < 2:
        return {"supported": False, "note": "Energieeinstellungen nicht lesbar."}
    ac, dc = (int(v, 16) for v in values[-2:])
    return {
        "supported": True,
        "sleep_after_minutes_ac": ac // 60,
        "sleep_after_minutes_dc": dc // 60,
        "warning": (
            "Windows geht im Netzbetrieb nach "
            f"{ac // 60} Minuten Inaktivität in den Energiesparmodus. AIDO hält den Rechner "
            "wach, solange ein Run aktiv ist; Zuklappen oder manuelles Schlafen stoppt die Arbeit."
            if ac
            else ""
        ),
    }


def engine_router(
    orchestrator: Orchestrator,
    service: SchedulerService | None,
    planning: PlanningService | None = None,
    github: GitHubService | None = None,
) -> APIRouter:
    router = APIRouter(prefix="/api")
    store = orchestrator.store
    planning = planning or PlanningService(orchestrator)
    github = github or GitHubService(orchestrator)

    def keys_of(project_id: str) -> dict[str, str]:
        return {t.id: t.key for t in store.list_tasks(project_id)}

    def tasks_payload(project_id: str) -> dict[str, Any]:
        tasks = store.list_tasks(project_id)
        keys = {t.id: t.key for t in tasks}
        ready = orchestrator.ready_task_ids(project_id)
        return {"tasks": [task_out(t, keys, ready) for t in tasks]}

    def wake() -> None:
        if service:
            service.wake()

    def guard(func: Any) -> Any:
        """Map domain errors to HTTP answers with safe, German messages."""

        @functools.wraps(func)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            try:
                return func(*args, **kwargs)
            except NotFoundError as exc:
                return _error(404, _not_found(str(exc)))
            except (ConflictError, RunStartError, FinalizeError) as exc:
                return _error(409, reason_de(str(exc)) or str(exc))
            except ValidationFailed as exc:
                return _error(422, str(exc))
            except (RemoteError, RestoreError) as exc:
                return _error(409, str(exc))
            except GitError as exc:
                return _error(502, f"Git-Fehler: {exc}")

        return wrapper

    # --- system ----------------------------------------------------------------------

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
            "keep_awake": bool(service and service.keeping_awake),
        }

    @router.get("/catalog")
    def catalog() -> dict[str, Any]:
        if orchestrator.catalog is None:
            return {
                "harnesses": [],
                "efforts": {"claude-code": CLAUDE_EFFORTS, "codex-cli": CODEX_EFFORTS},
            }
        return {"harnesses": [h.to_json() for h in orchestrator.catalog.harnesses()]}

    @router.post("/catalog/check", response_model=None)
    @guard
    def check_model(payload: ModelCheckIn) -> Any:
        if orchestrator.catalog is None:
            return _error(409, "Kein Modellkatalog verfügbar.")
        if not orchestrator._allow_real:  # noqa: SLF001
            return _error(
                409,
                "Echte Agentenaufrufe sind ausgeschaltet (config.yaml: allow_real_agent_calls).",
            )
        outcome = orchestrator.catalog.probe_model(payload.harness, payload.model, payload.effort)
        store.add_model_check(
            payload.harness,
            payload.model,
            payload.effort,
            bool(outcome["ok"]),
            outcome.get("observed"),
            str(outcome.get("detail", "")),
        )
        return {
            "result": outcome,
            "model": orchestrator.catalog.find(payload.harness, payload.model).to_json()
            if orchestrator.catalog.find(payload.harness, payload.model)
            else None,
        }

    @router.get("/sandbox")
    def sandbox_status() -> dict[str, Any]:
        provider = orchestrator.sandbox
        if provider is None:
            return {"available": False, "latest": None}
        latest = provider.latest()
        if latest:
            latest = {**latest, "checked_at": latest["checked_at"].isoformat()}
        return {
            "available": True,
            "backend": provider.name,
            "label": provider.sandbox.label,
            "latest": latest,
        }

    @router.post("/sandbox/verify", response_model=None)
    @guard
    def sandbox_verify() -> Any:
        provider = orchestrator.sandbox
        if provider is None:
            return _error(409, "Keine Sandbox konfiguriert.")
        latest = provider.verify_now()
        return {**latest, "checked_at": latest["checked_at"].isoformat()}

    @router.get("/quota", response_model=None)
    @guard
    def quota_status(project_id: str | None = None) -> Any:
        return quota(orchestrator, project_id)

    @router.post("/quota/refresh", response_model=None)
    @guard
    def quota_refresh(project_id: str | None = None) -> Any:
        """Reads Codex usage now (codex app-server, no model call)."""
        return quota(orchestrator, project_id, refresh=True)

    @router.get("/power")
    def power() -> dict[str, Any]:
        return power_status()

    @router.get("/profiles")
    def profiles() -> dict[str, Any]:
        return {"profiles": PROFILES}

    @router.get("/templates/{name}", response_model=None)
    def template(name: str) -> Response:
        if name not in backlog.TEMPLATES:
            return _error(404, "Vorlage nicht gefunden.")
        media, content = backlog.TEMPLATES[name]
        return PlainTextResponse(
            content,
            media_type=media,
            headers={"Content-Disposition": f'attachment; filename="{name}"'},
        )

    # --- settings ----------------------------------------------------------------------

    @router.get("/projects/{project_id}/settings", response_model=None)
    @guard
    def get_settings(project_id: str) -> dict[str, Any]:
        settings, version = store.get_settings(project_id)
        return {"version": version, "settings": settings.model_dump(), "labels": FIELD_LABELS}

    @router.patch("/projects/{project_id}/settings", response_model=None)
    @guard
    def patch_settings(project_id: str, payload: SettingsPatch) -> Any:
        current, _ = store.get_settings(project_id)
        merged = {**current.model_dump(), **payload.settings}
        try:
            settings = ProjectSettings.model_validate(merged)
        except ValidationError as exc:
            errors = settings_errors(exc)
            text = "; ".join(f"{e['label']}: {e['message']}" for e in errors)
            return JSONResponse({"detail": text, "errors": errors}, status_code=422)
        if settings.test_command_id and settings.test_command_id not in orchestrator.test_commands:
            return _error(
                422,
                "Unbekannter Testbefehl; bitte zuerst in config.yaml unter test_commands "
                "eintragen.",
            )
        version = store.update_settings(project_id, settings, payload.version)
        warnings = []
        if settings.agent_mode == "real" and orchestrator.catalog is not None:
            for role in ("worker", "reviewer", "planner"):
                try:
                    orchestrator.routing.preview(settings, role)
                except RoutingError as exc:
                    warnings.append(f"{FIELD_LABELS[f'{role}_model']}: {exc}")
        return {"version": version, "settings": settings.model_dump(), "warnings": warnings}

    # --- tasks -------------------------------------------------------------------------

    @router.get("/projects/{project_id}/tasks", response_model=None)
    @guard
    def list_tasks(project_id: str) -> Any:
        if not store.project_exists(project_id):
            return _error(404, "Projekt nicht gefunden.")
        return tasks_payload(project_id)

    @router.post("/projects/{project_id}/tasks", status_code=201, response_model=None)
    @guard
    def create_task(project_id: str, payload: TaskIn) -> Any:
        task = store.create_task(project_id, **payload.model_dump())
        wake()
        return task_out(task, keys_of(project_id), set())

    @router.post("/projects/{project_id}/tasks/import/preview", response_model=None)
    @guard
    def import_preview(project_id: str, payload: ImportIn) -> Any:
        if not store.project_exists(project_id):
            return _error(404, "Projekt nicht gefunden.")
        items, issues = backlog.parse(payload.format, payload.content)
        return backlog.preview(items, issues, store.list_tasks(project_id))

    @router.post("/projects/{project_id}/tasks/import", status_code=201, response_model=None)
    @guard
    def import_tasks(project_id: str, payload: ImportIn) -> Any:
        if not store.project_exists(project_id):
            return _error(404, "Projekt nicht gefunden.")
        items, issues = backlog.parse(payload.format, payload.content)
        result = backlog.preview(items, issues, store.list_tasks(project_id))
        if not result["can_import"]:
            errors = [i["message"] for i in result["issues"] if i["level"] == "error"]
            detail = (
                "Import nicht möglich: " + " ".join(errors)
                if errors
                else "Keine neue Aufgabe zu importieren (alle sind schon vorhanden)."
            )
            return _error(422, detail, preview=result)
        created = store.create_tasks_bulk(project_id, backlog.bulk_items(result))
        wake()
        return {
            "created": [t.key for t in created],
            "skipped": [r["title"] for r in result["tasks"] if r["duplicate_of"]],
        }

    @router.get("/tasks/{task_id}", response_model=None)
    @guard
    def task_detail(task_id: str) -> Any:
        task = store.get_task(task_id)
        keys = keys_of(task.project_id)
        ready = orchestrator.ready_task_ids(task.project_id)
        events = store.events(task_id=task_id, limit=1000)
        return {
            "task": task_out(task, keys, ready),
            "revisions": store.list_revisions(task_id),
            "tests": [
                {
                    "sha": t.sha,
                    "command_id": t.command_id,
                    "status": t.status,
                    "exit_code": t.exit_code,
                    "finished_at": t.finished_at.isoformat(),
                    "run_id": t.run_id,
                }
                for t in store.test_executions(task_id=task_id)
            ],
            "reviews": [
                {
                    "sha": r.reviewed_sha,
                    "verdict": r.verdict.value,
                    "harness": r.harness,
                    "harness_label": harness(r.harness),
                    "model": r.requested_model,
                    "observed_model": r.observed_model,
                    "summary": r.summary,
                    "independence": r.independence,
                    "findings": [f.model_dump() for f in r.findings],
                    "created_at": r.created_at.isoformat(),
                    "attempt": r.attempt,
                    "context_complete": r.context_complete,
                    "missing_context": list(r.missing_context),
                    "coverage": r.coverage,
                    "fully_covered": r.fully_covered,
                    "role": r.reviewer_role,
                    "advisory": is_advisory_role(r.reviewer_role),
                }
                for r in store.reviews(task_id=task_id)
            ],
            "advisory": advisory_view(store, task),
            "calls": [call_out(c, keys) for c in store.list_agent_calls(task_id=task_id)],
            "messages": store.messages(task_id=task_id),
            "timeline": [_event_out(e, keys, {task.id: task.title}) for e in events],
        }

    @router.patch("/tasks/{task_id}", response_model=None)
    @guard
    def patch_task(task_id: str, payload: TaskPatch) -> Any:
        task = store.update_task(task_id, **payload.model_dump(exclude_none=True))
        return tasks_payload(task.project_id)

    @router.post("/tasks/{task_id}/messages", status_code=201, response_model=None)
    @guard
    def post_message(task_id: str, payload: MessageIn) -> Any:
        task = store.get_task(task_id)
        if task.status in (TaskStatus.COMPLETED, TaskStatus.CANCELLED, TaskStatus.INTEGRATED):
            return _error(
                409,
                "Die Aufgabe ist abgeschlossen – es folgt kein Agentenlauf mehr, der die "
                "Nachricht lesen könnte. Legen Sie dafür eine neue Aufgabe an.",
            )
        message = store.add_message(task_id, payload.text)
        running = store.running_agent_call(task_id)
        live = False
        if running is not None and running.role == "worker":
            settings = store.get_run(running.run_id).settings
            agents = orchestrator.agents_for(settings)
            live = bool(getattr(agents.worker, "live_messages", False))
        if live:
            delivery = (
                "live",
                "Wird in die laufende Sitzung von "
                f"{harness(running.harness)} übergeben (innerhalb weniger Sekunden).",
            )
        elif task.status in ACTIVE_TASK_STATUSES or task.status is TaskStatus.QUEUED:
            delivery = (
                "next",
                "Wird beim nächsten Agentenlauf dieser Aufgabe mitgegeben (z. B. Korrektur). "
                "Wird die Aufgabe ohne weiteren Lauf freigegeben, verfällt die Nachricht.",
            )
        else:
            delivery = (
                "next",
                "Wird beim nächsten Versuch mitgegeben, wenn Sie die Aufgabe neu einplanen.",
            )
        return {"message": message, "delivery": delivery[0], "explain": delivery[1]}

    @router.get("/tasks/{task_id}/messages", response_model=None)
    @guard
    def list_messages(task_id: str) -> Any:
        store.get_task(task_id)
        return {"messages": store.messages(task_id=task_id)}

    @router.post("/tasks/{task_id}/answer", response_model=None)
    @guard
    def answer(task_id: str, payload: MessageIn) -> Any:
        task = store.get_task(task_id)
        question = (task.status_reason or "").removeprefix("question: ")
        store.add_message(
            task_id, f"Antwort auf die Rückfrage „{question}“: {payload.text}", kind="answer"
        )
        store.requeue_task(task_id)
        wake()
        return tasks_payload(task.project_id)

    @router.post("/tasks/{task_id}/move", response_model=None)
    @guard
    def move(task_id: str, payload: MoveIn) -> Any:
        task = store.get_task(task_id)
        target = payload.column
        if target == "cancelled":
            store.cancel_task(task_id)
        elif task.status is TaskStatus.BLOCKED and target == "ready":
            store.requeue_task(task_id)
        elif task.status is TaskStatus.QUEUED and target == "planned":
            store.update_task(task_id, locked=True)
        elif task.status is TaskStatus.QUEUED and target == "ready":
            if not task.locked:
                return _error(
                    409, "Die Aufgabe wartet auf Abhängigkeiten und kann erst danach starten."
                )
            store.update_task(task_id, locked=False)
        else:
            return _error(
                409,
                "Diese Verschiebung ist nicht möglich: laufende Aufgaben steuert der "
                "Orchestrator; erledigte Aufgaben bleiben erledigt.",
            )
        wake()
        return tasks_payload(task.project_id)

    @router.post("/tasks/{task_id}/advisory-decision", response_model=None)
    @guard
    def advisory_decision(task_id: str, payload: AdvisoryDecisionIn) -> Any:
        task = store.get_task(task_id)
        try:
            orchestrator.decide_advisory(task_id, payload.sha, payload.choice)
        except ValueError as exc:
            return _error(422, str(exc))
        wake()
        return {"advisory": advisory_view(store, store.get_task(task_id)), "task": task.key}

    @router.post("/tasks/{task_id}/{action}", response_model=None)
    @guard
    def task_action(task_id: str, action: str) -> Any:
        if action == "requeue":
            task = store.requeue_task(task_id)
        elif action == "cancel":
            task = store.cancel_task(task_id)
        else:
            return _error(404, "Unbekannte Aktion.")
        wake()
        return tasks_payload(task.project_id)

    # --- overview, board, attention, timeline ---------------------------------------------

    @router.get("/projects/{project_id}/overview", response_model=None)
    @guard
    def project_overview(project_id: str) -> Any:
        if not store.project_exists(project_id):
            return _error(404, "Projekt nicht gefunden.")
        runs = store.list_runs(project_id, limit=1)
        run = runs[0] if runs else None
        active = None
        if run and run.active_task_id:
            task = store.get_task(run.active_task_id)
            active = {
                "id": task.id,
                "key": task.key,
                "title": task.title,
                "status": task.status.value,
                "attempt": task.attempt,
                "rounds": task.correction_rounds,
                "head_sha": task.head_sha,
            }
        tasks = store.list_tasks(project_id)
        counts: dict[str, int] = {}
        for card in board(orchestrator, project_id)["cards"]:
            counts[card["column"]] = counts.get(card["column"], 0) + 1
        settings, version = store.get_settings(project_id)
        return {
            "run": {
                **run_out(run),
                "checkpoint": store.latest_checkpoint(run.id),
                "git": orchestrator.git_state(run),
            }
            if run
            else None,
            "active_task": active,
            "lanes": agent_lanes(orchestrator, project_id),
            "attention": attention(orchestrator, project_id),
            "counts": counts,
            "total_tasks": len([t for t in tasks if t.status is not TaskStatus.CANCELLED]),
            "usage": usage_totals(orchestrator, run.id) if run else None,
            "settings": {
                "agent_mode": settings.agent_mode,
                "isolation": settings.isolation,
                "version": version,
                "merge_mode": settings.merge_mode,
                "target_branch": settings.target_branch,
            },
        }

    @router.get("/projects/{project_id}/board", response_model=None)
    @guard
    def project_board(project_id: str) -> Any:
        if not store.project_exists(project_id):
            return _error(404, "Projekt nicht gefunden.")
        return board(orchestrator, project_id)

    @router.get("/projects/{project_id}/attention", response_model=None)
    @guard
    def project_attention(project_id: str) -> Any:
        return {"items": attention(orchestrator, project_id)}

    @router.get("/projects/{project_id}/timeline", response_model=None)
    @guard
    def timeline(
        project_id: str,
        after: int = Query(default=0, ge=0),
        run_id: str | None = Query(default=None, max_length=64),
    ) -> Any:
        if not store.project_exists(project_id):
            return _error(404, "Projekt nicht gefunden.")
        tasks = store.list_tasks(project_id)
        keys = {t.id: t.key for t in tasks}
        titles = {t.id: t.title for t in tasks}
        events = store.events(project_id=project_id, after_id=after, limit=500)
        if run_id:
            events = [e for e in events if e.run_id in (None, run_id)]
        return {"events": [_event_out(e, keys, titles) for e in events]}

    # --- agent sessions ---------------------------------------------------------------------

    @router.get("/projects/{project_id}/agent-calls", response_model=None)
    @guard
    def agent_calls(project_id: str, run_id: str | None = Query(default=None)) -> Any:
        keys = keys_of(project_id)
        runs = [store.get_run(run_id)] if run_id else store.list_runs(project_id, limit=10)
        calls = []
        for run in runs:
            calls += [call_out(c, keys) for c in store.list_agent_calls(run_id=run.id)]
        calls.sort(key=lambda c: c["started_at"], reverse=True)
        plans = [
            {
                "id": p["id"],
                "status": p["status"],
                "harness": p["harness"],
                "harness_label": harness(p["harness"]),
                "model": p["requested_model"],
                "created_at": p["created_at"],
                "usage": p["usage"],
            }
            for p in store.list_plans(project_id, limit=10)
        ]
        return {"calls": calls, "plans": plans}

    @router.get("/agent-calls/{call_id}/output", response_model=None)
    @guard
    def call_output(call_id: str, after: int = Query(default=0, ge=0)) -> Any:
        call = store.get_agent_call(call_id)
        return _output(call.stream_path, call.harness, after, call.status)

    @router.get("/agent-calls/{call_id}/log", response_model=None)
    @guard
    def call_log(call_id: str) -> Any:
        call = store.get_agent_call(call_id)
        parts = []
        for path in (call.log_path, call.stream_path):
            if path and Path(path).is_file():
                parts.append(Path(path).read_text(encoding="utf-8", errors="replace"))
        return PlainTextResponse(
            redact("\n\n".join(parts)) or "Kein Protokoll vorhanden.",
            headers={"Content-Disposition": f'attachment; filename="aido-call-{call_id}.log"'},
        )

    # --- runs -----------------------------------------------------------------------------

    @router.get("/projects/{project_id}/runs", response_model=None)
    @guard
    def list_runs(project_id: str) -> Any:
        if not store.project_exists(project_id):
            return _error(404, "Projekt nicht gefunden.")
        return {"runs": [run_out(r) for r in store.list_runs(project_id)]}

    @router.post("/projects/{project_id}/runs", status_code=201, response_model=None)
    @guard
    def start_run(project_id: str, payload: RunIn | None = None) -> Any:
        if not store.project_exists(project_id):
            return _error(404, "Projekt nicht gefunden.")
        payload = payload or RunIn()
        try:
            run = orchestrator.start_run(
                project_id,
                payload.limits,
                accept_quality_warnings=payload.accept_quality_warnings,
            )
        except QualityStop as exc:
            return _error(409, str(exc), quality=exc.tasks)
        wake()
        return run_out(run)

    @router.get("/projects/{project_id}/quality", response_model=None)
    @guard
    def task_quality(project_id: str) -> Any:
        if not store.project_exists(project_id):
            return _error(404, "Projekt nicht gefunden.")
        return {"tasks": orchestrator.quality_report(project_id)}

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
                "id": c.id,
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

    @router.post("/runs/{run_id}/finalize", response_model=None)
    @guard
    def finalize(run_id: str, payload: FinalizeIn) -> Any:
        if not payload.confirm:
            return _error(422, "Bitte die Übernahme ausdrücklich bestätigen.")
        result = finalize_run(orchestrator, run_id, payload.target_branch)
        run = store.get_run(run_id)
        orchestrator._write_report(run)  # noqa: SLF001 - refresh the report's Git section
        return result

    @router.post("/runs/{run_id}/{action}", response_model=None)
    @guard
    def run_action(run_id: str, action: str) -> Any:
        if action not in RUN_ACTIONS:
            return _error(404, "Unbekannte Aktion.")
        run = orchestrator.control(run_id, action)
        wake()
        return run_out(run)

    @router.get("/runs/{run_id}/events", response_model=None)
    @guard
    def run_events(run_id: str, after: int = Query(default=0, ge=0)) -> Any:
        run = store.get_run(run_id)
        tasks = store.list_tasks(run.project_id)
        keys = {t.id: t.key for t in tasks}
        titles = {t.id: t.title for t in tasks}
        events = store.events(project_id=run.project_id, after_id=after, limit=500)
        return {
            "events": [_event_out(e, keys, titles) for e in events if e.run_id in (None, run_id)]
        }

    @router.get("/runs/{run_id}/reviews", response_model=None)
    @guard
    def run_reviews(run_id: str) -> Any:
        run = store.get_run(run_id)
        keys = keys_of(run.project_id)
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
                    "independence": r.independence,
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
        run = store.get_run(run_id)
        report = build_report(store, run_id, orchestrator.git_state(run))
        if format == "md":
            return PlainTextResponse(
                render_markdown(report),
                media_type="text/markdown; charset=utf-8",
                headers={"Content-Disposition": f'attachment; filename="run-{run_id}.md"'},
            )
        return report

    @router.get("/projects/{project_id}/reports/period", response_model=None)
    @guard
    def period(
        project_id: str,
        preset: Literal["today", "night", "24h", "7d"] = Query(default="24h"),
        format: Literal["json", "md"] = Query(default="json"),
    ) -> Response | dict[str, Any]:
        if not store.project_exists(project_id):
            return _error(404, "Projekt nicht gefunden.")
        since, until, label = handoff.period_bounds(preset)
        report = handoff.period_report(orchestrator, project_id, since, until, label)
        if format == "md":
            return PlainTextResponse(
                handoff.render_period(report),
                media_type="text/markdown; charset=utf-8",
                headers={"Content-Disposition": f'attachment; filename="aido-bericht-{preset}.md"'},
            )
        return report

    @router.get("/projects/{project_id}/handoff", response_model=None)
    @guard
    def project_handoff(
        project_id: str, format: Literal["json", "md", "import"] = Query(default="md")
    ) -> Response | dict[str, Any]:
        if not store.project_exists(project_id):
            return _error(404, "Projekt nicht gefunden.")
        data = handoff.export_project(orchestrator, project_id)
        if format == "import":
            return PlainTextResponse(
                json.dumps(handoff.import_payload(data), ensure_ascii=False, indent=2),
                media_type="application/json; charset=utf-8",
                headers={"Content-Disposition": 'attachment; filename="aido-offene-aufgaben.json"'},
            )
        if format == "json":
            return PlainTextResponse(
                json.dumps(data, ensure_ascii=False, indent=2),
                media_type="application/json; charset=utf-8",
                headers={"Content-Disposition": 'attachment; filename="aido-uebergabe.json"'},
            )
        return PlainTextResponse(
            handoff.render_handoff(data),
            media_type="text/markdown; charset=utf-8",
            headers={"Content-Disposition": 'attachment; filename="aido-uebergabe.md"'},
        )

    # --- planning ---------------------------------------------------------------------------

    @router.post("/projects/{project_id}/plans", status_code=201, response_model=None)
    @guard
    def create_plan(project_id: str, payload: PlanIn) -> Any:
        from aido.agents.base import AgentError

        try:
            return planning.start(project_id, payload.request, payload.context)
        except AgentError as exc:
            return _error(409, f"Planung nicht möglich: {exc}")

    @router.get("/projects/{project_id}/plans", response_model=None)
    @guard
    def list_plans(project_id: str) -> Any:
        return {"plans": store.list_plans(project_id)}

    @router.get("/plans/{plan_id}", response_model=None)
    @guard
    def get_plan(plan_id: str) -> Any:
        return store.get_plan(plan_id)

    @router.get("/plans/{plan_id}/output", response_model=None)
    @guard
    def plan_output(plan_id: str, after: int = Query(default=0, ge=0)) -> Any:
        plan = store.get_plan(plan_id)
        return _output(plan["stream_path"], plan["harness"], after, plan["status"])

    @router.post("/plans/{plan_id}/preview", response_model=None)
    @guard
    def plan_preview(plan_id: str, payload: PlanTasksIn) -> Any:
        return planning.preview(plan_id, payload.tasks)

    @router.post("/plans/{plan_id}/apply", response_model=None)
    @guard
    def plan_apply(plan_id: str, payload: PlanTasksIn) -> Any:
        result = planning.apply(plan_id, payload.tasks)
        wake()
        return result

    @router.post("/plans/{plan_id}/discard", response_model=None)
    @guard
    def plan_discard(plan_id: str) -> Any:
        return planning.discard(plan_id)

    @router.post("/plans/{plan_id}/cancel", response_model=None)
    @guard
    def plan_cancel(plan_id: str) -> Any:
        return planning.cancel(plan_id)

    # --- Git ----------------------------------------------------------------------------------

    @router.get("/projects/{project_id}/git", response_model=None)
    @guard
    def project_git(project_id: str) -> Any:
        if not store.project_exists(project_id):
            return _error(404, "Projekt nicht gefunden.")
        return git_overview(orchestrator, project_id)

    @router.post("/projects/{project_id}/git/cleanup", response_model=None)
    @guard
    def git_cleanup(project_id: str, payload: CleanupIn) -> Any:
        if not payload.confirm:
            return _error(422, "Bitte das Aufräumen ausdrücklich bestätigen.")
        return {"results": cleanup(orchestrator, project_id, payload.branches)}

    # --- checkpoints and restoring (no model calls) ------------------------------------

    @router.get("/projects/{project_id}/checkpoints", response_model=None)
    @guard
    def project_checkpoints(project_id: str) -> Any:
        if not store.project_exists(project_id):
            return _error(404, "Projekt nicht gefunden.")
        return checkpoints.overview(orchestrator, project_id)

    @router.post("/runs/{run_id}/restore/preview", response_model=None)
    @guard
    def restore_preview(run_id: str, payload: RestoreIn) -> Any:
        return checkpoints.restore_preview(orchestrator, run_id, payload.sha)

    @router.post("/runs/{run_id}/restore", response_model=None)
    @guard
    def restore(run_id: str, payload: RestoreIn) -> Any:
        if not payload.confirm or payload.expected_head is None:
            return _error(422, "Bitte das Zurücksetzen nach der Vorschau ausdrücklich bestätigen.")
        return checkpoints.restore(
            orchestrator,
            run_id,
            payload.sha,
            confirm=True,
            expected_head=payload.expected_head,
        )

    @router.post("/runs/{run_id}/finalize/undo", response_model=None)
    @guard
    def undo_finalize(run_id: str, payload: ConfirmIn) -> Any:
        if not payload.confirm:
            return _error(422, "Bitte das Rückgängigmachen ausdrücklich bestätigen.")
        return checkpoints.undo_finalize(orchestrator, run_id, confirm=True)

    # --- GitHub (optional; no model calls, the user's own gh/Git login) --------------

    @router.get("/projects/{project_id}/github", response_model=None)
    @guard
    def github_status(project_id: str, run_id: str | None = None) -> Any:
        if not store.project_exists(project_id):
            return _error(404, "Projekt nicht gefunden.")
        return github.status(project_id, run_id)

    @router.post("/projects/{project_id}/github/push", response_model=None)
    @guard
    def github_push(project_id: str, payload: PushIn) -> Any:
        if not payload.confirm:
            return _error(422, "Bitte den Push ausdrücklich bestätigen.")
        return github.push(project_id, payload.branch, confirm=True)

    @router.post("/runs/{run_id}/github/pr", response_model=None)
    @guard
    def github_pr(run_id: str, payload: GitHubActionIn) -> Any:
        if not payload.confirm:
            return _error(422, "Bitte das Anlegen des Pull Requests bestätigen.")
        return github.create_or_update_pr(run_id, confirm=True)

    @router.post("/runs/{run_id}/github/merge", response_model=None)
    @guard
    def github_merge(run_id: str, payload: GitHubActionIn) -> Any:
        if not payload.confirm or payload.expected_sha is None:
            return _error(422, "Bitte den Merge mit dem angezeigten Stand ausdrücklich bestätigen.")
        return github.merge(run_id, confirm=True, expected_sha=payload.expected_sha)

    return router


def _event_out(event: Any, keys: dict[str, str], titles: dict[str, str]) -> dict[str, Any]:
    key = keys.get(event.task_id or "")
    text = describe(event, key, titles.get(event.task_id or "", ""))
    payload = {k: v for k, v in (event.payload or {}).items() if k not in ("summary",)}
    return {
        "id": event.id,
        "run_id": event.run_id,
        "task": key,
        "task_id": event.task_id,
        "type": event.type,
        "message": redact(event.message),
        "title": text["title"],
        "tone": text["tone"],
        "phase": text["phase"],
        "summary": redact(str(event.payload.get("summary") or ""))[:2000] or None,
        "payload": _safe_payload(payload),
        "at": event.observed_at.isoformat() if event.observed_at else None,
    }


def _safe_payload(payload: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, value in payload.items():
        if isinstance(value, str):
            out[key] = redact(value)[:3000]
        elif isinstance(value, list):
            out[key] = value[:50]
        else:
            out[key] = value
    return out


def _output(stream_path: str | None, harness_name: str, after: int, status: str) -> dict[str, Any]:
    finished = status not in ("running",)
    if not stream_path or not Path(stream_path).is_file():
        return {"entries": [], "offset": after, "finished": finished, "available": False}
    path = Path(stream_path)
    with path.open("rb") as handle:
        handle.seek(after)
        data = handle.read(OUTPUT_CHUNK)
    end = data.rfind(b"\n")
    if end < 0 and not finished:
        return {"entries": [], "offset": after, "finished": finished, "available": True}
    chunk = data if end < 0 else data[: end + 1]
    entries = entries_for(harness_name, chunk.decode("utf-8", errors="replace"))
    return {
        "entries": [e.to_json() for e in entries],
        "offset": after + len(chunk),
        "finished": finished and len(data) == len(chunk),
        "available": True,
    }


def _not_found(message: str) -> str:
    return {
        "project not found": "Projekt nicht gefunden.",
        "task not found": "Aufgabe nicht gefunden.",
        "run not found": "Run nicht gefunden.",
        "plan not found": "Plan nicht gefunden.",
        "agent call not found": "Agentenlauf nicht gefunden.",
    }.get(message, message)
