from __future__ import annotations

import asyncio
import json
import logging
import sqlite3
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from aido import __version__
from aido.config import AidoConfig, default_paths
from aido.doctor import CheckResult, Status
from aido.git import WorktreeError
from aido.storage import initialize_database
from aido.storage.database import SCHEMA_VERSION
from aido.web.app import allowed_origins, create_app, parse_host_header, parse_origin

# Needs a loopback connection (asyncio/TestClient/server), which AIDO's sandbox blocks:
# runs in the loopback check, see docs/SELF_DEVELOPMENT.md.
pytestmark = pytest.mark.loopback

LOCAL_BASE_URL = "http://127.0.0.1:8000"  # must match the make_client fixture
ClientFactory = Callable[..., TestClient]

SECRET = "sk-ant-test-secret-value-1234567890"  # noqa: S105 - fake value for leak checks


# --- dashboard and static files -------------------------------------------------


def test_dashboard_is_served_with_security_headers(make_client: ClientFactory) -> None:
    response = make_client().get("/")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert "AIDO" in response.text
    for section in ("Systemprüfung", "Konfiguration", "Projekte", "Aufgaben", "Übersicht", "Board"):
        assert section in response.text
    csp = response.headers["content-security-policy"]
    assert "default-src 'self'" in csp
    assert "frame-ancestors 'none'" in csp
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"


def test_dashboard_answers_head_requests(make_client: ClientFactory) -> None:
    response = make_client().head("/")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")


@pytest.mark.parametrize(
    ("path", "content_type"),
    [("/static/app.js", "javascript"), ("/static/app.css", "text/css")],
)
def test_static_assets_are_served(make_client: ClientFactory, path: str, content_type: str) -> None:
    response = make_client().get(path)
    assert response.status_code == 200
    assert content_type in response.headers["content-type"]


STATIC = Path(__file__).resolve().parents[1] / "src" / "aido" / "web" / "static"
SCRIPTS = ["/static/app.js"] + [
    f"/static/js/{p.name}" for p in sorted((STATIC / "js").glob("*.js"))
]


def test_dashboard_loads_no_external_resources(make_client: ClientFactory) -> None:
    client = make_client()
    for path in ("/", "/static/app.css", *SCRIPTS):
        response = client.get(path)
        assert response.status_code == 200, path
        assert "http://" not in response.text, path
        assert "https://" not in response.text, path


def test_dashboard_scripts_never_parse_html(make_client: ClientFactory) -> None:
    client = make_client()
    assert len(SCRIPTS) >= 10
    for path in SCRIPTS:
        script = client.get(path).text
        assert "javascript" in client.get(path).headers["content-type"], path
        for forbidden in (
            "innerHTML",
            "outerHTML",
            "insertAdjacentHTML",
            "eval(",
            "new Function",
            "document.write",
            "window.confirm",
            "alert(",
        ):
            assert forbidden not in script, (path, forbidden)


@pytest.mark.parametrize(
    "path", ["/docs", "/redoc", "/openapi.json", "/static/../pyproject.toml", "/static/"]
)
def test_no_docs_or_file_browsing(make_client: ClientFactory, path: str) -> None:
    assert make_client().get(path).status_code == 404


def test_unknown_api_route_returns_404(make_client: ClientFactory) -> None:
    assert make_client().get("/api/files").status_code == 404


# --- read-only API -------------------------------------------------------------


def test_health(make_client: ClientFactory) -> None:
    response = make_client().get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "service": "aido", "version": __version__}
    assert response.headers["cache-control"] == "no-store"


def test_doctor_reports_checks(make_client: ClientFactory) -> None:
    data = make_client().get("/api/doctor").json()
    assert data["result"] == "warning"
    by_name = {check["name"]: check for check in data["checks"]}
    assert set(by_name) == {"Python", "Git", "Claude Code CLI", "Codex CLI"}
    assert by_name["Python"]["version"] == "3.13.1"
    assert by_name["Git"] == {
        "name": "Git",
        "status": "ok",
        "required": True,
        "path": str(Path("/usr/bin/git")),
        "version": "git 2.47",
        "detail": None,
    }
    assert by_name["Claude Code CLI"]["status"] == "missing"
    assert by_name["Claude Code CLI"]["required"] is False


