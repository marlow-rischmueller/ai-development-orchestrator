"""FastAPI application for the local AIDO dashboard.

Read-only diagnostics and configuration endpoints plus project registration.
The only mutating route writes to the AIDO database; registered repositories
are inspected read-only. No agent or model calls are made and no request can
execute commands or browse the file system.

Request rules (enforced for every request, before routing):

* Exactly one ``Host`` header naming a loopback address, with an optional port
  in 1-65535. Anything else is answered with 400 (blocks DNS rebinding).
* Mutating requests (everything except GET/HEAD/OPTIONS) are answered with 403
  if they carry more than one ``Origin`` header, an ``Origin`` that is not
  exactly ``http://<host>[:<port>]`` (``null``, paths, queries, fragments,
  user info, other schemes are rejected), an ``Origin`` other than the
  server's own origin (configured port, bound address or its ``localhost``
  alias, identical to the ``Host`` header), or ``Sec-Fetch-Site`` set to
  ``cross-site``/``same-site``.
* A missing ``Origin`` is accepted: browsers always send it on such requests,
  so its absence means a non-browser local client (curl, scripts, tests).

Error responses carry short, generic messages; technical details (SQLite and
Git output, local paths) go to the ``aido.web`` logger only.
"""

from __future__ import annotations

import ipaddress
import logging
import re
from collections.abc import Awaitable, Callable
from datetime import datetime
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field
from starlette.datastructures import Headers

from aido import __version__
from aido.config import AidoConfig, AidoPaths, is_loopback_host
from aido.doctor import CheckResult, Status, has_blocking_failure, run_checks
from aido.engine.factory import build_orchestrator
from aido.engine.planning import PlanningService
from aido.engine.scheduler import Orchestrator
from aido.engine.service import SchedulerService
from aido.git import WorktreeError, resolve_worktree_root
from aido.git.worktree import MAX_PATH_LENGTH
from aido.storage import Database, DuplicateProjectError, Project, ProjectStore, StorageError
from aido.storage.database import schema_version
from aido.updater.service import UpdateService
from aido.web.agents_api import agents_router
from aido.web.coordination import WriteLeaseMiddleware
from aido.web.engine_api import engine_router
from aido.web.ollama_api import ollama_router
from aido.web.server import Lifecycle, bind_address
from aido.web.update_api import update_router

logger = logging.getLogger("aido.web")

STATIC_DIR = Path(__file__).parent / "static"
MAX_NAME_LENGTH = 100
SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
SECURITY_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self'; "
        "connect-src 'self'; object-src 'none'; base-uri 'none'; form-action 'self'; "
        "frame-ancestors 'none'"
    ),
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
}
STORAGE_UNAVAILABLE = "storage is unavailable; see the AIDO server log"
INTERNAL_ERROR = "internal server error; see the AIDO server log"

# ASCII-only host[:port]; IPv6 literals in brackets. Used with fullmatch.
_HOST_PORT = r"(?:\[(?P<ipv6>[0-9A-Fa-f:.]+)\]|(?P<name>[A-Za-z0-9.-]+))(?::(?P<port>[0-9]{1,5}))?"
_HOST_HEADER_RE = re.compile(_HOST_PORT)
_ORIGIN_RE = re.compile("http://" + _HOST_PORT)

ChecksProvider = Callable[[], list[CheckResult]]
PathValidator = Callable[[str], Path]
HostPort = tuple[str, int | None]


class HealthOut(BaseModel):
    status: Literal["ok"]
    service: str
    version: str


class CheckOut(BaseModel):
    name: str
    status: Status
    required: bool
    path: str | None
    version: str | None
    detail: str | None


class DoctorOut(BaseModel):
    result: Literal["ok", "warning", "error"]
    checks: list[CheckOut]


class ConfigOut(BaseModel):
    """Effective settings. The config model has no secret fields; nothing else is exposed."""

    host: str
    port: int
    allow_real_agent_calls: bool
    config_file: str
    config_file_found: bool
    data_dir: str
    database_file: str
    schema_version: int


class ProjectIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    path: str = Field(min_length=1, max_length=MAX_PATH_LENGTH)
    name: str | None = Field(default=None, max_length=MAX_NAME_LENGTH)


