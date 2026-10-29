"""Read-only API of the local-model provider: server status, inventory, assessments.

Nothing here changes the endpoint (``config.yaml`` only) or calls a model.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from aido.agents.ollama.assessments import load, recommendations
from aido.agents.ollama.status import server_status
from aido.config import AidoConfig
from aido.engine.scheduler import Orchestrator


def ollama_router(config: AidoConfig, orchestrator: Orchestrator) -> APIRouter:
    router = APIRouter(prefix="/api/ollama")

    @router.get("/status")
    def status(fresh: bool = False) -> dict[str, Any]:
        assessments = load(orchestrator.data_dir)
        return {
            "server": server_status(config.ollama, fresh=fresh),
            "profiles": {
                name: config.ollama.profile(name).model_dump()
                for name in ("standard", "long", "reasoning")
            },
            "max_wait_minutes": config.ollama.max_wait_minutes,
            "assessments": assessments,
            "recommendations": {
                role: recommendations(assessments, role)
                for role in ("planner", "worker", "reviewer")
            },
        }

    return router