@pytest.mark.parametrize(
    ("checks", "expected"),
    [
        ([CheckResult("Git", Status.OK, required=True)], "ok"),
        ([CheckResult("Git", Status.MISSING, required=True)], "error"),
        ([CheckResult("Codex CLI", Status.WARNING, required=False)], "warning"),
    ],
)
def test_doctor_overall_result(
    make_client: ClientFactory, checks: list[CheckResult], expected: str
) -> None:
    client = make_client(checks=lambda: checks)
    assert client.get("/api/doctor").json()["result"] == expected


def test_config_endpoint_exposes_only_whitelisted_settings(
    make_client: ClientFactory, isolated_aido_env: Path
) -> None:
    data = make_client().get("/api/config").json()
    assert set(data) == {
        "host",
        "port",
        "allow_real_agent_calls",
        "config_file",
        "config_file_found",
        "data_dir",
        "database_file",
        "schema_version",
    }
    assert data["host"] == "127.0.0.1"
    assert data["port"] == 8000
    assert data["allow_real_agent_calls"] is False
    assert data["config_file_found"] is False
    assert data["data_dir"] == str(isolated_aido_env)
    assert data["database_file"] == str(isolated_aido_env / "aido.db")
    assert data["schema_version"] == SCHEMA_VERSION


def test_no_secrets_in_any_response(
    make_client: ClientFactory, monkeypatch: pytest.MonkeyPatch, isolated_aido_env: Path
) -> None:
    for name in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "GITHUB_TOKEN", "AIDO_SECRET"):
        monkeypatch.setenv(name, SECRET)
    isolated_aido_env.mkdir(parents=True, mode=0o700)
    (isolated_aido_env / ".env").write_text(f"ANTHROPIC_API_KEY={SECRET}\n", encoding="utf-8")
    (isolated_aido_env / "config.yaml").write_text("port: 8123\n", encoding="utf-8")
    client = make_client(config=AidoConfig(port=8123))
    responses = [client.get(path) for path in ("/", "/api/health", "/api/doctor", "/api/config")]
    responses.append(client.get("/api/projects"))
    responses.append(client.post("/api/projects", json={"path": str(isolated_aido_env)}))
    for response in responses:
        assert SECRET not in response.text
        assert "ANTHROPIC_API_KEY" not in response.text
    assert client.get("/api/config").json()["config_file_found"] is True


# --- project registration ------------------------------------------------------


def test_projects_initially_empty(make_client: ClientFactory) -> None:
    assert make_client().get("/api/projects").json() == {"projects": []}


def test_register_and_list_project(make_client: ClientFactory, git_repo: Path) -> None:
    client = make_client(checks=_forbidden_checks)
    response = client.post("/api/projects", json={"path": str(git_repo)})
    assert response.status_code == 201, response.text
    project = response.json()
    assert project["name"] == "repo"
    assert project["local_path"] == str(git_repo.resolve())
    assert len(project["id"]) == 32
    assert project["created_at"].endswith("Z") or project["created_at"].endswith("+00:00")
    assert client.get("/api/projects").json() == {"projects": [project]}


def test_register_with_custom_name(make_client: ClientFactory, git_repo: Path) -> None:
    response = make_client().post(
        "/api/projects", json={"path": str(git_repo), "name": "  My Repo  "}
    )
    assert response.status_code == 201
    assert response.json()["name"] == "My Repo"


def test_registry_survives_restart(make_client: ClientFactory, git_repo: Path) -> None:
    created = make_client().post("/api/projects", json={"path": str(git_repo)}).json()
    restarted = make_client()  # re-initializes the same database file
    assert restarted.get("/api/projects").json() == {"projects": [created]}


