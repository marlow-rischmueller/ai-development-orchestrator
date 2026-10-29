"""Ollama in the dashboard API and the client's cancellation (needs loopback connections)."""

from __future__ import annotations

import json
import socket
import threading
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from aido.agents.ollama import status as ollama_status
from aido.agents.ollama.client import OllamaCancelled, http_transport
from aido.config import AidoConfig, OllamaConfig, default_paths
from aido.engine.scheduler import AgentSet, Orchestrator
from aido.git.repo import GitRepo
from aido.storage import initialize_database
from aido.storage.engine import EngineStore
from aido.web import ollama_api
from aido.web.app import create_app

from engine_helpers import FakeTestRunner, ScriptedReviewer, ScriptedWorker

# Needs a loopback connection (asyncio/TestClient/server), which AIDO's sandbox blocks:
# runs in the loopback check, see docs/SELF_DEVELOPMENT.md.
pytestmark = pytest.mark.loopback

BASE = "http://127.0.0.1:8000"
DIGEST = "f" * 64


def fake_server(method: str, url: str, body: bytes | None, *_: Any) -> tuple[int, bytes]:
    path = url.split("11434", 1)[1]
    data: dict[str, Any] = {
        "/api/version": {"version": "0.0-fake"},
        "/api/tags": {
            "models": [
                {
                    "name": "local:7b",
                    "digest": DIGEST,
                    "size": 10_000,
                    "details": {"quantization_level": "Q4_K_M", "parameter_size": "7B"},
                },
                {"name": "big:cloud", "digest": "e" * 64, "size": 1, "remote_host": "x"},
            ]
        },
        "/api/show": {
            "capabilities": ["completion", "tools"],
            "model_info": {"a.context_length": 8192},
        },
        "/api/ps": {
            "models": [
                {
                    "name": "local:7b",
                    "digest": DIGEST,
                    "size": 500,
                    "size_vram": 500,
                    "context_length": 16384,
                }
            ]
        },
    }[path]
    return 200, json.dumps(data).encode()


def test_the_status_api_lists_local_models_and_flags_unverifiable_residency(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config = AidoConfig(ollama=OllamaConfig(endpoint="http://192.168.0.9:11434"))
    original = ollama_status.server_status
    monkeypatch.setattr(
        ollama_api,
        "server_status",
        lambda cfg, fresh=False: original(cfg, transport=fake_server, fresh=True),
    )
    paths = default_paths()
    database = initialize_database(paths.data_dir)
    orchestrator = Orchestrator(
        store=EngineStore(database),
        data_dir=paths.data_dir,
        test_commands={},
        agents=lambda _s: AgentSet(worker=ScriptedWorker(), reviewer=ScriptedReviewer()),
        test_runner=FakeTestRunner(),
        git=lambda p: GitRepo(p, hooks_dir=paths.data_dir / "hooks"),
        allow_real_agent_calls=False,
    )
    app = create_app(config=config, paths=paths, database=database, orchestrator=orchestrator)
    client = TestClient(app, base_url=BASE)
    data = client.get("/api/ollama/status").json()
    server = data["server"]
    assert server["reachable"] and server["version"] == "0.0-fake" and server["plain_http"]
    names = {m["name"]: m for m in server["models"]}
    assert names["big:cloud"]["cloud"] and not names["local:7b"]["cloud"]
    assert names["local:7b"]["context_length"] == 8192
    assert "nicht verifizierbar" in server["loaded"][0]["residency"]  # 500 B of a 10 kB model
    assert data["assessments"] == [] and set(data["recommendations"]) == {
        "planner",
        "worker",
        "reviewer",
    }
    info = ollama_status.harness_info(config.ollama, transport=fake_server)
    options = {m.id: m for m in info.models}
    assert options["local:7b"].runnable and not options["big:cloud"].runnable
    # The endpoint cannot be changed through the API.
    assert client.post("/api/ollama/status", json={}).status_code in (404, 405)


def test_cancelling_closes_the_connection() -> None:
    cancel = threading.Event()
    cancel.set()
    server = socket.socket()
    server.bind(("127.0.0.1", 0))
    server.listen(1)
    port = server.getsockname()[1]
    try:
        with pytest.raises(OllamaCancelled):
            http_transport("POST", f"http://127.0.0.1:{port}/api/chat", b"{}", 2, 30, cancel)
    finally:
        server.close()
