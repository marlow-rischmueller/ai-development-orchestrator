"""Dashboard API of the expansion phase: overview, board, attention, sessions, plans, Git."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from aido.agents.mock import MockPlanner
from aido.config import AidoConfig, default_paths
from aido.engine.scheduler import AgentSet, Orchestrator
from aido.engine.service import SchedulerService
from aido.git.repo import GitRepo
from aido.sandbox.provider import SandboxProvider
from aido.sandbox.verify import SandboxVerification
from aido.storage import initialize_database
from aido.storage.engine import EngineStore
from aido.web.app import create_app

from engine_helpers import FakeTestRunner, ScriptedReviewer, ScriptedWorker, git, make_repo

# Needs a loopback connection (asyncio/TestClient/server), which AIDO's sandbox blocks:
# runs in the loopback check, see docs/SELF_DEVELOPMENT.md.
pytestmark = pytest.mark.loopback

BASE = "http://127.0.0.1:8000"


class Api:
    def __init__(self, tmp_path: Path, *, sandbox_ok: bool | None = None) -> None:
        paths = default_paths()
        database = initialize_database(paths.data_dir)
        self.worker, self.reviewer = ScriptedWorker(), ScriptedReviewer()
        store = EngineStore(database)
        sandbox = None
        if sandbox_ok is not None:

            def verifier(_sandbox, _work) -> SandboxVerification:  # noqa: ANN001
                return SandboxVerification(
                    "codex-windows-sandbox", sandbox_ok, datetime.now(UTC), "geprüft"
                )

            sandbox = SandboxProvider(store, paths.data_dir / "probe", verifier=verifier)
        self.orchestrator = Orchestrator(
            store=store,
            data_dir=paths.data_dir,
            test_commands={"python-unittest": ("python", "-m", "unittest")},
            agents=lambda _s: AgentSet(self.worker, self.reviewer, MockPlanner()),
            test_runner=FakeTestRunner(),
            git=lambda p: GitRepo(p, hooks_dir=paths.data_dir / "hooks"),
            allow_real_agent_calls=False,
            sandbox=sandbox,
            sandbox_runner=FakeTestRunner() if sandbox_ok else None,
        )
        app = create_app(
            config=AidoConfig(), paths=paths, database=database, orchestrator=self.orchestrator
        )
        self.client = TestClient(app, base_url=BASE)
        self.repo = make_repo(tmp_path / "repo")
        project = self.client.post("/api/projects", json={"path": str(self.repo)}).json()
        self.pid = project["id"]

    def settings(self, **values: object) -> dict:
        current = self.client.get(f"/api/projects/{self.pid}/settings").json()
        return self.client.patch(
            f"/api/projects/{self.pid}/settings",
            json={"version": current["version"], "settings": values},
        )

    def run_all(self) -> None:
        SchedulerService(self.orchestrator).run_until_idle()


def configured(tmp_path: Path) -> Api:
    api = Api(tmp_path)
    response = api.settings(
        test_command_id="python-unittest", isolation="none", trusted_local_code=True
    )
    assert response.status_code == 200, response.text
    return api


def test_template_download_preview_and_import(tmp_path: Path) -> None:
    api = configured(tmp_path)
    template = api.client.get("/api/templates/aufgaben-vorlage.md")
    assert template.status_code == 200
    assert "attachment" in template.headers["content-disposition"]
    preview = api.client.post(
        f"/api/projects/{api.pid}/tasks/import/preview",
        json={"format": "markdown", "content": template.text},
    ).json()
    assert preview["can_import"] and preview["create_count"] == 3
    assert api.client.get(f"/api/projects/{api.pid}/tasks").json()["tasks"] == []  # dry run
    created = api.client.post(
        f"/api/projects/{api.pid}/tasks/import",
        json={"format": "markdown", "content": template.text},
    )
    assert created.status_code == 201 and created.json()["created"] == ["T1", "T2", "T3"]
    cards = api.client.get(f"/api/projects/{api.pid}/board").json()["cards"]
    assert [(c["key"], c["column"], c["stage"]) for c in cards] == [
        ("T1", "ready", "bereit"),
        ("T2", "planned", "wartet auf T1"),
        ("T3", "planned", "wartet auf T2"),
    ]
    again = api.client.post(
        f"/api/projects/{api.pid}/tasks/import",
        json={"format": "markdown", "content": template.text},
    )
    assert again.status_code == 422 and "schon vorhanden" in again.json()["detail"]
    bad = api.client.post(
        f"/api/projects/{api.pid}/tasks/import",
        json={"format": "json", "content": '[{"title": "x", "dependson": []}]'},
    )
    assert bad.status_code == 422
    assert "unbekannte Schlüssel 'dependson'" in bad.json()["detail"]
    assert len(api.client.get(f"/api/projects/{api.pid}/tasks").json()["tasks"]) == 3
    assert api.client.get("/api/templates/../secret").status_code == 404


def test_overview_timeline_and_report_speak_plain_german(tmp_path: Path) -> None:
    api = configured(tmp_path)
    for title, deps in (("A", []), ("B", ["T1"])):
        api.client.post(
            f"/api/projects/{api.pid}/tasks",
            json={
                "title": title,
                "description": "[mock-review:changes=1]" if title == "A" else "b",
                "acceptance": "ok",
                "depends_on": deps,
            },
        )
    run = api.client.post(f"/api/projects/{api.pid}/runs", json={}).json()
    overview = api.client.get(f"/api/projects/{api.pid}/overview").json()
    assert overview["run"]["state_label"] == "läuft"
    assert [lane["role"] for lane in overview["lanes"]] == [
        "orchestrator",
        "worker",
        "reviewer",
        "planner",
    ]
    assert "ohne KI" in overview["lanes"][0]["who"]
    api.run_all()
    events = api.client.get(f"/api/projects/{api.pid}/timeline?run_id={run['id']}").json()
    titles = [e["title"] for e in events["events"]]
    assert "Mock-Worker setzt T1 um" in titles
    assert any(t.startswith("Mock-Reviewer hat in T1 1 Problem(e) gefunden") for t in titles)
    assert any(t.startswith("Korrekturrunde 1 von 2 für T1 beginnt") for t in titles)
    assert any("in den Integrationsstand übernommen" in t for t in titles)
    started = next(e for e in events["events"] if e["type"] == "worker_started")
    assert started["phase"] == "started" and started["tone"] == "progress"
    report = api.client.get(f"/api/runs/{run['id']}/report").json()
    assert report["summary"][0].startswith("2 von 2 bearbeiteten Aufgaben erledigt")
    assert report["git"]["status"] == "ready"
    markdown = api.client.get(f"/api/runs/{run['id']}/report?format=md").text
    assert "## Was ist passiert?" in markdown and "## Git-Stand" in markdown
    overview = api.client.get(f"/api/projects/{api.pid}/overview").json()
    decision = [i for i in overview["attention"] if i["severity"] == "decision"]
    assert decision and decision[0]["actions"][0]["action"] == "run:finalize"


def test_attention_lists_only_user_decisions_and_answers_flow(tmp_path: Path) -> None:
    api = configured(tmp_path)
    assert api.client.get(f"/api/projects/{api.pid}/attention").json()["items"] == []
    api.client.post(
        f"/api/projects/{api.pid}/tasks",
        json={"title": "Frage", "description": "x [mock-question]", "acceptance": "ok"},
    )
    api.client.post(
        f"/api/projects/{api.pid}/tasks",
        json={"title": "Danach", "description": "y", "acceptance": "ok", "depends_on": ["T1"]},
    )
    api.client.post(f"/api/projects/{api.pid}/runs", json={})
    api.run_all()
    items = api.client.get(f"/api/projects/{api.pid}/attention").json()["items"]
    question = next(i for i in items if i["id"].endswith("-question"))
    assert "Deutsch oder Englisch" in question["reason"]
    assert "T2" in question["consequence"]
    answered = api.client.post(f"/api/tasks/{question['task_id']}/answer", json={"text": "Deutsch"})
    assert answered.status_code == 200
    api.client.post(f"/api/projects/{api.pid}/runs", json={})
    api.run_all()
    tasks = api.client.get(f"/api/projects/{api.pid}/tasks").json()["tasks"]
    assert [t["status"] for t in tasks] == ["completed", "completed"]
    assert "Deutsch" in api.worker.requests[-2].user_notes[0]


def test_messages_explain_how_they_are_delivered(tmp_path: Path) -> None:
    api = configured(tmp_path)
    task = api.client.post(
        f"/api/projects/{api.pid}/tasks", json={"title": "A", "acceptance": "ok"}
    ).json()
    queued = api.client.post(f"/api/tasks/{task['id']}/messages", json={"text": "Bitte kurz"})
    assert queued.status_code == 201 and queued.json()["delivery"] == "next"
    api.client.post(f"/api/projects/{api.pid}/runs", json={})
    api.run_all()
    late = api.client.post(f"/api/tasks/{task['id']}/messages", json={"text": "zu spät"})
    assert late.status_code == 409 and "abgeschlossen" in late.json()["detail"]
    messages = api.client.get(f"/api/tasks/{task['id']}/messages").json()["messages"]
    assert [m["status"] for m in messages] == ["delivered_with_call"]


def test_board_moves_are_limited_to_safe_transitions(tmp_path: Path) -> None:
    api = configured(tmp_path)
    task = api.client.post(f"/api/projects/{api.pid}/tasks", json={"title": "A"}).json()
    moved = api.client.post(f"/api/tasks/{task['id']}/move", json={"column": "planned"})
    assert moved.status_code == 200
    assert moved.json()["tasks"][0]["locked"] is True
    back = api.client.post(f"/api/tasks/{task['id']}/move", json={"column": "ready"})
    assert back.json()["tasks"][0]["locked"] is False
    api.client.post(f"/api/projects/{api.pid}/runs", json={})
    api.run_all()
    refused = api.client.post(f"/api/tasks/{task['id']}/move", json={"column": "ready"})
    assert refused.status_code == 409 and "nicht möglich" in refused.json()["detail"]


def test_agent_sessions_list_and_output(tmp_path: Path) -> None:
    api = configured(tmp_path)
    api.client.post(f"/api/projects/{api.pid}/tasks", json={"title": "A", "acceptance": "ok"})
    api.client.post(f"/api/projects/{api.pid}/runs", json={})
    api.run_all()
    calls = api.client.get(f"/api/projects/{api.pid}/agent-calls").json()["calls"]
    assert {c["role"] for c in calls} == {"worker", "reviewer"}
    worker = next(c for c in calls if c["role"] == "worker")
    # Mock agents write no stream; the answer says so instead of pretending.
    output = api.client.get(f"/api/agent-calls/{worker['id']}/output").json()
    assert output["available"] is False and output["finished"] is True
    stream = Path(api.orchestrator.store.get_agent_call(worker["id"]).stream_path)
    stream.parent.mkdir(parents=True, exist_ok=True)
    stream.write_text(
        json.dumps(
            {
                "type": "assistant",
                "message": {"content": [{"type": "text", "text": "Arbeite an A"}]},
            }
        )
        + "\n",
        encoding="utf-8",
    )
    output = api.client.get(f"/api/agent-calls/{worker['id']}/output").json()
    assert output["entries"] == [{"kind": "text", "text": "Arbeite an A", "detail": ""}]
    more = api.client.get(f"/api/agent-calls/{worker['id']}/output?after={output['offset']}")
    assert more.json()["entries"] == []
    log = api.client.get(f"/api/agent-calls/{worker['id']}/log")
    assert log.status_code == 200 and "attachment" in log.headers["content-disposition"]


def test_plan_from_requirements_to_tasks(tmp_path: Path) -> None:
    api = configured(tmp_path)
    plan = api.client.post(
        f"/api/projects/{api.pid}/plans",
        json={"request": "Kontakte anlegen\nKontakte speichern\nKontakte auflisten"},
    )
    assert plan.status_code == 201, plan.text
    plan_id = plan.json()["id"]
    for _ in range(100):
        current = api.client.get(f"/api/plans/{plan_id}").json()
        if current["status"] != "running":
            break
        __import__("time").sleep(0.05)
    assert current["status"] == "ready"
    tasks = current["result"]["tasks"]
    preview = api.client.post(f"/api/plans/{plan_id}/preview", json={"tasks": tasks}).json()
    assert preview["can_import"]
    applied = api.client.post(f"/api/plans/{plan_id}/apply", json={"tasks": tasks}).json()
    assert applied["created"] == ["T1", "T2", "T3"]
    assert api.client.post(f"/api/plans/{plan_id}/apply", json={}).status_code == 409
    too_short = api.client.post(f"/api/projects/{api.pid}/plans", json={"request": "kurz"})
    assert too_short.status_code == 422


def test_git_overview_finalize_and_cleanup(tmp_path: Path) -> None:
    api = configured(tmp_path)
    api.client.post(f"/api/projects/{api.pid}/tasks", json={"title": "A", "acceptance": "ok"})
    run = api.client.post(f"/api/projects/{api.pid}/runs", json={}).json()
    api.run_all()
    overview = api.client.get(f"/api/projects/{api.pid}/git").json()
    assert overview["base_branch"] == "main"
    state = overview["runs"][0]
    assert state["status"] == "ready" and state["integrated_tasks"] == ["T1"]
    unconfirmed = api.client.post(f"/api/runs/{run['id']}/finalize", json={})
    assert unconfirmed.status_code == 422
    done = api.client.post(f"/api/runs/{run['id']}/finalize", json={"confirm": True})
    assert done.status_code == 200, done.text
    assert git(api.repo, "rev-parse", "main") == done.json()["to_sha"]
    branches = api.client.get(f"/api/projects/{api.pid}/git").json()["branches"]
    cleanable = [b["branch"] for b in branches if b["cleanable"]]
    assert len(cleanable) == 2  # the task branch and the now merged integration branch
    result = api.client.post(
        f"/api/projects/{api.pid}/git/cleanup", json={"branches": cleanable, "confirm": True}
    ).json()
    assert all(r["deleted"] for r in result["results"])
    assert git(api.repo, "branch", "--list", "aido/*") == ""
    report = api.client.get(f"/api/runs/{run['id']}/report").json()
    assert report["finalizations"][0]["status"] == "done"


def test_settings_errors_are_explained(tmp_path: Path) -> None:
    api = Api(tmp_path)
    bad = api.settings(worker_harness="claude-code", worker_effort="minimal")
    assert bad.status_code == 422
    body = bad.json()
    assert "wird von Claude Code nicht unterstützt" in body["detail"]
    too_many = api.settings(max_correction_rounds=7)
    assert too_many.json()["errors"][0]["label"] == "Max. Korrekturrunden"
    assert "höchstens 3" in too_many.json()["errors"][0]["message"]


def test_sandbox_status_and_isolated_run(tmp_path: Path) -> None:
    api = Api(tmp_path, sandbox_ok=True)
    api.settings(test_command_id="python-unittest")  # isolation defaults to the sandbox
    status = api.client.get("/api/sandbox").json()
    assert status["available"] and status["latest"] is None
    verified = api.client.post("/api/sandbox/verify").json()
    assert verified["ok"] is True
    api.client.post(f"/api/projects/{api.pid}/tasks", json={"title": "A", "acceptance": "ok"})
    started = api.client.post(f"/api/projects/{api.pid}/runs", json={})
    assert started.status_code == 201, started.text
    api.run_all()
    assert api.client.get(f"/api/projects/{api.pid}/tasks").json()["tasks"][0]["status"] == (
        "completed"
    )


def test_quota_power_profiles_and_catalog(tmp_path: Path) -> None:
    api = Api(tmp_path)
    quota = api.client.get("/api/quota").json()
    assert quota["codex-cli"]["available"] is False
    assert "ohne Modellaufruf" in quota["codex-cli"]["note"]
    assert quota["codex-cli"]["threshold"] == 90 and quota["codex-cli"]["pause"] is None
    assert "power" in api.client.get("/api/power").url.path
    profiles = api.client.get("/api/profiles").json()["profiles"]
    assert set(profiles) == {"automatisch", "sparsam", "ausgewogen", "gruendlich"}
    assert api.client.get("/api/catalog").json()["harnesses"] == []
    refused = api.client.post(
        "/api/catalog/check", json={"harness": "claude-code", "model": "sonnet"}
    )
    assert refused.status_code == 409


def test_new_mutating_routes_reject_cross_site_requests(tmp_path: Path) -> None:
    api = configured(tmp_path)
    evil = {"Origin": "http://evil.example"}
    for path in (
        f"/api/projects/{api.pid}/plans",
        "/api/sandbox/verify",
        f"/api/projects/{api.pid}/git/cleanup",
        "/api/catalog/check",
    ):
        assert api.client.post(path, json={}, headers=evil).status_code == 403