class ProjectOut(BaseModel):
    id: str
    name: str
    local_path: str
    created_at: datetime


class ProjectListOut(BaseModel):
    projects: list[ProjectOut]


def create_app(
    *,
    config: AidoConfig,
    paths: AidoPaths,
    database: Database,
    checks: ChecksProvider = run_checks,
    validate_path: PathValidator = resolve_worktree_root,
    orchestrator: Orchestrator | None = None,
    service: SchedulerService | None = None,
    lifecycle: Lifecycle | None = None,
) -> FastAPI:
    """Build the dashboard app; dependencies are injectable for tests."""
    # No /docs, /redoc or /openapi.json: they would load assets from a public CDN.
    app = FastAPI(
        title="AIDO", version=__version__, docs_url=None, redoc_url=None, openapi_url=None
    )
    store = ProjectStore(database)
    own_origins = allowed_origins(config)
    app.add_middleware(WriteLeaseMiddleware, gate=database.gate)

    @app.middleware("http")
    async def local_only_guard(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        rejection = check_request_headers(request.method, request.headers, own_origins)
        if (
            rejection is None
            and request.method not in ("GET", "HEAD", "OPTIONS")
            and orchestrator is not None
            and UpdateService.protects_data(orchestrator.maintenance)
        ):
            # A pending rollback could erase whatever is written now (see UpdateService).
            rejection = (409, f"{orchestrator.maintenance} Änderungen sind bis dahin gesperrt.")
        if rejection is not None:
            status_code, detail = rejection
            response: Response = JSONResponse({"detail": detail}, status_code=status_code)
        else:
            response = await call_next(request)
        response.headers.update(SECURITY_HEADERS)
        if _request_path(request).startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.exception_handler(StorageError)
    async def storage_error_handler(request: Request, exc: StorageError) -> JSONResponse:
        logger.error("storage error during %s %s: %s", request.method, _request_path(request), exc)
        return JSONResponse({"detail": STORAGE_UNAVAILABLE}, status_code=503)

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        # Field location and message only; never echo the submitted input back.
        errors = [
            {"loc": [str(part) for part in err.get("loc", ())], "msg": str(err.get("msg", ""))}
            for err in exc.errors()
        ]
        return JSONResponse({"detail": errors}, status_code=422)

    @app.exception_handler(Exception)
    async def internal_error_handler(request: Request, exc: Exception) -> JSONResponse:
        # Runs outside the middleware above, so it sets the security headers itself.
        logger.error(
            "unexpected error during %s %s", request.method, _request_path(request), exc_info=exc
        )
        return JSONResponse({"detail": INTERNAL_ERROR}, status_code=500, headers=SECURITY_HEADERS)

    @app.api_route("/", methods=["GET", "HEAD"], include_in_schema=False)
    def dashboard() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html", media_type="text/html")

    @app.get("/api/health")
    def health() -> HealthOut:
        return HealthOut(status="ok", service="aido", version=__version__)

    @app.get("/api/doctor")
    def doctor() -> DoctorOut:
        results = checks()
        if has_blocking_failure(results):
            result: Literal["ok", "warning", "error"] = "error"
        elif any(r.status is not Status.OK for r in results):
            result = "warning"
        else:
            result = "ok"
        return DoctorOut(result=result, checks=[_check_out(r) for r in results])

    @app.get("/api/config")
    def effective_config() -> ConfigOut:
        with database.connect() as conn:
            version = schema_version(conn)
        return ConfigOut(
            host=config.host,
            port=config.port,
            allow_real_agent_calls=config.allow_real_agent_calls,
            config_file=str(paths.config_file),
            config_file_found=paths.config_file.is_file(),
            data_dir=str(paths.data_dir),
            database_file=str(database.path),
            schema_version=version,
        )

    @app.get("/api/projects")
    def list_projects() -> ProjectListOut:
        return ProjectListOut(projects=[_project_out(p) for p in store.list()])

    @app.post("/api/projects", status_code=201, response_model=None)
    def register_project(payload: ProjectIn) -> ProjectOut | JSONResponse:
        try:
            local_path = validate_path(payload.path)
            name = _project_name(payload.name, local_path)
        except WorktreeError as exc:
            if exc.detail:
                logger.warning("project path rejected: %s (%s)", exc, exc.detail)
            return JSONResponse({"detail": str(exc)}, status_code=400)
        except ValueError as exc:
            return JSONResponse({"detail": str(exc)}, status_code=400)
        try:
            project = store.add(name, local_path)
        except DuplicateProjectError as exc:
            return JSONResponse({"detail": str(exc)}, status_code=409)
        return _project_out(project)

    if orchestrator is None:
        orchestrator = build_orchestrator(config, paths, database)
    planning = PlanningService(orchestrator)
    planning.recover()
    if service is not None and service.planning is None:
        service.planning = planning  # waiting plans continue after a usage reset
    app.include_router(engine_router(orchestrator, service, planning))
    app.include_router(agents_router(orchestrator))
    app.include_router(ollama_router(config, orchestrator))
    app.include_router(update_router(UpdateService(orchestrator, config, paths, lifecycle)))

    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
    return app


def allowed_origins(config: AidoConfig) -> frozenset[tuple[str, int]]:
    """The server's own origins: the bound loopback address (and ``localhost`` for 127.0.0.1)."""
    _, address = bind_address(config.host)
    hosts = {address, "localhost"} if address == "127.0.0.1" else {address}
    return frozenset((host, config.port) for host in hosts)


def check_request_headers(
    method: str, headers: Headers, own_origins: frozenset[tuple[str, int]]
) -> tuple[int, str] | None:
    """Return ``(status, detail)`` for requests violating the module's request rules."""
    hosts = headers.getlist("host")
    host = parse_host_header(hosts[0]) if len(hosts) == 1 else None
    if host is None:
        return 400, "invalid Host header"
    if method.upper() in SAFE_METHODS:
        return None

    if headers.get("sec-fetch-site", "").lower() in {"cross-site", "same-site"}:
        return 403, "cross-origin request rejected"
    origins = headers.getlist("origin")
    if not origins:
        return None
    origin = parse_origin(origins[0]) if len(origins) == 1 else None
    host_name, host_port = host
    if (
        origin is None
        or origin not in own_origins
        or origin != (host_name, 80 if host_port is None else host_port)
    ):
        return 403, "cross-origin request rejected"
    return None


def parse_host_header(value: str) -> HostPort | None:
    """Parse ``host[:port]``; return ``None`` unless the host is loopback and the port valid."""
    match = _HOST_HEADER_RE.fullmatch(value)
    if match is None:
        return None
    return _loopback_host_port(match)


def parse_origin(value: str) -> tuple[str, int] | None:
    """Parse an ``Origin`` of the exact form ``http://host[:port]`` with a loopback host."""
    match = _ORIGIN_RE.fullmatch(value)
    if match is None:
        return None
    parsed = _loopback_host_port(match)
    if parsed is None:
        return None
    host, port = parsed
    return host, 80 if port is None else port


def _loopback_host_port(match: re.Match[str]) -> HostPort | None:
    host = match["ipv6"] or match["name"]
    if not is_loopback_host(host):
        return None
    if match["ipv6"] or host.lower() != "localhost":
        host = str(ipaddress.ip_address(host))
    else:
        host = "localhost"
    port: int | None = None
    if match["port"] is not None:
        port = int(match["port"])
        if not 1 <= port <= 65535:
            return None
    return host, port


def _request_path(request: Request) -> str:
    """The request path without rebuilding ``request.url``.

    ``request.url`` re-parses the ``Host`` header and raises ``ValueError`` for
    malformed IPv6 literals such as ``[::1``; the ASGI scope path never does.
    """
    return str(request.scope.get("path", ""))


def _project_name(requested: str | None, local_path: Path) -> str:
    name = (requested or "").strip() or local_path.name or str(local_path)
    if any(not ch.isprintable() for ch in name):
        raise ValueError("project name contains control characters")
    return name[:MAX_NAME_LENGTH]


def _check_out(result: CheckResult) -> CheckOut:
    return CheckOut(
        name=result.name,
        status=result.status,
        required=result.required,
        path=str(result.path) if result.path else None,
        version=result.version,
        detail=result.detail,
    )


def _project_out(project: Project) -> ProjectOut:
    return ProjectOut(
        id=project.id,
        name=project.name,
        local_path=str(project.local_path),
        created_at=project.created_at,
    )
