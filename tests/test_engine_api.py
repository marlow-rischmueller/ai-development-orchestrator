"""Dashboard API for tasks, settings and runs, driven end to end with mock agents."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from aido.config import AidoConfig, default_paths
from aido.engine.scheduler import AgentSet, Orchestrator
from aido.engine.service import SchedulerService
from aido.git.repo import GitRepo
from aido.storage import initialize_database
from aido.storage.engine import EngineStore
from aido.web.app import create_app

from engine_helpers import FakeTestRunner, ScriptedReviewer, ScriptedWorker, make_repo

# Needs a loopback connection (asyncio/TestClient/server), which AIDO's sandbox blocks:
# runs in the loopback check, see docs/SELF_DEVELOPMENT.md.
pytestmark = pytest.mark.loopback

BASE = "http://127.0.0.1:8000"
EVIL = {"Origin": "http://evil.example"}


def make_api(tmp_path: Path) -> tuple[TestClient, Orchestrator, Path]:
    paths = default_paths()
    database = initialize_database(paths.data_dir)
    worker, reviewer = ScriptedWorker(), ScriptedReviewer()
    orchestrator = Orchestrator(
        store=EngineStore(database),
        data_dir=paths.data_dir,
        test_commands={"python-unittest": ("python", "-m", "unittest")},
        agents=lambda _s: AgentSet(worker=worker, reviewer=reviewer),
        test_runner=FakeTestRunner(),
        git=lambda p: GitRepo(p, hooks_dir=paths.data_dir / "hooks"),
        allow_real_agent_calls=False,
    )
    app = create_app(config=AidoConfig(), paths=paths, database=database, orchestrator=orchestrator)
    return TestClient(app, base_url=BASE), orchestrator, make_repo(tmp_path / "repo")


def setup_project(client: TestClient, repo: Path) -> str:
    project = client.post("/api/projects", json={"path": str(repo)}).json()
    response = client.patch(
        f"/api/projects/{project['id']}/settings",
        json={
            "version": 1,
            "settings": {
                "test_command_id": "python-unittest",
                "trusted_local_code": True,
                "isolation": "none",
            },
        },
    )
    assert response.status_code == 200, response.text
    assert response.json()["version"] == 2
    return project["id"]


def test_full_run_through_the_api(tmp_path: Path) -> None:
    client, orchestrator, repo = make_api(tmp_path)
    pid = setup_project(client, repo)
    for title, deps in (("A", []), ("B", ["T1"]), ("C", ["T2"])):
        response = client.post(
            f"/api/projects/{pid}/tasks",
            json={
                "title": title,
                "description": "[mock-review:changes=1]" if title == "A" else title,
                "acceptance": "works",
                "depends_on": deps,
            },
        )
        assert response.status_code == 201, response.text
    tasks = client.get(f"/api/projects/{pid}/tasks").json()["tasks"]
    assert [(t["key"], t["ready"]) for t in tasks] == [("T1", True), ("T2", False), ("T3", False)]

    run = client.post(f"/api/projects/{pid}/runs", json={"limits": {}}).json()
    assert run["state"] == "running"
    assert client.post(f"/api/projects/{pid}/runs", json={}).status_code == 409

    SchedulerService(orchestrator).run_until_idle()

    detail = client.get(f"/api/runs/{run['id']}").json()
    assert detail["state"] == "completed"
    assert detail["tasks_completed"] == 3
    tasks = client.get(f"/api/projects/{pid}/tasks").json()["tasks"]
    assert all(t["status"] == "completed" for t in tasks)
    reviews = client.get(f"/api/runs/{run['id']}/reviews").json()
    assert [r["verdict"] for r in reviews["reviews"]] == [
        "changes_requested",
        "approved",
        "approved",
        "approved",
    ]
    assert all(len(r["sha"]) == 40 for r in reviews["reviews"])
    events = client.get(f"/api/runs/{run['id']}/events").json()["events"]
    types = [e["type"] for e in events]
    assert types.count("task_started") == 3 and "correction_started" in types
    later = client.get(f"/api/runs/{run['id']}/events?after={events[-1]['id']}").json()
    assert later["events"] == []
    report = client.get(f"/api/runs/{run['id']}/report").json()
    assert report["counts"]["correction_rounds"] == 1
    markdown = client.get(f"/api/runs/{run['id']}/report?format=md")
    assert markdown.headers["content-type"].startswith("text/markdown")
    assert "T3" in markdown.text


def test_run_controls_and_errors(tmp_path: Path) -> None:
    client, _orchestrator, repo = make_api(tmp_path)
    pid = setup_project(client, repo)
    client.post(f"/api/projects/{pid}/tasks", json={"title": "A"})
    run = client.post(f"/api/projects/{pid}/runs", json={}).json()
    assert client.post(f"/api/runs/{run['id']}/pause").json()["control"] == "pause"
    assert client.post(f"/api/runs/{run['id']}/explode").status_code == 404
    assert client.get("/api/runs/nope").status_code == 404
    assert client.post(f"/api/runs/{run['id']}/close").status_code == 200
    assert client.post(f"/api/runs/{run['id']}/resume").status_code == 409


def test_run_start_preconditions_are_reported(tmp_path: Path) -> None:
    client, _o, repo = make_api(tmp_path)
    project = client.post("/api/projects", json={"path": str(repo)}).json()
    response = client.post(f"/api/projects/{project['id']}/runs", json={})
    assert response.status_code == 409
    assert "Testbefehl" in response.json()["detail"]


def test_settings_validation_and_version_conflict(tmp_path: Path) -> None:
    client, _o, repo = make_api(tmp_path)
    pid = setup_project(client, repo)
    stale = client.patch(
        f"/api/projects/{pid}/settings",
        json={"version": 1, "settings": {"max_correction_rounds": 3}},
    )
    assert stale.status_code == 409
    too_many = client.patch(
        f"/api/projects/{pid}/settings",
        json={"version": 2, "settings": {"max_correction_rounds": 4}},
    )
    assert too_many.status_code == 422
    injected = client.patch(
        f"/api/projects/{pid}/settings",
        json={"version": 2, "settings": {"worker_model": "x; rm -rf /"}},
    )
    assert injected.status_code == 422
    unknown_cmd = client.patch(
        f"/api/projects/{pid}/settings",
        json={"version": 2, "settings": {"test_command_id": "evil"}},
    )
    assert unknown_cmd.status_code == 422
    no_cmdline = client.patch(
        f"/api/projects/{pid}/settings",
        json={"version": 2, "settings": {"test_argv": ["calc.exe"]}},
    )
    assert no_cmdline.status_code == 422


def test_markdown_and_json_import(tmp_path: Path) -> None:
    client, _o, repo = make_api(tmp_path)
    pid = setup_project(client, repo)
    markdown = (
        "# Backlog\n\n## Parser\nParse input.\nAcceptance: handles empty input\nPriority: 1\n\n"
        "## Printer\nPrint output.\nDepends: T1\n"
    )
    result = client.post(
        f"/api/projects/{pid}/tasks/import", json={"format": "markdown", "content": markdown}
    )
    assert result.status_code == 201, result.text
    assert result.json()["created"] == ["T1", "T2"]
    result = client.post(
        f"/api/projects/{pid}/tasks/import",
        json={"format": "json", "content": '[{"title": "Third", "depends_on": ["T2"]}]'},
    )
    assert result.json()["created"] == ["T3"]
    tasks = {t["key"]: t for t in client.get(f"/api/projects/{pid}/tasks").json()["tasks"]}
    assert tasks["T1"]["acceptance"] == "handles empty input"
    assert tasks["T1"]["priority"] == 1
    assert tasks["T2"]["depends_on"] == ["T1"]
    assert tasks["T3"]["depends_on"] == ["T2"]
    bad = client.post(
        f"/api/projects/{pid}/tasks/import", json={"format": "json", "content": "{nope"}
    )
    assert bad.status_code == 422
    cycle = client.patch(f"/api/tasks/{tasks['T1']['id']}", json={"depends_on": ["T3"]})
    assert cycle.status_code == 422
    assert "cycle" in cycle.json()["detail"]


def test_engine_mutations_reject_cross_origin_requests(tmp_path: Path) -> None:
    client, _o, repo = make_api(tmp_path)
    pid = setup_project(client, repo)
    assert (
        client.post(f"/api/projects/{pid}/tasks", json={"title": "x"}, headers=EVIL).status_code
        == 403
    )
    assert client.post(f"/api/projects/{pid}/runs", json={}, headers=EVIL).status_code == 403
    assert (
        client.patch(
            f"/api/projects/{pid}/settings", json={"version": 2, "settings": {}}, headers=EVIL
        ).status_code
        == 403
    )
    assert client.get(f"/api/projects/{pid}/tasks").json()["tasks"] == []
