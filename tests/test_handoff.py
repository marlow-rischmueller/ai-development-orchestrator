"""Day/night reports and the project handoff: readable, no secrets, no personal paths."""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from aido.engine import backlog, handoff
from aido.engine.handoff import Scrubber, period_bounds

from engine_helpers import make_env

BERLIN_SUMMER = datetime(2026, 7, 1, 6, 0, tzinfo=UTC)  # 08:00 Berlin


def test_period_presets() -> None:
    now = datetime(2026, 10, 26, 7, 30, tzinfo=UTC)  # 08:30 Berlin (CET)
    since, until, label = period_bounds("night", now)
    assert since == datetime(2026, 10, 25, 17, 0, tzinfo=UTC)  # 18:00 Berlin
    assert until == datetime(2026, 10, 26, 7, 0, tzinfo=UTC)  # 08:00 Berlin
    assert label.startswith("Nacht 25.10.")
    evening = datetime(2026, 10, 26, 20, 0, tzinfo=UTC)  # 21:00 Berlin: tonight so far
    since, until, _ = period_bounds("night", evening)
    assert since == datetime(2026, 10, 26, 17, 0, tzinfo=UTC) and until == evening
    since, until, _ = period_bounds("today", now)
    assert since == datetime(2026, 10, 25, 23, 0, tzinfo=UTC)
    assert period_bounds("7d", now)[0] == now - timedelta(days=7)


def test_scrubber_removes_tokens_home_and_project_paths(tmp_path: Path) -> None:
    scrub = Scrubber(str(tmp_path / "proj"))
    home = str(Path.home())
    text = scrub(
        f"{tmp_path / 'proj' / 'a.py'} {home}\\secret.txt ghp_abcdefghijklmnopqrstuvwxyz0123456789 "
        "sk-ant-abcdefghijklmnopqrstuvwx"
    )
    assert "<Projekt>" in text and home not in text and "~" in text
    assert "ghp_abcdefghij" not in text and "sk-ant-abcdef" not in text
    more = scrub(
        "DATABASE_PASSWORD=synthetic-password-123 api_key: 'abc def' "
        "postgres://admin:hunter2@db.local/x C:\\Users\\someone\\notes.txt /home/bob/x"
    )
    for leaked in ("synthetic-password-123", "abc def", "hunter2", "someone", "bob"):
        assert leaked not in more, more
    assert "DATABASE_PASSWORD=[ENTFERNT]" in more and "postgres://[ENTFERNT]@db.local" in more
    as_json = scrub('{"password": "synthetic-password-123", "api_key": "k-123", "name": "ok"}')
    assert "synthetic-password-123" not in as_json and "k-123" not in as_json
    assert '"name": "ok"' in as_json and '"password": [ENTFERNT]' in as_json


def done_env(tmp_path: Path):  # noqa: ANN201
    env = make_env(tmp_path)
    env.store.create_task(
        env.project_id,
        title="A",
        description="[mock-review:changes=1] in " + str(env.repo),
        acceptance="- liefert 1",
    )
    env.store.create_task(env.project_id, title="B", description="b", acceptance="- liefert 2")
    env.store.create_task(env.project_id, title="C", description="c", acceptance="- liefert 3")
    run = env.orchestrator.start_run(env.project_id)
    env.run_all()
    env.store.create_task(env.project_id, title="D offen", description="d", acceptance="- x")
    return env, run


def test_period_report_lists_done_work_interruptions_and_next_steps(tmp_path: Path) -> None:
    env, run = done_env(tmp_path)
    since = env.clock.now - timedelta(days=1)
    until = datetime.now(UTC) + timedelta(minutes=1)
    report = handoff.period_report(env.orchestrator, env.project_id, since, until, "Test")
    assert [t["key"] for t in report["done"]] == ["T1", "T2", "T3"]
    t1 = report["done"][0]
    assert t1["corrections"] == 1 and "python-unittest" in t1["tests"]
    assert report["efficiency"]["completed"] == 3
    assert "Nicht alles erledigt" in report["status"]  # D is still open: no false "all done"
    text = handoff.render_period(report)
    assert "## Erledigt" in text and "T1: A" in text and "## Effizienz" in text
    assert str(env.repo) not in text


def test_handoff_is_portable_and_its_tasks_import_safely(tmp_path: Path) -> None:
    env, run = done_env(tmp_path)
    data = handoff.export_project(env.orchestrator, env.project_id)
    raw = json.dumps(data)
    assert str(env.repo) not in raw and str(env.repo).replace("\\", "/") not in raw
    assert data["format"] == "aido-handoff" and len(data["tasks"]) == 4
    t1 = next(t for t in data["tasks"] if t["ref"] == "T1")
    assert t1["evidence"]["tests"]["python-unittest"]["status"] == "passed"
    assert t1["evidence"]["reviews"][-1]["verdict"] == "approved"
    text = handoff.render_handoff(data)
    assert "## Was die Übergabe kann" in text and "## Aufgaben" in text
    block = re.search(r"```json\n(.*?)\n```", text, re.S)
    assert block is not None
    items, issues = backlog.parse_json(block.group(1))
    download = handoff.import_payload(data)
    assert backlog.parse_json(json.dumps(download))[1] == []  # the import file is importable
    # Importing into the same project creates nothing new: existing tasks are never overwritten.
    again = backlog.preview(items, issues, env.store.list_tasks(env.project_id))
    assert again["create_count"] == 0
    # Into a fresh project only the open task arrives.
    other = make_env(tmp_path / "other")
    fresh = backlog.preview(items, issues, other.store.list_tasks(other.project_id))
    assert [t["title"] for t in fresh["tasks"]] == ["D offen"] and fresh["can_import"]


@pytest.mark.loopback
def test_api_downloads(tmp_path: Path) -> None:
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from aido.web.engine_api import engine_router

    env, _run = done_env(tmp_path)
    app = FastAPI()
    app.include_router(engine_router(env.orchestrator, None))
    client = TestClient(app)
    md = client.get(f"/api/projects/{env.project_id}/reports/period?preset=7d&format=md")
    assert md.status_code == 200 and "attachment" in md.headers["content-disposition"]
    assert md.text.startswith("# AIDO-Bericht")
    js = client.get(f"/api/projects/{env.project_id}/handoff?format=json")
    assert js.status_code == 200 and js.json()["format"] == "aido-handoff"
    assert client.get("/api/projects/nope/handoff").status_code == 404
