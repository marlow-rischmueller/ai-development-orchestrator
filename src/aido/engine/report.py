"""Run reports built only from AIDO's own records (no model calls).

The report starts with a short "Was ist passiert?" summary that can be read
without any logs, followed by the tasks with their changes, tests, reviews and
correction rounds, the Git state (task, integration and target branch),
problems and how they were resolved, what the user can do next, the token
numbers the CLIs reported, and a technical appendix with every event.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from aido.agents.process import redact
from aido.agents.transcript import token_totals
from aido.engine.metrics import efficiency, efficiency_lines
from aido.engine.narrative import (
    STATE_LABELS,
    TASK_LABELS,
    describe,
    harness,
    local_time,
    reason_de,
)
from aido.storage.engine import EngineStore

BERLIN = ZoneInfo("Europe/Berlin")


def _fmt(value: datetime | None) -> str:
    if value is None:
        return "-"
    return f"{value.isoformat()} ({value.astimezone(BERLIN).strftime('%Y-%m-%d %H:%M %Z')})"


def _usage_sum(calls: list[Any]) -> dict[str, int]:
    """Totals with the cached part split out: input_tokens + cached = whole input."""
    total = {"input_tokens": 0, "output_tokens": 0, "cached_input_tokens": 0, "reported": 0}
    for call in calls:
        numbers = token_totals(call.usage)
        if numbers is None:
            continue
        total["reported"] += 1
        total["input_tokens"] += numbers["input"] - numbers["cached"]
        total["cached_input_tokens"] += numbers["cached"]
        total["output_tokens"] += numbers["output"]
    return total


def build_report(
    store: EngineStore, run_id: str, git_state: dict[str, Any] | None = None
) -> dict[str, Any]:
    run = store.get_run(run_id)
    tasks = store.list_tasks(run.project_id)
    keys = {t.id: t.key for t in tasks}
    titles = {t.id: t.title for t in tasks}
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
        task_calls = [c for c in calls if c.task_id == task.id]
        task_events = [e for e in events if e.task_id == task.id]
        summaries = [
            str(e.payload.get("summary") or "") for e in task_events if e.type == "worker_finished"
        ]
        files: list[str] = []
        for event in task_events:
            if event.type == "commit_recorded":
                for name in event.payload.get("files") or []:
                    if name not in files:
                        files.append(name)
        durations = [c.duration_seconds for c in task_calls if c.duration_seconds]
        task_entries.append(
            {
                "key": task.key,
                "title": task.title,
                "status": task.status.value,
                "status_label": TASK_LABELS.get(task.status.value, task.status.value),
                "depends_on": [keys.get(d, d) for d in task.depends_on],
                "branch": task.branch,
                "base_sha": task.base_sha,
                "head_sha": task.head_sha,
                "integrated_sha": task.integrated_sha,
                "correction_rounds": task.correction_rounds,
                "status_reason": task.status_reason,
                "reason_de": reason_de(task.status_reason),
                "worker_summary": redact(summaries[-1]) if summaries else "",
                "files": files[:100],
                "agent_seconds": round(sum(durations), 1),
                "usage": _usage_sum(task_calls),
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
                        "observed_model": r.observed_model or "nicht gemeldet",
                        "session_id": r.session_id,
                        "sha": r.reviewed_sha,
                        "verdict": r.verdict.value,
                        "independence": r.independence,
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
        {
            "key": t.key,
            "title": t.title,
            "status": t.status.value,
            "reason": t.status_reason,
            "reason_de": reason_de(t.status_reason),
        }
        for t in tasks
        if t.status.value not in ("completed", "cancelled")
    ]
    duration = ((run.finished_at or run.updated_at) - run.started_at).total_seconds()
    timeline = []
    for event in events:
        text = describe(event, keys.get(event.task_id or ""), titles.get(event.task_id or "", ""))
        timeline.append(
            {
                "at": event.observed_at.isoformat() if event.observed_at else None,
                "type": event.type,
                "title": text["title"],
                "tone": text["tone"],
            }
        )
    problems = []
    for event in events:
        if event.type in (
            "technical_retry",
            "task_blocked",
            "corrections_exhausted",
            "worker_question",
            "waiting_limit",
            "needs_user",
            "call_interrupted",
            "tests_failed",
            "finalize_failed",
        ):
            text = describe(event, keys.get(event.task_id or ""), titles.get(event.task_id or ""))
            problems.append(
                {
                    "at": event.observed_at.isoformat() if event.observed_at else None,
                    "type": event.type,
                    "text": text["title"],
                }
            )
    usage = _usage_sum(calls)
    completed = [t for t in task_entries if t["status"] in ("completed", "integrated")]
    blocked = [t for t in task_entries if t["status"] == "blocked"]
    rounds = sum(t["correction_rounds"] for t in task_entries)
    summary = [
        f"{len(completed)} von {len(task_entries)} bearbeiteten Aufgaben erledigt"
        + (f", {len(blocked)} blockiert" if blocked else "")
        + f"; {rounds} Korrekturrunde(n) insgesamt.",
        f"Run {STATE_LABELS.get(run.state.value, run.state.value)}: "
        f"{reason_de(run.state_reason) or '-'}.",
        f"Dauer {round(duration / 60, 1)} Minuten ({local_time(run.started_at, True)} – "
        f"{local_time(run.finished_at or run.updated_at, True)}).",
    ]
    if git_state:
        summary.append(f"Git: {git_state.get('label', '')}.")
    else:
        summary.append(
            f"Geprüfte Änderungen liegen in {run.integration_branch}; {run.base_branch} wurde "
            "von AIDO nicht verändert."
        )
    if usage["reported"]:
        summary.append(
            f"Verbrauch laut CLIs: {usage['input_tokens'] + usage['cached_input_tokens']:,} "
            f"Eingabe-Tokens (davon {usage['cached_input_tokens']:,} aus dem Cache), "
            f"{usage['output_tokens']:,} Ausgabe-Tokens in {len(calls)} Agentenaufrufen.".replace(
                ",", "."
            )
        )
    else:
        summary.append("Tokenverbrauch: nicht verfügbar (keine Angaben der CLIs).")
    next_steps = []
    for item in remaining:
        if item["status"] == "blocked":
            next_steps.append(
                f"{item['key']} „{item['title']}“ prüfen: {item['reason_de'] or 'blockiert'}"
            )
    if git_state and git_state.get("status") == "ready":
        next_steps.append(
            f"Geprüfte Änderungen in {run.base_branch} übernehmen (Git-Ansicht oder "
            "'Meine Aufmerksamkeit erforderlich')."
        )
    queued = [i for i in remaining if i["status"] == "queued"]
    if queued:
        next_steps.append(
            "Offene Aufgaben: " + ", ".join(i["key"] for i in queued) + " – neuen Run starten."
        )
    if not next_steps:
        next_steps.append("Nichts zu tun.")
    return {
        "run_id": run.id,
        "project_id": run.project_id,
        "state": run.state.value,
        "state_reason": run.state_reason,
        "started_at": run.started_at.isoformat(),
        "finished_at": run.finished_at.isoformat() if run.finished_at else None,
        "duration_minutes": round(duration / 60, 1),
        "agent_mode": run.settings.agent_mode,
        "isolation": run.settings.isolation,
        "review_profile": run.settings.review_profile,
        "settings_version": run.settings_version,
        "worker": {
            "harness": run.settings.worker_harness,
            "model": run.settings.worker_model,
            "effort": run.settings.worker_effort,
        },
        "reviewer": {
            "harness": run.settings.reviewer_harness,
            "model": run.settings.reviewer_model,
            "effort": run.settings.reviewer_effort,
        },
        "max_correction_rounds": run.settings.max_correction_rounds,
        "base_branch": run.base_branch,
        "base_sha": run.base_sha,
        "integration_branch": run.integration_branch,
        "integration_sha": run.integration_sha,
        "git": git_state,
        "finalizations": store.finalizations(run_id),
        "summary": summary,
        "efficiency": efficiency(store, [run]),
        "next_steps": next_steps,
        "problems": problems,
        "timeline": timeline,
        "usage": usage,
        "counts": {
            "worker_calls": sum(1 for c in calls if c.role == "worker"),
            "review_calls": sum(1 for c in calls if c.role != "worker"),
            "test_runs": len(tests),
            "correction_rounds": rounds,
            "tasks_completed": run.tasks_completed,
        },
        "cost_note": "nur Abonnement-Anmeldungen; keine API-Kosten. Tokenzahlen wie von den CLIs "
        "gemeldet; Restkontingent nur, wenn die CLI es meldet",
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
    worker, reviewer = report["worker"], report["reviewer"]
    lines = [
        f"# AIDO-Abschlussbericht – Run {report['run_id']}",
        "",
        "## Was ist passiert?",
        "",
        *[f"- {line}" for line in report["summary"]],
        "",
        "## Was Sie jetzt tun können",
        "",
        *[f"- {line}" for line in report["next_steps"]],
        "",
        "## Einstellungen dieses Runs",
        "",
        f"- Modus: {report['agent_mode']}, Sicherheitsstufe: "
        f"{'Sandbox' if report['isolation'] == 'sandbox' else 'ohne Isolation'}",
        f"- Worker: {harness(worker['harness'])} {worker['model']} / {worker['effort']}; "
        f"Reviewer: {harness(reviewer['harness'])} {reviewer['model']} / {reviewer['effort']}",
        f"- Höchstens {report['max_correction_rounds']} Korrekturrunden je Aufgabe "
        f"(Einstellungsstand v{report['settings_version']})",
        f"- Gestartet: {_fmt(datetime.fromisoformat(report['started_at']))}",
        "- Beendet: "
        + (
            _fmt(datetime.fromisoformat(report["finished_at"]))
            if report["finished_at"]
            else "läuft noch"
        ),
        "",
        "## Aufgaben",
    ]
    for task in report["tasks"]:
        deps = ", ".join(task["depends_on"]) or "keine"
        lines += [
            "",
            f"### {task['key']}: {task['title']} - {task['status']} ({task['status_label']})",
            "",
            f"- Abhängig von: {deps}",
            f"- Korrekturrunden: {task['correction_rounds']}",
            f"- Branch: `{task['branch']}`; Basis `{task['base_sha']}` → `{task['head_sha']}`",
            f"- Integriert als: `{task['integrated_sha'] or '-'}`",
        ]
        if task["reason_de"]:
            lines.append(f"- Hinweis: {task['reason_de']}")
        if task["worker_summary"]:
            lines.append(f"- Was der Worker gemacht hat: {task['worker_summary'][:600]}")
        if task["files"]:
            lines.append("- Geänderte Dateien: " + ", ".join(f"`{f}`" for f in task["files"][:30]))
        if task["usage"]["reported"]:
            used = task["usage"]
            lines.append(
                f"- Verbrauch: {used['input_tokens'] + used['cached_input_tokens']}"
                f" Eingabe-, {task['usage']['output_tokens']} Ausgabe-Tokens; Agentenzeit "
                f"{task['agent_seconds']} s"
            )
        for rev in task["revisions"]:
            lines.append(f"- Versuch {rev['attempt']} ({rev['kind']}): `{rev['head_sha']}`")
        for test in task["tests"]:
            lines.append(
                f"- Test `{test['command_id']}` auf `{test['sha'][:12]}`: {test['status']} "
                f"(Exit {test['exit_code']}) - Log `{test['log_path']}`"
            )
        for review in task["reviews"]:
            independence = (
                "gleicher Anbieter, eigene Sitzung"
                if review["independence"] == "same-provider"
                else "anderer Anbieter"
            )
            lines.append(
                f"- Review von {harness(review['reviewer'])} ({review['requested_model']}, "
                f"gemeldet: {review['observed_model']}; {independence}) auf "
                f"`{review['sha'][:12]}`: **{review['verdict']}** - {review['summary'][:400]}"
            )
            for finding in review["findings"]:
                where = finding["file"] + (f":{finding['line']}" if finding["line"] else "")
                lines.append(f"  - [{finding['severity']}] {where} {finding['title']}")
    if report["open_tasks"]:
        lines += ["", "## Nicht erledigt", ""]
        for task in report["open_tasks"]:
            label = TASK_LABELS.get(task["status"], task["status"])
            lines.append(f"- {task['key']} {task['title']}: {label} {task['reason_de'] or ''}")
    lines += ["", "## Git-Stand", ""]
    git = report.get("git") or {}
    lines += [
        f"- Basis: `{report['base_branch']}` – zu Beginn `{report['base_sha']}`"
        + (f", jetzt `{git.get('base_head')}`" if git.get("base_head") else ""),
        f"- Integration: `{report['integration_branch']}` @ `{report['integration_sha']}`",
    ]
    if git:
        lines.append(f"- Status: {git.get('label')}")
    for item in report["finalizations"]:
        lines.append(
            f"- Übernahme in `{item['target_branch']}`: {item['status']} – {item['detail']}"
        )
    if not report["finalizations"]:
        lines.append(f"- `{report['base_branch']}` wurde nicht verändert.")
    if report["problems"]:
        lines += ["", "## Probleme und wie sie gelöst wurden", ""]
        lines += [f"- {local_time(p['at'], True)}: {p['text']}" for p in report["problems"]]
    usage = report["usage"]
    lines += ["", "## Verbrauch", ""]
    if usage["reported"]:
        lines += [
            f"- Eingabe-Tokens: {usage['input_tokens'] + usage['cached_input_tokens']} "
            f"(davon aus Cache: {usage['cached_input_tokens']})",
            f"- Ausgabe-Tokens: {usage['output_tokens']}",
            f"- Agentenaufrufe: {report['counts']['worker_calls']} Worker, "
            f"{report['counts']['review_calls']} Review, {report['counts']['test_runs']} Testläufe",
        ]
    else:
        lines.append("- nicht verfügbar (keine Angaben der CLIs)")
    lines.append(f"- Hinweis: {report['cost_note']}")
    if report.get("efficiency"):
        lines += ["", "## Effizienz", "", *efficiency_lines(report["efficiency"])]
    checkpoint = report.get("checkpoint") or {}
    lines += [
        "",
        "## Technischer Anhang",
        "",
        f"- Letzter Prüfpunkt: {checkpoint.get('next_action', '-')}",
        "",
    ]
    lines += [f"- {e['at']} `{e['type']}` {e['message']}" for e in report["events"]]
    return "\n".join(lines) + "\n"


def write_report(
    store: EngineStore, run_id: str, reports_dir: Path, git_state: dict[str, Any] | None = None
) -> Path:
    report = build_report(store, run_id, git_state)
    target = reports_dir / run_id
    target.mkdir(parents=True, exist_ok=True)
    (target / "run-report.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False, default=str), encoding="utf-8"
    )
    path = target / "run-report.md"
    path.write_text(render_markdown(report), encoding="utf-8")
    return path
