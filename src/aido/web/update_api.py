"""Update and rollback of the stable installation (see aido.updater, docs/UPDATER.md).

Only released versions of the configured source can be installed; the source itself is
not changeable here. Like every AIDO endpoint this is reachable from loopback only.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from aido.updater.service import UpdateError, UpdateService


class InstallIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tag: str = Field(pattern=r"^v\d+\.\d+\.\d+$")
    confirm: bool = False


class RollbackIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    confirm: bool = False
    confirm_restore: bool = False


def update_router(service: UpdateService) -> APIRouter:
    router = APIRouter(prefix="/api/update")

    def refused(exc: UpdateError) -> JSONResponse:
        return JSONResponse({"detail": str(exc)}, status_code=409)

    @router.get("", response_model=None)
    def status() -> Any:
        return service.status()

    @router.post("/check", response_model=None)
    def check() -> Any:
        try:
            return service.check()
        except UpdateError as exc:
            return refused(exc)

    @router.post("/install", response_model=None)
    def install(payload: InstallIn) -> Any:
        if not payload.confirm:
            return JSONResponse({"detail": "Bitte das Update ausdrücklich bestätigen."}, 422)
        try:
            return service.install(payload.tag)
        except UpdateError as exc:
            return refused(exc)

    @router.post("/rollback", response_model=None)
    def rollback(payload: RollbackIn) -> Any:
        if not payload.confirm:
            return JSONResponse({"detail": "Bitte die Rückkehr ausdrücklich bestätigen."}, 422)
        try:
            return service.rollback(payload.confirm_restore)
        except UpdateError as exc:
            return refused(exc)

    return router
