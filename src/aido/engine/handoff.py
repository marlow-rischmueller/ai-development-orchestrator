"""Readable day/night reports and a portable, privacy-friendly project handoff.

Both are built from AIDO's own records only (no model call) and are meant to be
read by people or pasted into a new Claude/Codex chat:

* **Period report** - what happened between two times: finished tasks and what
  changed, tests, reviews, corrections, interruptions and limits with reasons,
  Git and GitHub state, efficiency, open risks and next steps. No terminal logs.
* **Handoff** - the current project state in one Markdown file plus a JSON
  part: requirements/plans, tasks with dependencies and status, evidence per
  commit (tests, reviews, findings), Git state, relevant settings and open
  decisions. The JSON ``tasks`` section uses AIDO's import format, so a new
  AIDO instance can take the open tasks over through the normal import preview
  (which never overwrites existing tasks).

Privacy: no logs, no prompts, no CLI transcripts. Known secret patterns are
redacted, the user's home directory becomes ``~`` and the project folder
``<Projekt>``. Limits are stated in the document itself.
"""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any
from zoneinfo import ZoneInfo

from aido.agents.process import redact
from aido.engine.advisory import binding_reviews
from aido.engine.metrics import efficiency, efficiency_lines
from aido.engine.narrative import TASK_LABELS, describe, harness, local_time, reason_de
from aido.engine.quota import WINDOW_LABELS
from aido.models import DONE_TASK_STATUSES, Run, TaskStatus, Verdict

if TYPE_CHECKING:
    from aido.engine.scheduler import Orchestrator

BERLIN = ZoneInfo("Europe/Berlin")
_INTERRUPTIONS = {
    "waiting_limit",
    "waiting_window",
    "waiting_provider",
    "needs_user",
    "call_interrupted",
    "technical_retry",
    "task_blocked",
    "corrections_exhausted",
    "worker_question",
    "github_failed",
    "github_merge_failed",
    "run_stopped",
}


# NAME=value, NAME: value, "name": "value" (JSON/YAML) - the key stays, the value goes.
_ASSIGNED_SECRET = re.compile(
    r"(?i)([\"']?)\b([A-Z0-9_.-]*(?:PASSWORD|PASSWD|SECRET|TOKEN|API[_-]?KEY|PRIVATE[_-]?KEY|"
    r"CREDENTIALS?)[A-Z0-9_.-]*)\1(\s*[=:]\s*)(\"[^\"]*\"|'[^']*'|[^\s,;}]+)"
)
_URL_CREDENTIALS = re.compile(r"(?i)\b([a-z][a-z0-9+.-]*://)[^\s/@:]+:[^\s/@]+@")
_PERSONAL_PATH = re.compile(
    r"(?i)(?:[a-z]:[\\/](?:users|dokumente und einstellungen|documents and settings)"
    r"[\\/][^\\/\s\"'`]+|/(?:home|users)/[^/\s\"'`]+)"
)


class Scrubber:
    """Removes secrets and personal paths from text meant to leave the machine.

    Known token formats (``redact``), ``NAME_PASSWORD=value``-style assignments, passwords in
    URLs, the project folder, the user's home and any other user profile path are replaced.
    This is pattern-based: it cannot recognise every secret, so exports say so.
    """

    def __init__(self, project_path: str) -> None:
        self._replacements: list[tuple[re.Pattern[str], str]] = []
        for path, label in ((project_path, "<Projekt>"), (str(Path.home()), "~")):
            if path:
                variants = {path, path.replace("\\", "/"), path.replace("/", "\\")}
                for variant in sorted(variants, key=len, reverse=True):
                    self._replacements.append((re.compile(re.escape(variant), re.I), label))

    def __call__(self, value: Any) -> Any:
        if isinstance(value, str):
            text = redact(value)
            text = _ASSIGNED_SECRET.sub(
                lambda m: f"{m.group(1)}{m.group(2)}{m.group(1)}{m.group(3)}[ENTFERNT]", text
            )
            text = _URL_CREDENTIALS.sub(lambda m: f"{m.group(1)}[ENTFERNT]@", text)
            for pattern, label in self._replacements:
                text = pattern.sub(label, text)
            return _PERSONAL_PATH.sub("<Benutzerordner>", text)
        if isinstance(value, list):
            return [self(v) for v in value]
        if isinstance(value, dict):
            return {k: self(v) for k, v in value.items()}
        return value


