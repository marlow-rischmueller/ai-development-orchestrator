"""Advisory reviews through the HTTP API: the task page data and the user's decision."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from aido.agents.base import ReviewRequest, ReviewResult
from aido.agents.mock import MockPlanner
from aido.config import AidoConfig, default_paths
from aido.engine.scheduler import AgentSet, Orchestrator
from aido.engine.service import SchedulerService
from aido.git.repo import GitRepo
from aido.models import Finding, RunState, Verdict
from aido.storage import initialize_database
from aido.storage.engine import EngineStore
from aido.web.app import create_app

from engine_helpers import FakeTestRunner, ScriptedReviewer, ScriptedWorker, make_repo

# TestClient needs a loopback connection: runs in the loopback check (docs/SELF_DEVELOPMENT.md).
pytestmark = pytest.mark.loopback

BASE = "http://127.0.0.1:8000"


class Objecting:
    harness = "ollama"
    role = "reviewer"

    def review(self, request: ReviewRequest) -> ReviewResult:
        finding = Finding(
            severity="high", file="README.md", line=1, title="Geheimnis im Log", explanation="x"
        )
        return ReviewResult(
            Verdict.CHANGES_REQUESTED,
            "Einwand",
            (finding,),
            context_complete=True,
            observed_model=f"{request.model}@{'c' * 64}/standard:fp",
        )


def make(tmp_path: Path) -> tuple[TestClient, Orchestrator, str]:
    paths = default_paths()
    database = initialize_database(paths.data_dir)
    worker, reviewer = ScriptedWorker(), ScriptedReviewer()
    orchestrator = Orchestrator(
        store=EngineStore(database),
        data_dir=paths.data_dir,
        test_commands={"python-unittest": ("python", "-m", "unittest")},
        agents=lambda s: AgentSet(
            worker=worker,
            reviewer=reviewer,
            planner=MockPlanner(),
            advisory=tuple(Objecting() for _ in s.advisory_review_models),  # type: ignore[misc]
        ),
        test_runner=FakeTestRunner(),
        git=lambda p: GitRepo(p, hooks_dir=paths.data_dir / "hooks"),
        allow_real_agent_calls=False,
    )
    app = create_app(config=AidoConfig(), paths=paths, database=database, orchestrator=orchestrator)
    client = TestClient(app, base_url=BASE)
    repo = make_repo(tmp_path / "repo")
    project = client.post("/api/projects", json={"path": str(repo)}).json()
    response = client.patch(
        f"/api/projects/{project['id']}/settings",
        json={
            "version": 1,
            "settings": {
                "test_command_id": "python-unittest",
                "trusted_local_code": True,
                "isolation": "none",
                "advisory_review_models": ["gemma4:31b-it-q4_K_M", "qwen3.8:27b"],
            },
        },
    )
    assert response.status_code == 200, response.text
    return client, orchestrator, project["id"]


def test_task_page_shows_the_panel_and_takes_the_decision(tmp_path: Path) -> None:
    client, orchestrator, pid = make(tmp_path)
    client.post(
        f"/api/projects/{pid}/tasks",
        json={"title": "Feature", "description": "Do it.", "acceptance": "works"},
    )
    run = client.post(f"/api/projects/{pid}/runs", json={"limits": {}}).json()
    SchedulerService(orchestrator).run_until_idle(300)
    assert orchestrator.store.get_run(run["id"]).state is RunState.NEEDS_USER
    task_id = orchestrator.store.list_tasks(pid)[0].id

    detail = client.get(f"/api/tasks/{task_id}").json()
    advisory = detail["advisory"]
    assert advisory["offer_pending"] is True
    assert advisory["current"]["status"] == "objections"
    assert advisory["current"]["findings"][0]["reported_by"] == 2
    assert advisory["current"]["findings"][0]["security"] is True
    assert {r["role"] for r in detail["reviews"]} == {"advisory-1", "advisory-2", "reviewer"}
    assert [r["advisory"] for r in detail["reviews"]].count(True) == 2
    sha = advisory["current"]["sha"]

    wrong = client.post(
        f"/api/tasks/{task_id}/advisory-decision", json={"sha": "0" * 40, "choice": "continue"}
    )
    assert wrong.status_code == 409
    invalid = client.post(
        f"/api/tasks/{task_id}/advisory-decision", json={"sha": sha, "choice": "ollama"}
    )
    assert invalid.status_code == 422
    ok = client.post(
        f"/api/tasks/{task_id}/advisory-decision", json={"sha": sha, "choice": "continue"}
    )
    assert ok.status_code == 200, ok.text
    assert ok.json()["advisory"]["decisions"][0]["choice"] == "continue"
    again = client.post(
        f"/api/tasks/{task_id}/advisory-decision", json={"sha": sha, "choice": "continue"}
    )
    assert again.status_code == 409
    SchedulerService(orchestrator).run_until_idle(300)
    assert orchestrator.store.get_run(run["id"]).state is RunState.COMPLETED
