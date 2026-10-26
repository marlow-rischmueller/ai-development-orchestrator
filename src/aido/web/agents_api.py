"""Agent instructions and model selection: project rules, routing decisions and learned rules.

Separate from ``engine_api`` to keep both modules small enough to review completely.
Nothing here starts an agent or executes a command.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from aido.agents import rules
from aido.engine.routing import AUTO, RoutingError
from aido.engine.scheduler import Orchestrator
from aido.models import HARNESS_EFFORTS, SAFE_TOKEN_RE
from aido.storage.engine import NotFoundError


class RulesDraftIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rules: str = Field(default="", max_length=rules.MAX_RULES_CHARS)
    roles: list[str] = Field(default_factory=lambda: list(rules.ROLES), max_length=3)


class RoleChoiceIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    model: str = Field(default=AUTO, max_length=64)
    effort: str = Field(default=AUTO, max_length=16)


class TaskRoutingIn(BaseModel):
    """Per-task exception; a role left out uses the project setting."""

    model_config = ConfigDict(extra="forbid")

    worker: RoleChoiceIn | None = None
    reviewer: RoleChoiceIn | None = None


class RuleResetIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    project_id: str = Field(min_length=1, max_length=64)
    rule_id: str | None = Field(default=None, max_length=32)


def _not_found() -> JSONResponse:
    return JSONResponse({"detail": "Projekt nicht gefunden."}, status_code=404)


def rules_preview(text: str, roles: list[str]) -> dict[str, Any]:
    """What each role would receive, plus the lines that cannot take effect."""
    return {
        "rules": rules.normalize(text),
        "roles": [r for r in rules.ROLES if r in roles],
        "warnings": rules.rule_warnings(text),
        "sections": {
            role: "\n".join(rules.prompt_section(rules.rules_for(text, roles, role), role)).strip()
            for role in rules.ROLES
        },
    }


def agents_router(orchestrator: Orchestrator) -> APIRouter:
    router = APIRouter(prefix="/api")
    store = orchestrator.store

    @router.get("/projects/{project_id}/rules", response_model=None)
    def get_rules(project_id: str) -> Any:
        try:
            settings, version = store.get_settings(project_id)
            path = Path(store.project_path(project_id))
        except NotFoundError:
            return _not_found()
        return {
            "version": version,
            **rules_preview(settings.project_rules, list(settings.project_rules_roles)),
            # Shown for analysis only; agents never receive these files as instructions.
            "repository_files": rules.repository_instruction_files(path),
        }

    @router.post("/projects/{project_id}/rules/preview", response_model=None)
    def preview_rules(project_id: str, payload: RulesDraftIn) -> Any:
        if not store.project_exists(project_id):
            return _not_found()
        return rules_preview(payload.rules, payload.roles)

    # --- model and effort choice ----------------------------------------------------------

    @router.get("/projects/{project_id}/routing", response_model=None)
    def routing_overview(project_id: str) -> Any:
        """Current automatic choice per role (typical task) plus learned rules and statistics."""
        try:
            settings, _ = store.get_settings(project_id)
        except NotFoundError:
            return _not_found()
        preview: dict[str, Any] = {}
        for role in ("worker", "reviewer", "planner"):
            try:
                preview[role] = orchestrator.routing.preview(settings, role).to_json()
            except RoutingError as exc:
                preview[role] = {"error": str(exc)}
        return {"preview": preview, **orchestrator.routing.summary()}

    @router.post("/routing/reset", response_model=None)
    def routing_reset(payload: RuleResetIn) -> Any:
        if not store.project_exists(payload.project_id):
            return _not_found()
        count = orchestrator.routing.reset(payload.rule_id, payload.project_id)
        if payload.rule_id and not count:
            return JSONResponse({"detail": "Regel nicht gefunden oder nicht aktiv."}, 404)
        return {"reset": count}

    @router.get("/tasks/{task_id}/routing", response_model=None)
    def get_task_routing(task_id: str) -> Any:
        try:
            return {"routing": orchestrator.routing.store.task_routing(task_id)}
        except NotFoundError:
            return JSONResponse({"detail": "Aufgabe nicht gefunden."}, 404)

    @router.put("/tasks/{task_id}/routing", response_model=None)
    def put_task_routing(task_id: str, payload: TaskRoutingIn) -> Any:
        try:
            task = store.get_task(task_id)
        except NotFoundError:
            return JSONResponse({"detail": "Aufgabe nicht gefunden."}, 404)
        settings, _ = store.get_settings(task.project_id)
        routing: dict[str, dict[str, str]] = {}
        for role in ("worker", "reviewer"):
            choice = getattr(payload, role)
            if choice is None:
                continue
            harness = getattr(settings, f"{role}_harness")
            if choice.model != AUTO and not SAFE_TOKEN_RE.fullmatch(choice.model):
                return JSONResponse({"detail": f"Ungültiger Modellname für {role}."}, 422)
            if choice.effort != AUTO and choice.effort not in HARNESS_EFFORTS[harness]:
                return JSONResponse(
                    {"detail": f"Effort '{choice.effort}' passt nicht zum Anbieter von {role}."},
                    422,
                )
            routing[role] = {"model": choice.model, "effort": choice.effort}
        return {"routing": orchestrator.routing.store.set_task_routing(task_id, routing)}

    return router