def period_bounds(preset: str, now: datetime | None = None) -> tuple[datetime, datetime, str]:
    """(since, until, label) in UTC for "today", "night" (18:00-08:00), "24h" or "7d"."""
    now = now or datetime.now(UTC)
    local = now.astimezone(BERLIN)
    if preset == "today":
        start = local.replace(hour=0, minute=0, second=0, microsecond=0)
        return start.astimezone(UTC), now, f"Heute ({start:%d.%m.%Y})"
    if preset == "night":
        # The latest night that has begun: 18:00 until 08:00 the next morning (local time).
        end = local.replace(hour=8, minute=0, second=0, microsecond=0)
        if local.hour >= 18:
            end += timedelta(days=1)
        start = end - timedelta(hours=14)
        return (
            start.astimezone(UTC),
            min(end.astimezone(UTC), now),
            (f"Nacht {start:%d.%m.} 18:00 – {end:%d.%m.} 08:00"),
        )
    if preset == "7d":
        return now - timedelta(days=7), now, "Letzte 7 Tage"
    return now - timedelta(hours=24), now, "Letzte 24 Stunden"


def _runs_between(
    orch: Orchestrator, project_id: str, since: datetime, until: datetime
) -> list[Run]:
    return [
        r
        for r in orch.store.list_runs(project_id, limit=200)
        if r.started_at <= until and (r.finished_at is None or r.finished_at >= since)
    ]


def period_report(
    orch: Orchestrator, project_id: str, since: datetime, until: datetime, label: str
) -> dict[str, Any]:
    store = orch.store
    scrub = Scrubber(store.project_path(project_id))
    runs = _runs_between(orch, project_id, since, until)
    tasks = {t.id: t for t in store.list_tasks(project_id)}
    finished, interruptions, remote = [], [], []
    for run in runs:
        for event in store.events(run_id=run.id, limit=5000):
            at = event.observed_at
            if at is None or not since <= at <= until:
                continue
            task = tasks.get(event.task_id or "")
            text = describe(event, task.key if task else None, task.title if task else "")
            if event.type == "task_completed" and task is not None:
                finished.append((run, task, at, event.payload))
            elif event.type in _INTERRUPTIONS:
                interruptions.append({"at": at.isoformat(), "text": text["title"]})
            elif event.type.startswith("github_"):
                remote.append({"at": at.isoformat(), "text": text["title"]})
    restored: set[str] = set()
    for run in runs:
        for event in store.events(run_id=run.id, limit=5000):
            if event.type == "checkpoint_restored":
                restored |= set(event.payload.get("tasks") or [])
    done = []
    for run, task, at, completion in finished:
        sha = str(completion.get("sha") or "")
        # Only this run's events of the task: a later attempt must not rewrite the history.
        task_events = [e for e in store.events(task_id=task.id, limit=1000) if e.run_id == run.id]
        # Evidence of the commit that was completed then, not of a later attempt.
        latest: dict[str, str] = {}
        for test in store.test_executions(task_id=task.id, sha=sha):
            latest[test.command_id] = test.status + (f" ({test.summary})" if test.summary else "")
        reviews = [
            r
            for r in binding_reviews(store.reviews(task_id=task.id, sha=sha))
            if r.verdict is Verdict.APPROVED
        ]
        summaries = [
            str(e.payload.get("summary") or "") for e in task_events if e.type == "worker_finished"
        ]
        files: list[str] = []
        for event in task_events:
            if event.type == "commit_recorded" and event.payload.get("sha") in (sha, None):
                files += [f for f in event.payload.get("files") or [] if f not in files]
        done.append(
            {
                "key": task.key,
                "title": task.title,
                "at": at.isoformat(),
                "run_id": run.id,
                "sha": sha,
                "corrections": int(completion.get("rounds") or 0),
                "tests": latest,
                "review": (
                    f"{harness(reviews[-1].harness)}"
                    + (
                        " (gleicher Anbieter)"
                        if reviews[-1].independence == "same-provider"
                        else ""
                    )
                    if reviews
                    else "–"
                ),
                "summary": (summaries[-1] if summaries else "")[:600],
                "files": files[:20],
                "restored_later": task.key in restored,
            }
        )
    open_items = [
        {
            "key": t.key,
            "title": t.title,
            "status": TASK_LABELS.get(t.status.value, t.status.value),
            "reason": reason_de(t.status_reason),
        }
        for t in tasks.values()
        if t.status not in DONE_TASK_STATUSES and t.status is not TaskStatus.CANCELLED
    ]
    git_lines = []
    for run in runs:
        state = orch.git_state(run) or {}
        if state:
            git_lines.append(f"{run.integration_branch}: {state.get('label', '–')}")
    quota = []
    for name in ("claude-code", "codex-cli"):
        snapshot = store.latest_quota(name)
        if not snapshot:
            quota.append(f"{harness(name)}: nicht verfügbar")
            continue
        parts = [
            f"{WINDOW_LABELS.get(w, w)} {round(v['utilization'] * 100)} %"
            for w, v in (snapshot.get("windows") or {}).items()
            if isinstance(v.get("utilization"), int | float)
        ]
        quota.append(
            f"{harness(name)}: {', '.join(parts) or 'nicht verfügbar'} "
            f"(Stand {local_time(snapshot['observed_at'], True)})"
        )
    active = [r for r in runs if r.is_open]
    if active:
        why = reason_de(active[0].state_reason) or active[0].state.value
        status = f"Run {active[0].id} ist noch aktiv ({why}) – noch nicht fertig."
    elif open_items:
        status = f"Nicht alles erledigt: {len(open_items)} offene Aufgabe(n)."
    else:
        status = "Alle Aufgaben erledigt."
    next_steps = []
    for item in open_items:
        if item["reason"]:
            next_steps.append(f"{item['key']} „{item['title']}“: {item['reason']}")
    for run in runs:
        state = orch.git_state(run) or {}
        if state.get("status") == "ready":
            next_steps.append(f"Geprüfte Änderungen aus {run.integration_branch} übernehmen.")
    report = {
        "label": label,
        "since": since.isoformat(),
        "until": until.isoformat(),
        "status": status,
        "runs": [{"id": r.id, "state": r.state.value} for r in runs],
        "done": done,
        "interruptions": interruptions,
        "remote": remote,
        "git": git_lines,
        "quota": quota,
        "open": open_items,
        "next_steps": next_steps or ["Nichts zu tun."],
        "efficiency": efficiency(store, runs),
    }
    return scrub(report)


