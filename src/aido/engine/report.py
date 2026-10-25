"""Run reports built only from AIDO's own records (no model calls)."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from aido.agents.process import redact
from aido.storage.engine import EngineStore

BERLIN = ZoneInfo("Europe/Berlin")


def _fmt(value: datetime | None) -> str:
    if value is None:
        return "-"
    return f"{value.isoformat()} ({value.astimezone(BERLIN).strftime('%Y-%m-%d %H:%M %Z')})"


def build_report(store: EngineStore, run_id: str) -> dict[str, Any]:
    run = store.get_run(run_id)
    tasks = store.list_tasks(run.project_id)
    keys = {t.id: t.key for t in tasks}
    calls = store.list_agent_calls(run_id=run_id)
    reviews = store.reviews(run_id=run_id)
    tests = store.test_executions(run_id=run_id)
    events = store.events(run_id=run_id, limit=5000)
    touched = (
        {c.task_id for c in calls}
        | {t.task_id for t in tests}
        | {t.id for t in tasks if t.run_id == run_id}
    )
    task_entries = []
    for task in tasks:
        if task.id not in touched:
            continue
        task_entries.append(
            {
                "key": task.key,
                "title": task.title,
                "status": task.status.value,
                "depends_on": [keys.get(d, d) for d in task.depends_on],
                "branch": task.branch,
                "base_sha": task.base_sha,
                "head_sha": task.head_sha,
                "integrated_sha": task.integrated_sha,
                "correction_rounds": task.correction_rounds,
                "status_reason": task.status_reason,
                "revisions": [
                    {k: r[k] for k in ("attempt", "kind", "base_sha", "head_sha", "created_at")}
                    for r in store.list_revisions(task.id)
                    if r["run_id"] == run_id
                ],
                "tests": [
                    {
                        "sha": t.sha,
                        "command_id": t.command_id,
                        "status": t.status,
                        "exit_code": t.exit_code,
                        "finished_at": t.finished_at.isoformat(),
                        "log_path": t.log_path,
                    }
                    for t in tests
                    if t.task_id == task.id
                ],
                "reviews": [
                    {
                        "reviewer": r.harness,
                        "role": r.reviewer_role,
                        "requested_model": r.requested_model,
                        "observed_model": r.observed_model or "unknown (not reported by CLI)",
                        "session_id": r.session_id,
                        "sha": r.reviewed_sha,
                        "verdict": r.verdict.value,
                        "summary": redact(r.summary),
                        "findings": [f.model_dump() for f in r.findings],
                        "created_at": r.created_at.isoformat(),
                    }
                    for r in reviews
                    if r.task_id == task.id
                ],
            }
        )
    remaining = [
        {"key": t.key, "title": t.title, "status": t.status.value, "reason": t.status_reason}
        for t in tasks
        if t.status.value not in ("completed", "cancelled")
    ]
    duration = ((run.finished_at or run.updated_at) - run.started_at).total_seconds()
    return {
        "run_id": run.id,
        "project_id": run.project_id,
        "state": run.state.value,
        "state_reason": run.state_reason,
        "started_at": run.started_at.isoformat(),
        "finished_at": run.finished_at.isoformat() if run.finished_at else None,
        "duration_minutes": round(duration / 60, 1),
        "agent_mode": run.settings.agent_mode,
        "review_profile": run.settings.review_profile,
        "settings_version": run.settings_version,
        "worker": {"model": run.settings.worker_model, "effort": run.settings.worker_effort},
        "reviewer": {
            "model": run.settings.reviewer_model,
            "effort": run.settings.reviewer_effort,
        },
        "max_correction_rounds": run.settings.max_correction_rounds,
        "base_branch": run.base_branch,
        "base_sha": run.base_sha,
        "integration_branch": run.integration_branch,
        "integration_sha": run.integration_sha,
        "counts": {
            "worker_calls": sum(1 for c in calls if c.role == "worker"),
            "review_calls": sum(1 for c in calls if c.role != "worker"),
            "test_runs": len(tests),
            "correction_rounds": sum(t["correction_rounds"] for t in task_entries),
            "tasks_completed": run.tasks_completed,
        },
        "cost_note": "subscription logins only; token usage and quota are not measured",
        "limit_events": [
            {"at": e.observed_at.isoformat() if e.observed_at else None, "message": e.message}
            for e in events
            if e.type in ("waiting_limit", "needs_user", "waiting_window")
        ],
        "tasks": task_entries,
        "open_tasks": remaining,
        "events": [
            {
                "at": e.observed_at.isoformat() if e.observed_at else None,
                "type": e.type,
                "message": redact(e.message),
            }
            for e in events
        ],
        "checkpoint": store.latest_checkpoint(run_id),
    }


def render_markdown(report: dict[str, Any]) -> str:
    lines = [
        f"# AIDO run report {report['run_id']}",
        "",
        f"- State: **{report['state']}** - {report['state_reason'] or ''}",
        f"- Started: {_fmt(datetime.fromisoformat(report['started_at']))}",
        f"- Finished: {_fmt(datetime.fromisoformat(report['finished_at'])) if report['finished_at'] else 'still open'}",  # noqa: E501
        f"- Duration: {report['duration_minutes']} min",
        f"- Mode: {report['agent_mode']}, review profile {report['review_profile']} "
        f"(settings v{report['settings_version']}), max correction rounds "
        f"{report['max_correction_rounds']}",
        f"- Worker: {report['worker']['model']} / {report['worker']['effort']}; reviewer: "
        f"{report['reviewer']['model']} / {report['reviewer']['effort']}",
        f"- Base: `{report['base_branch']}` @ `{report['base_sha']}` (unchanged by AIDO)",
        f"- Integration: `{report['integration_branch']}` @ `{report['integration_sha']}`",
        f"- Calls: {report['counts']['worker_calls']} worker, {report['counts']['review_calls']}"
        f" review, {report['counts']['test_runs']} test runs, "
        f"{report['counts']['correction_rounds']} correction rounds",
        f"- Cost: {report['cost_note']}",
        "",
        "## Tasks",
    ]
    for task in report["tasks"]:
        deps = ", ".join(task["depends_on"]) or "none"
        lines += [
            "",
            f"### {task['key']}: {task['title']} - {task['status']}",
            "",
            f"- Depends on: {deps}",
            f"- Branch: `{task['branch']}`; base `{task['base_sha']}` -> head `{task['head_sha']}`",
            f"- Integrated: `{task['integrated_sha'] or '-'}`",
            f"- Correction rounds: {task['correction_rounds']}",
        ]
        if task["status_reason"]:
            lines.append(f"- Note: {task['status_reason']}")
        for rev in task["revisions"]:
            lines.append(f"- Attempt {rev['attempt']} ({rev['kind']}): `{rev['head_sha']}`")
        for test in task["tests"]:
            lines.append(
                f"- Test `{test['command_id']}` on `{test['sha'][:12]}`: {test['status']} "
                f"(exit {test['exit_code']}) - log `{test['log_path']}`"
            )
        for review in task["reviews"]:
            lines.append(
                f"- Review by {review['reviewer']} ({review['requested_model']}, observed "
                f"{review['observed_model']}) on `{review['sha'][:12]}`: **{review['verdict']}**"
                f" - {review['summary'][:300]}"
            )
            for finding in review["findings"]:
                where = finding["file"] + (f":{finding['line']}" if finding["line"] else "")
                lines.append(f"  - [{finding['severity']}] {where} {finding['title']}")
    if report["open_tasks"]:
        lines += ["", "## Not completed", ""]
        for task in report["open_tasks"]:
            lines.append(
                f"- {task['key']} {task['title']}: {task['status']} {task['reason'] or ''}"
            )
    if report["limit_events"]:
        lines += ["", "## Limits and pauses", ""]
        lines += [f"- {e['at']}: {e['message']}" for e in report["limit_events"]]
    checkpoint = report.get("checkpoint") or {}
    lines += [
        "",
        "## Next step",
        "",
        f"- {checkpoint.get('next_action', '-')}",
        "",
        "## Events",
        "",
    ]
    lines += [f"- {e['at']} `{e['type']}` {e['message']}" for e in report["events"]]
    return "\n".join(lines) + "\n"


def write_report(store: EngineStore, run_id: str, reports_dir: Path) -> Path:
    report = build_report(store, run_id)
    target = reports_dir / run_id
    target.mkdir(parents=True, exist_ok=True)
    (target / "run-report.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False, default=str), encoding="utf-8"
    )
    path = target / "run-report.md"
    path.write_text(render_markdown(report), encoding="utf-8")
    return path