def test_duplicate_registration_is_rejected(make_client: ClientFactory, git_repo: Path) -> None:
    client = make_client()
    assert client.post("/api/projects", json={"path": str(git_repo)}).status_code == 201
    response = client.post("/api/projects", json={"path": str(git_repo)})
    assert response.status_code == 409
    assert "already registered" in response.json()["detail"]
    assert len(client.get("/api/projects").json()["projects"]) == 1


def test_registration_does_not_modify_repository(
    make_client: ClientFactory, git_repo: Path
) -> None:
    (git_repo / "file.txt").write_text("content\n", encoding="utf-8")
    before = {p: p.stat().st_mtime_ns for p in git_repo.rglob("*")}
    assert make_client().post("/api/projects", json={"path": str(git_repo)}).status_code == 201
    assert {p: p.stat().st_mtime_ns for p in git_repo.rglob("*")} == before
    assert not (git_repo / ".aido").exists()


@pytest.mark.parametrize(
    ("payload", "message"),
    [
        ({"path": "relative/repo"}, "absolute"),
        ({"path": "\\\\server\\share"}, "network"),
    ],
)
def test_invalid_paths_are_rejected(
    make_client: ClientFactory, payload: dict[str, str], message: str
) -> None:
    client = make_client()
    response = client.post("/api/projects", json=payload)
    assert response.status_code == 400
    assert message in response.json()["detail"]
    assert client.get("/api/projects").json() == {"projects": []}


def test_missing_and_non_git_directories_are_rejected(
    make_client: ClientFactory, tmp_path: Path
) -> None:
    client = make_client()
    plain = tmp_path / "plain"
    plain.mkdir()
    missing = client.post("/api/projects", json={"path": str(tmp_path / "missing")})
    not_git = client.post("/api/projects", json={"path": str(plain)})
    assert missing.status_code == 400
    assert "does not exist" in missing.json()["detail"]
    assert not_git.status_code == 400
    assert "not a Git working tree" in not_git.json()["detail"]
    assert client.get("/api/projects").json() == {"projects": []}


def test_control_characters_in_name_are_rejected(
    make_client: ClientFactory, git_repo: Path
) -> None:
    response = make_client().post(
        "/api/projects", json={"path": str(git_repo), "name": "bad\x1bname"}
    )
    assert response.status_code == 400
    assert "control characters" in response.json()["detail"]


@pytest.mark.parametrize(
    "payload",
    [{}, {"path": ""}, {"path": "/x", "command": "rm -rf /"}, {"path": "/x", "name": "n" * 101}],
)
def test_malformed_payloads_are_rejected(
    make_client: ClientFactory, payload: dict[str, Any]
) -> None:
    assert make_client().post("/api/projects", json=payload).status_code == 422


def test_non_json_body_is_rejected(make_client: ClientFactory, git_repo: Path) -> None:
    response = make_client().post(
        "/api/projects",
        content=json.dumps({"path": str(git_repo)}),
        headers={"Content-Type": "text/plain"},
    )
    assert response.status_code == 422


@pytest.mark.parametrize("method", ["put", "patch", "delete"])
def test_projects_cannot_be_changed_or_deleted(make_client: ClientFactory, method: str) -> None:
    assert getattr(make_client(), method)("/api/projects").status_code == 405


def test_storage_failure_returns_generic_503(
    make_client: ClientFactory, isolated_aido_env: Path, caplog: pytest.LogCaptureFixture
) -> None:
    client = make_client()
    (isolated_aido_env / "aido.db").unlink()
    with caplog.at_level(logging.ERROR, logger="aido.web"):
        response = client.get("/api/projects")
    assert response.status_code == 503
    assert response.json() == {"detail": "storage is unavailable; see the AIDO server log"}
    assert str(isolated_aido_env) not in response.text
    assert "aido.db" not in response.text
    assert "aido.db" in caplog.text  # technical details go to the log
    assert response.headers["x-frame-options"] == "DENY"
    assert not (isolated_aido_env / "aido.db").exists()