def render_period(report: dict[str, Any]) -> str:
    lines = [
        f"# AIDO-Bericht: {report['label']}",
        "",
        f"Zeitraum {local_time(report['since'], True)} – {local_time(report['until'], True)} · "
        f"{len(report['runs'])} Run(s)",
        "",
        f"**Stand:** {report['status']}",
        "",
        "## Erledigt",
        "",
    ]
    if not report["done"]:
        lines.append("Keine Aufgabe in diesem Zeitraum abgeschlossen.")
    for task in report["done"]:
        tests = ", ".join(f"{k}: {v}" for k, v in task["tests"].items()) or "–"
        later = " (später per Checkpoint zurückgesetzt)" if task.get("restored_later") else ""
        lines += [
            f"### {task['key']}: {task['title']}{later}",
            f"- Commit `{task['sha'][:12]}` · Tests: {tests} · Review: {task['review']} · "
            f"Korrekturrunden: {task['corrections']}",
        ]
        if task["summary"]:
            lines.append(f"- Änderung: {task['summary']}")
        if task["files"]:
            lines.append("- Dateien: " + ", ".join(f"`{f}`" for f in task["files"]))
    lines += ["", "## Unterbrechungen, Limits und Probleme", ""]
    lines += [f"- {local_time(i['at'], True)}: {i['text']}" for i in report["interruptions"]] or [
        "- keine"
    ]
    lines += ["", "## Git und GitHub", ""]
    lines += [f"- {line}" for line in report["git"]] or ["- keine Runs"]
    lines += [f"- {local_time(i['at'], True)}: {i['text']}" for i in report["remote"]]
    lines += ["", "## Kontingent (wie von den CLIs gemeldet)", ""]
    lines += [f"- {line}" for line in report["quota"]]
    lines += ["", "## Effizienz", "", *efficiency_lines(report["efficiency"])]
    lines += ["", "## Offen und nächste Schritte", ""]
    lines += [f"- {step}" for step in report["next_steps"]]
    lines += [
        "",
        "---",
        "Erstellt von AIDO aus den eigenen Aufzeichnungen (ohne KI-Aufruf). Enthält keine "
        "Protokolle; bekannte Geheimnis-Muster und persönliche Pfade sind entfernt. Vor dem "
        "Weitergeben kurz prüfen – frei formulierte Texte können Unerwartetes enthalten.",
    ]
    return "\n".join(lines) + "\n"


