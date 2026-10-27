"""Keep admission leased through the entire ASGI request, response and background work."""

from fastapi.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from aido.updater.launcher import CoordinationError, DataGate


class WriteLeaseMiddleware:
    def __init__(self, app: ASGIApp, gate: DataGate) -> None:
        self.app = app
        self.gate = gate

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if (
            scope["type"] != "http"
            or scope["method"] in {"GET", "HEAD", "OPTIONS"}
            or scope["path"] in {"/api/update/install", "/api/update/rollback"}
        ):
            # These two endpoints acquire the exclusive reservation themselves, after their
            # body is parsed. Taking a shared lease here would prevent their own reservation.
            await self.app(scope, receive, send)
            return
        lease = self.gate.operation()
        try:
            lease.__enter__()
        except CoordinationError as exc:
            await JSONResponse({"detail": str(exc)}, status_code=409)(scope, receive, send)
            return
        try:
            await self.app(scope, receive, send)
        finally:
            lease.__exit__(None, None, None)