def test_sqlite_error_text_is_not_returned(
    make_client: ClientFactory, isolated_aido_env: Path, git_repo: Path
) -> None:
    client = make_client()
    with sqlite3.connect(isolated_aido_env / "aido.db") as conn:
        conn.execute("DROP TABLE projects")
    conn.close()
    for response in (
        client.get("/api/projects"),
        client.post("/api/projects", json={"path": str(git_repo)}),
    ):
        assert response.status_code == 503
        assert "no such table" not in response.text
        assert "sqlite" not in response.text.lower()


def test_non_duplicate_integrity_error_returns_generic_503(
    make_client: ClientFactory,
    isolated_aido_env: Path,
    git_repo: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    client = make_client()
    with sqlite3.connect(isolated_aido_env / "aido.db") as conn:
        conn.execute(
            "CREATE TRIGGER block_inserts BEFORE INSERT ON projects "
            "BEGIN SELECT RAISE(ABORT, 'blocked by trigger'); END"
        )
    conn.close()
    with caplog.at_level(logging.ERROR, logger="aido.web"):
        response = client.post("/api/projects", json={"path": str(git_repo)})
    assert response.status_code == 503
    assert response.json() == {"detail": "storage is unavailable; see the AIDO server log"}
    assert "already registered" not in response.text
    assert "blocked by trigger" not in response.text
    assert "blocked by trigger" in caplog.text


def test_unexpected_errors_return_generic_500(
    isolated_aido_env: Path, caplog: pytest.LogCaptureFixture
) -> None:
    def broken_validator(raw: str) -> Path:
        raise RuntimeError(f"internal failure at {isolated_aido_env}/secret-file")

    paths = default_paths()
    app = create_app(
        config=AidoConfig(),
        paths=paths,
        database=initialize_database(paths.data_dir),
        checks=fake_checks_for_errors,
        validate_path=broken_validator,
    )
    client = TestClient(app, base_url=LOCAL_BASE_URL, raise_server_exceptions=False)
    with caplog.at_level(logging.ERROR, logger="aido.web"):
        response = client.post("/api/projects", json={"path": "/x"})
    assert response.status_code == 500
    assert response.json() == {"detail": "internal server error; see the AIDO server log"}
    assert "secret-file" not in response.text
    assert "Traceback" not in response.text
    assert "RuntimeError" in caplog.text
    assert response.headers["content-security-policy"].startswith("default-src 'self'")


def fake_checks_for_errors() -> list[CheckResult]:
    return []


def test_git_details_are_logged_not_returned(
    make_client: ClientFactory, caplog: pytest.LogCaptureFixture
) -> None:
    def rejecting_validator(raw: str) -> Path:
        raise WorktreeError(
            "Git rejected the directory; see the AIDO server log for details",
            detail="/home/user/repo: fatal: detected dubious ownership in repository",
        )

    client = make_client(validate_path=rejecting_validator)
    with caplog.at_level(logging.WARNING, logger="aido.web"):
        response = client.post("/api/projects", json={"path": "/home/user/repo"})
    assert response.status_code == 400
    assert response.json() == {
        "detail": "Git rejected the directory; see the AIDO server log for details"
    }
    assert "dubious" in caplog.text


def test_user_errors_do_not_echo_paths(make_client: ClientFactory, tmp_path: Path) -> None:
    secret_dir = tmp_path / "private-client-name"
    secret_dir.mkdir()
    client = make_client()
    for path in (str(secret_dir), str(secret_dir / "missing"), str(secret_dir / ".."), "rel/x"):
        response = client.post("/api/projects", json={"path": path})
        assert response.status_code == 400
        assert "private-client-name" not in response.text


def test_validation_errors_do_not_echo_input(make_client: ClientFactory) -> None:
    response = make_client().post(
        "/api/projects", json={"path": "/x", "command": "secret-command-value"}
    )
    assert response.status_code == 422
    assert "secret-command-value" not in response.text
    assert response.json()["detail"][0]["loc"] == ["body", "command"]

    broken = make_client().post(
        "/api/projects",
        content='{"path": "secret-broken-json',
        headers={"Content-Type": "application/json"},
    )
    assert broken.status_code == 422
    assert "secret-broken-json" not in broken.text


# --- local-only guards ---------------------------------------------------------


@pytest.mark.parametrize(
    "host",
    [
        "evil.example",
        "evil.example:8000",
        "192.168.1.5:8000",
        "0.0.0.0:8000",
        "",
        "127.0.0.1:0",
        "127.0.0.1:65536",
        "127.0.0.1:99999",
        "127.0.0.1:",
        "127.0.0.1:80:80",
        "127.0.0.1 :8000",
        "user@127.0.0.1:8000",
        "127.0.0.1:8000/path",
        "localhost.evil.example",
        "[::1",
        "[::1]x",
        "[::ffff:192.168.1.5]:8000",
    ],
)
def test_invalid_host_header_is_rejected(make_client: ClientFactory, host: str) -> None:
    response = make_client().get("/api/health", headers={"Host": host})
    assert response.status_code == 400
    assert response.json() == {"detail": "invalid Host header"}


@pytest.mark.parametrize("host", ["[::1", "[::1]x"])
def test_malformed_ipv6_host_is_rejected_on_post_and_unknown_paths(
    make_client: ClientFactory, host: str
) -> None:
    # Regression: building request.url for these headers raises "Invalid IPv6 URL".
    client = make_client()
    for response in (
        client.post("/api/projects", json={"path": "/x"}, headers={"Host": host}),
        client.get("/api/does-not-exist", headers={"Host": host}),
    ):
        assert response.status_code == 400
        assert response.json() == {"detail": "invalid Host header"}
        assert response.headers["cache-control"] == "no-store"


@pytest.mark.parametrize(
    "host", ["127.0.0.1:8000", "localhost:8000", "[::1]:8000", "localhost", "127.0.0.1:65535"]
)
def test_loopback_host_header_is_accepted(make_client: ClientFactory, host: str) -> None:
    assert make_client().get("/api/health", headers={"Host": host}).status_code == 200


def raw_request(client: TestClient, method: str, headers: list[tuple[bytes, bytes]]) -> Any:
    """Send a request with exactly these (possibly duplicated) headers through the ASGI app."""
    messages: list[dict[str, Any]] = []
    body = b'{"path": "/nonexistent-aido-test"}'
    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": method,
        "scheme": "http",
        "path": "/api/projects",
        "raw_path": b"/api/projects",
        "query_string": b"",
        "root_path": "",
        "headers": [(b"content-type", b"application/json"), *headers],
        "client": ("127.0.0.1", 50000),
        "server": ("127.0.0.1", 8000),
    }

    async def receive() -> dict[str, Any]:
        return {"type": "http.request", "body": body, "more_body": False}

    async def send(message: dict[str, Any]) -> None:
        messages.append(message)

    asyncio.run(client.app(scope, receive, send))  # type: ignore[arg-type]
    start = next(m for m in messages if m["type"] == "http.response.start")
    return start["status"], dict(start["headers"])