# --- handoff -------------------------------------------------------------------------


def export_project(orch: Orchestrator, project_id: str) -> dict[str, Any]:
    store = orch.store
    scrub = Scrubber(store.project_path(project_id))
    settings, _ = store.get_settings(project_id)
    tasks = store.list_tasks(project_id)
    keys = {t.id: t.key for t in tasks}
    task_items = []
    for task in tasks:
        sha = task.integrated_sha or task.head_sha
        evidence: dict[str, Any] = {}
        if sha:
            latest: dict[str, Any] = {}
            for test in store.test_executions(task_id=task.id, sha=sha):
                latest[test.command_id] = {"status": test.status, "summary": test.summary}
            reviews = binding_reviews(store.reviews(task_id=task.id, sha=sha))
            evidence = {
                "sha": sha,
                "tests": latest,
                "reviews": [
                    {
                        "reviewer": r.harness,
                        "model": r.observed_model or r.requested_model,
                        "verdict": r.verdict.value,
                        "independence": r.independence,
                        "summary": r.summary[:1500],
                        "findings": [f.model_dump() for f in r.findings][:20],
                    }
                    for r in reviews[-2:]
                ],
            }
        task_items.append(
            {
                "ref": task.key,
                "title": task.title,
                "description": task.description,
                "acceptance": task.acceptance,
                "priority": task.priority,
                "depends_on": [keys.get(d, d) for d in task.depends_on],
                "status": task.status.value,
                "status_reason": reason_de(task.status_reason),
                "correction_rounds": task.correction_rounds,
                "branch": task.branch,
                "evidence": evidence,
            }
        )
    plans = [
        {
            "id": p["id"],
            "status": p["status"],
            "request": p["request_text"][:6000],
            "summary": (p.get("result") or {}).get("summary"),
            "questions": (p.get("result") or {}).get("questions") or [],
            "assumptions": (p.get("result") or {}).get("assumptions") or [],
        }
        for p in store.list_plans(project_id, limit=10)
    ]
    runs = store.list_runs(project_id, limit=10)
    git = [
        {
            "run_id": r.id,
            "state": r.state.value,
            "base_branch": r.base_branch,
            "base_sha": r.base_sha,
            "integration_branch": r.integration_branch,
            "integration_sha": r.integration_sha,
            "status": (orch.git_state(r) or {}).get("label"),
        }
        for r in runs
    ]
    from aido.engine.overview import attention

    decisions = [
        {"title": a.get("title"), "detail": a.get("detail") or a.get("reason")}
        for a in attention(orch, project_id)
    ]
    relevant = settings.model_dump(
        include={
            "agent_mode",
            "isolation",
            "review_profile",
            "max_correction_rounds",
            "worker_harness",
            "worker_model",
            "worker_effort",
            "reviewer_harness",
            "reviewer_model",
            "reviewer_effort",
            "planner_harness",
            "planner_model",
            "test_command_id",
            "extra_check_ids",
            "review_check_ids",
            "merge_mode",
            "claude_pause_percent",
            "codex_pause_percent",
            "github_auto_push",
            "github_auto_pr",
            "github_auto_merge",
        }
    )
    data = {
        "format": "aido-handoff",
        "version": 1,
        "created_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "project": Path(store.project_path(project_id)).name,
        "settings": relevant,
        "plans": plans,
        "tasks": task_items,
        "git": git,
        "open_decisions": decisions,
        "efficiency": efficiency(store, runs),
    }
    return scrub(data)


def import_payload(data: dict[str, Any]) -> dict[str, Any]:
    """The open tasks of a handoff in AIDO's import format (only fields the importer knows)."""
    open_tasks = [t for t in data["tasks"] if t["status"] not in ("completed", "cancelled")]
    refs = {t["ref"] for t in open_tasks}
    return {
        "tasks": [
            {
                "ref": t["ref"],
                "title": t["title"],
                "description": t["description"],
                "acceptance": t["acceptance"],
                "priority": t["priority"],
                "depends_on": [d for d in t["depends_on"] if d in refs],
            }
            for t in open_tasks
        ]
    }


