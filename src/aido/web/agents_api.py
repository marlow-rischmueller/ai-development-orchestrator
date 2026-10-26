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
from aido.engine.scheduler import Orchestrator
from aido.storage.engine import NotFoundError


class RulesDraftIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rules: str = Field(default="", max_length=rules.MAX_RULES_CHARS)
    roles: list[str] = Field(default_factory=lambda: list(rules.ROLES), max_length=3)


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

    return router