def test_duplicate_host_headers_are_rejected(make_client: ClientFactory) -> None:
    status, headers = raw_request(
        make_client(), "GET", [(b"host", b"127.0.0.1:8000"), (b"host", b"evil.example")]
    )
    assert status == 400
    assert headers[b"x-frame-options"] == b"DENY"


def test_non_ascii_host_header_bytes_are_rejected(make_client: ClientFactory) -> None:
    status, _ = raw_request(make_client(), "GET", [(b"host", "127.0.0.1:８０".encode())])
    assert status == 400


def test_non_ascii_origin_bytes_are_rejected(make_client: ClientFactory) -> None:
    origin = "http://127.0.0.1:８０００".encode()
    status, _ = raw_request(
        make_client(), "POST", [(b"host", b"127.0.0.1:8000"), (b"origin", origin)]
    )
    assert status == 403


def test_missing_host_header_is_rejected(make_client: ClientFactory) -> None:
    status, _ = raw_request(make_client(), "GET", [])
    assert status == 400


def test_duplicate_origin_headers_are_rejected(make_client: ClientFactory) -> None:
    status, headers = raw_request(
        make_client(),
        "POST",
        [
            (b"host", b"127.0.0.1:8000"),
            (b"origin", b"http://127.0.0.1:8000"),
            (b"origin", b"http://evil.example"),
        ],
    )
    assert status == 403
    assert b"content-security-policy" in headers