def render_handoff(data: dict[str, Any]) -> str:
    lines = [
        f"# Projektübergabe: {data['project']}",
        "",
        f"Erstellt {local_time(data['created_at'], True)} von AIDO. Diese Datei fasst den Stand so "
        "zusammen, dass eine neue Claude-/Codex-Sitzung oder ein neuer Chat ohne das ganze "
        "Repository und ohne Rohprotokolle weiterarbeiten kann.",
        "",
        "## Was die Übergabe kann – und was nicht",
        "",
        "- Enthalten: Anforderungen/Pläne, Aufgaben mit Abhängigkeiten und Status, Test- und "
        "Reviewnachweise je Commit, Git-Stand, relevante Einstellungen, offene Entscheidungen.",
        "- Nicht enthalten: Quellcode, Protokolle, Prompts. Bekannte Geheimnis-Muster und "
        "persönliche Pfade werden entfernt; frei formulierte Aufgabentexte bitte vor dem "
        "Weitergeben prüfen. Den Code liefert das Git-Repository (Branches und Commits unten).",
        "- Übernahme in ein anderes AIDO: den JSON-Teil unter „Planen & Importieren“ als JSON "
        "importieren – nur neue Aufgaben werden angelegt, nichts wird überschrieben. Nachweise "
        "werden nicht übernommen; jede Aufgabe wird dort neu getestet und geprüft.",
        "",
        "## Einstellungen",
        "",
        *[f"- {k}: {v}" for k, v in data["settings"].items()],
        "",
        "## Anforderungen und Pläne",
        "",
    ]
    for plan in data["plans"]:
        lines += [f"### Plan {plan['id']} ({plan['status']})", "", plan["request"].strip(), ""]
        if plan["summary"]:
            lines += [f"Zusammenfassung: {plan['summary']}", ""]
        lines += [f"- Offene Frage: {q}" for q in plan["questions"]]
    if not data["plans"]:
        lines.append("Keine Pläne gespeichert.")
    lines += ["", "## Aufgaben", ""]
    for task in data["tasks"]:
        deps = ", ".join(task["depends_on"]) or "–"
        lines += [
            f"### {task['ref']}: {task['title']} – {task['status']}",
            f"- Abhängig von: {deps}; Priorität {task['priority']}; Korrekturrunden "
            f"{task['correction_rounds']}",
        ]
        if task["status_reason"]:
            lines.append(f"- Hinweis: {task['status_reason']}")
        if task["description"]:
            lines.append(f"- Beschreibung: {task['description'][:800]}")
        if task["acceptance"]:
            lines.append(f"- Akzeptanzkriterien: {task['acceptance'][:800]}")
        evidence = task["evidence"]
        if evidence:
            tests = ", ".join(f"{k}: {v['status']}" for k, v in evidence["tests"].items()) or "–"
            reviews = (
                "; ".join(
                    f"{r['reviewer']} {r['verdict']} ({len(r['findings'])} Befund(e))"
                    for r in evidence["reviews"]
                )
                or "–"
            )
            lines.append(
                f"- Nachweis für `{evidence['sha'][:12]}`: Tests {tests}; Review {reviews}"
            )
        lines.append("")
    lines += ["## Git-Stand", ""]
    lines += [
        f"- Run {g['run_id']} ({g['state']}): `{g['integration_branch']}` @ "
        f"`{(g['integration_sha'] or '')[:12]}` auf Basis `{g['base_branch']}` – "
        f"{g['status'] or '–'}"
        for g in data["git"]
    ] or ["- keine Runs"]
    lines += ["", "## Offene Entscheidungen", ""]
    lines += [f"- {d['title']}: {d['detail'] or ''}" for d in data["open_decisions"]] or ["- keine"]
    lines += ["", "## Effizienz bisher", "", *efficiency_lines(data["efficiency"])]
    importable = import_payload(data)
    lines += [
        "",
        "## Offene Aufgaben im AIDO-Importformat (JSON)",
        "",
        "```json",
        json.dumps(importable, ensure_ascii=False, indent=2),
        "```",
        "",
    ]
    return "\n".join(lines)