def test_rejections_carry_security_headers(make_client: ClientFactory) -> None:
    client = make_client()
    rejected = [
        client.get("/api/health", headers={"Host": "evil.example"}),
        client.post(
            "/api/projects", json={"path": "/x"}, headers={"Origin": "http://evil.example"}
        ),
    ]
    for response in rejected:
        assert response.status_code in (400, 403)
        assert response.headers["x-content-type-options"] == "nosniff"
        assert response.headers["x-frame-options"] == "DENY"
        assert "frame-ancestors 'none'" in response.headers["content-security-policy"]
        assert response.headers["cache-control"] == "no-store"


@pytest.mark.parametrize(
    "origin",
    [
        "http://evil.example",
        "http://127.0.0.1:3000",
        "http://localhost:8000",  # allowed alias, but differs from the Host header
        "https://127.0.0.1:8000",
        "HTTP://127.0.0.1:8000",
        "null",
        "",
        " http://127.0.0.1:8000",
        "http://127.0.0.1:8000 ",
        "http://127.0.0.1:8000/",
        "http://127.0.0.1:8000/path",
        "http://127.0.0.1:8000?q=1",
        "http://127.0.0.1:8000#frag",
        "http://user@127.0.0.1:8000",
        "http://user:pw@127.0.0.1:8000",
        "http://127.0.0.1:8000@evil.example",
        "http://127.0.0.1:08000x",
        "http://127.0.0.1:0",
        "http://127.0.0.1:65536",
        "http://127.0.0.1",
        "http://127.0.0.2:8000",
        "http://[::1]:8000",
        "http://127.0.0.1:8000, http://evil.example",
        "//127.0.0.1:8000",
        "127.0.0.1:8000",
        "file://",
        "http:/127.0.0.1:8000",
    ],
)
def test_invalid_or_foreign_origin_is_rejected(
    make_client: ClientFactory, git_repo: Path, origin: str
) -> None:
    client = make_client()
    response = client.post(
        "/api/projects", json={"path": str(git_repo)}, headers={"Origin": origin}
    )
    assert response.status_code == 403, origin
    assert response.json() == {"detail": "cross-origin request rejected"}
    assert client.get("/api/projects").json() == {"projects": []}


@pytest.mark.parametrize("site", ["cross-site", "same-site", "CROSS-SITE"])
def test_cross_site_fetch_metadata_is_rejected(
    make_client: ClientFactory, git_repo: Path, site: str
) -> None:
    response = make_client().post(
        "/api/projects", json={"path": str(git_repo)}, headers={"Sec-Fetch-Site": site}
    )
    assert response.status_code == 403


def test_same_origin_post_is_accepted(make_client: ClientFactory, git_repo: Path) -> None:
    response = make_client().post(
        "/api/projects",
        json={"path": str(git_repo)},
        headers={"Origin": LOCAL_BASE_URL, "Sec-Fetch-Site": "same-origin"},
    )
    assert response.status_code == 201


def test_localhost_alias_origin_is_accepted(make_client: ClientFactory, git_repo: Path) -> None:
    response = make_client().post(
        "/api/projects",
        json={"path": str(git_repo)},
        headers={"Host": "localhost:8000", "Origin": "http://localhost:8000"},
    )
    assert response.status_code == 201


def test_ipv6_server_accepts_only_its_own_origin(
    make_client: ClientFactory, git_repo: Path
) -> None:
    client = make_client(config=AidoConfig(host="::1", port=8123))
    ok = {"Host": "[::1]:8123", "Origin": "http://[::1]:8123"}
    wrong = {"Host": "[::1]:8123", "Origin": "http://127.0.0.1:8123"}
    assert client.post("/api/projects", json={"path": "/x"}, headers=wrong).status_code == 403
    response = client.post("/api/projects", json={"path": str(git_repo)}, headers=ok)
    assert response.status_code == 201


def test_missing_origin_is_accepted_for_non_browser_clients(
    make_client: ClientFactory, git_repo: Path
) -> None:
    response = make_client().post("/api/projects", json={"path": str(git_repo)})
    assert response.status_code == 201


def test_safe_methods_ignore_origin(make_client: ClientFactory) -> None:
    response = make_client().get("/api/health", headers={"Origin": "http://evil.example"})
    assert response.status_code == 200


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("127.0.0.1", ("127.0.0.1", None)),
        ("127.0.0.1:8000", ("127.0.0.1", 8000)),
        ("[::1]:8000", ("::1", 8000)),
        ("[0:0:0:0:0:0:0:1]", ("::1", None)),
        ("LOCALHOST:1", ("localhost", 1)),
        ("127.0.0.1:65535", ("127.0.0.1", 65535)),
        ("127.0.0.1:0", None),
        ("127.0.0.1:65536", None),
        ("127.0.0.1:abc", None),
        ("127.0.0.1:８０", None),
        ("[::1", None),
        ("10.0.0.1:8000", None),
        ("127.0.0.1\n", None),
    ],
)
def test_parse_host_header(value: str, expected: tuple[str, int | None] | None) -> None:
    assert parse_host_header(value) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("http://127.0.0.1:8000", ("127.0.0.1", 8000)),
        ("http://localhost", ("localhost", 80)),
        ("http://[::1]:9000", ("::1", 9000)),
        ("http://127.0.0.1:8000/", None),
        ("https://127.0.0.1:8000", None),
        ("http://evil.example:8000", None),
        ("http://127.0.0.1:8000\n", None),
        ("http://127.0.0.1:８０００", None),
        ("http://１２７.0.0.1:8000", None),
    ],
)
def test_parse_origin(value: str, expected: tuple[str, int] | None) -> None:
    assert parse_origin(value) == expected


def test_allowed_origins() -> None:
    assert allowed_origins(AidoConfig()) == {("127.0.0.1", 8000), ("localhost", 8000)}
    assert allowed_origins(AidoConfig(host="localhost", port=9)) == {
        ("127.0.0.1", 9),
        ("localhost", 9),
    }
    assert allowed_origins(AidoConfig(host="::1")) == {("::1", 8000)}


# --- no agent calls ------------------------------------------------------------


def _forbidden_checks() -> list[CheckResult]:
    raise AssertionError("doctor checks must not run for this request")


def test_no_subprocess_for_non_diagnostic_endpoints(
    monkeypatch: pytest.MonkeyPatch, make_client: ClientFactory
) -> None:
    def forbidden(*args: object, **kwargs: object) -> None:
        raise AssertionError(f"unexpected subprocess call: {args}")

    monkeypatch.setattr(subprocess, "run", forbidden)
    monkeypatch.setattr(subprocess, "Popen", forbidden)
    client = make_client(checks=_forbidden_checks)
    for path in ("/", "/static/app.js", "/api/health", "/api/config", "/api/projects"):
        assert client.get(path).status_code == 200


def test_doctor_endpoint_only_runs_version_queries(
    monkeypatch: pytest.MonkeyPatch, isolated_aido_env: Path
) -> None:
    calls: list[list[str]] = []

    def fake_run(args: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        assert "shell" not in kwargs
        calls.append(args)
        return subprocess.CompletedProcess(args, 0, "tool 1.0\n", "")

    tools = {"git": "/usr/bin/git", "claude": "/opt/bin/claude", "codex": "/opt/bin/codex"}
    monkeypatch.setattr("aido.doctor.shutil.which", tools.get)
    monkeypatch.setattr("aido.doctor.subprocess.run", fake_run)
    paths = default_paths()
    app = create_app(config=AidoConfig(), paths=paths, database=initialize_database(paths.data_dir))
    client = TestClient(app, base_url=LOCAL_BASE_URL)
    assert calls == []  # building the app runs nothing
    assert client.get("/api/doctor").json()["result"] == "ok"
    assert sorted(calls) == sorted([str(Path(p)), "--version"] for p in tools.values())
