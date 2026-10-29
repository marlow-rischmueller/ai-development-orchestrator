"""What the central view shows: run status, agent lanes, board, attention items.

Everything is derived from persisted state on each request; nothing here
calls a model or changes data.

"Meine Aufmerksamkeit erforderlich" lists only things that need the user:
an account or permission problem, a question from an agent, a task that
exhausted its correction rounds or is blocked, a sandbox that is not
verified, checked work that waits for the decision to transfer it, model
settings that cannot run. Technical events (retries, limit waits) are shown
as status, not as tasks for the user.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

from aido.agents.capabilities import worker_isolation_problem
from aido.agents.process import api_key_violations
from aido.agents.transcript import token_totals
from aido.engine.finalize import run_git_state
from aido.engine.narrative import (
    HARNESS,
    STATE_LABELS,
    TASK_LABELS,
    harness,
    local_time,
    reason_de,
)
from aido.engine.quota import precaution, reliable_windows
from aido.git.repo import GitError
from aido.models import DONE_TASK_STATUSES, ProjectSettings, RunState, Task, TaskStatus

if TYPE_CHECKING:
    from aido.engine.scheduler import Orchestrator

COLUMNS = (
    ("planned", "Geplant", "Wartet auf Abhängigkeiten oder ist gesperrt"),
    ("ready", "Bereit", "Kann als Nächstes starten"),
    ("working", "In Arbeit", "Ein Agent setzt um oder korrigiert"),
    ("checking", "Prüfung", "Tests, unabhängiges Review, Übernahme"),
    ("blocked", "Blockiert", "Braucht Ihre Entscheidung"),
    ("done", "Erledigt", "Geprüft und im Integrationsstand"),
)
_COLUMN_OF = {
    TaskStatus.IMPLEMENTING: "working",
    TaskStatus.CORRECTING: "working",
    TaskStatus.CHANGES_REQUESTED: "working",
    TaskStatus.TESTING: "checking",
    TaskStatus.REVIEWING: "checking",
    TaskStatus.APPROVED: "checking",
    TaskStatus.INTEGRATING: "checking",
    TaskStatus.INTEGRATED: "done",
    TaskStatus.COMPLETED: "done",
    TaskStatus.BLOCKED: "blocked",
}


def board(orch: Orchestrator, project_id: str) -> dict[str, Any]:
    tasks = orch.store.list_tasks(project_id)
    keys = {t.id: t.key for t in tasks}
    status = {t.id: t.status for t in tasks}
    ready = orch.ready_task_ids(project_id)
    finalized_shas = _finalized_shas(orch, project_id)
    dependents: dict[str, list[str]] = {}
    for task in tasks:
        for dep in task.depends_on:
            dependents.setdefault(dep, []).append(task.key)
    cards = []
    for task in tasks:
        if task.status is TaskStatus.CANCELLED:
            column = "cancelled"
        elif task.status is TaskStatus.QUEUED:
            column = "ready" if task.id in ready else "planned"
        else:
            column = _COLUMN_OF.get(task.status, "planned")
        waiting = [
            keys.get(d, d) for d in task.depends_on if status.get(d) not in DONE_TASK_STATUSES
        ]
        stage = TASK_LABELS.get(task.status.value, task.status.value)
        if task.status is TaskStatus.QUEUED:
            stage = (
                "gesperrt"
                if task.locked
                else ("bereit" if task.id in ready else "wartet auf " + ", ".join(waiting))
            )
        if task.status is TaskStatus.COMPLETED and task.integrated_sha in finalized_shas:
            stage = "erledigt – in Zielbranch übernommen"
        cards.append(
            {
                "id": task.id,
                "key": task.key,
                "title": task.title,
                "column": column,
                "stage": stage,
                "status": task.status.value,
                "priority": task.priority,
                "locked": task.locked,
                "depends_on": [keys.get(d, d) for d in task.depends_on],
                "waiting_for": waiting,
                "blocks": dependents.get(task.id, []),
                "rounds": task.correction_rounds,
                "attempt": task.attempt,
                "head_sha": task.head_sha,
                "integrated_sha": task.integrated_sha,
                "reason": reason_de(task.status_reason),
                "question": _question(task),
                "editable": task.status in (TaskStatus.QUEUED, TaskStatus.BLOCKED),
            }
        )
    ready_cards = [c for c in cards if c["column"] == "ready"]
    parallel = (
        f"{len(ready_cards)} bereite Aufgaben sind voneinander unabhängig. AIDO bearbeitet sie "
        "nacheinander: das schont das Abo-Kontingent und jede Aufgabe baut auf dem zuletzt "
        "geprüften Stand auf."
        if len(ready_cards) > 1
        else ""
    )
    return {
        "columns": [{"id": c, "label": label, "hint": hint} for c, label, hint in COLUMNS],
        "cards": cards,
        "parallel_note": parallel,
    }


def _question(task: Task) -> str | None:
    reason = task.status_reason or ""
    if task.status is TaskStatus.BLOCKED and reason.startswith("question: "):
        return reason[len("question: ") :]
    return None


def _finalized_shas(orch: Orchestrator, project_id: str) -> set[str]:
    shas: set[str] = set()
    for run in orch.store.list_runs(project_id, limit=50):
        for item in orch.store.finalizations(run.id):
            if item["status"] == "done":
                shas.add(item["to_sha"])
    return shas


def agent_lanes(orch: Orchestrator, project_id: str) -> list[dict[str, Any]]:
    settings, _ = orch.store.get_settings(project_id)
    run = orch.store.open_run_for_project(project_id)
    running = {}
    if run is not None:
        for call in orch.store.list_agent_calls(run_id=run.id):
            if call.status == "running":
                running[call.role] = call
    mock = settings.agent_mode == "mock"
    active_task = orch.store.get_task(run.active_task_id) if run and run.active_task_id else None
    lanes = [
        {
            "role": "orchestrator",
            "label": "Orchestrator",
            "who": "AIDO (regelbasiert, ohne KI-Kontingent)",
            "state": _orchestrator_state(run, active_task),
            "detail": "wählt Aufgaben, startet Agenten, prüft Freigaben, übernimmt Ergebnisse",
        }
    ]
    plans = [p for p in orch.store.list_plans(project_id, limit=5) if p["status"] == "running"]
    for role, label in (("worker", "Worker"), ("reviewer", "Reviewer"), ("planner", "Planer")):
        who = (
            HARNESS.get(f"mock-{role}", "Mock")
            if mock
            else f"{harness(getattr(settings, f'{role}_harness'))} · "
            f"{getattr(settings, f'{role}_model')} · {getattr(settings, f'{role}_effort')}"
        )
        call = running.get(role)
        lane: dict[str, Any] = {"role": role, "label": label, "who": who, "call_id": None}
        if call is not None and active_task is not None:
            lane.update(
                state="arbeitet",
                detail=f"{active_task.key} „{active_task.title}“ "
                f"seit {local_time(call.started_at)}",
                call_id=call.id,
                task_key=active_task.key,
            )
        elif role == "planner" and plans:
            lane.update(state="plant", detail=f"Plan {plans[0]['id']}", plan_id=plans[0]["id"])
        elif (
            run is not None
            and run.state is RunState.WAITING_LIMIT
            and (getattr(settings, f"{role}_harness") == _limit_harness(orch, run.id))
        ):
            lane.update(state="wartet auf Limit", detail=f"bis {local_time(run.resume_at, True)}")
        else:
            lane.update(state="bereit", detail="nicht aktiv")
        lanes.append(lane)
    if not mock and settings.worker_harness == settings.reviewer_harness:
        lanes[2]["note"] = "gleicher Anbieter wie der Worker – geringere Unabhängigkeit"
    return lanes


def _limit_harness(orch: Orchestrator, run_id: str) -> str | None:
    for event in reversed(orch.store.events(run_id=run_id, limit=2000)):
        if event.type == "waiting_limit":
            return event.payload.get("harness")
    return None


def _orchestrator_state(run: Any, task: Task | None) -> str:
    if run is None:
        return "kein Run aktiv"
    label = STATE_LABELS.get(run.state.value, run.state.value)
    if run.state is RunState.RUNNING and task is not None:
        return f"steuert {task.key} ({TASK_LABELS.get(task.status.value, task.status.value)})"
    if run.state is RunState.RUNNING:
        return "wählt die nächste Aufgabe"
    return label


def attention(orch: Orchestrator, project_id: str) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    settings, _ = orch.store.get_settings(project_id)
    tasks = orch.store.list_tasks(project_id)
    run = orch.store.open_run_for_project(project_id)
    if run is not None and run.state is RunState.NEEDS_USER:
        items.append(
            {
                "id": f"run-{run.id}-needs-user",
                "severity": "action",
                "title": "Der Run wartet auf Sie",
                "reason": reason_de(run.state_reason) or "Anmeldung oder Berechtigung fehlt",
                "task": None,
                "consequence": "Solange das nicht behoben ist, startet AIDO keine Agenten.",
                "actions": [
                    {
                        "action": "run:resume",
                        "label": "Behoben – fortsetzen",
                        "explain": "Prüfen Sie z. B. mit 'claude auth status' oder "
                        "'codex login status'.",
                    },
                    {
                        "action": "run:close",
                        "label": "Run schließen",
                        "explain": "Die laufende Aufgabe wird blockiert; nichts geht verloren.",
                    },
                ],
            }
        )
    for task in tasks:
        if task.status is not TaskStatus.BLOCKED:
            continue
        waiting = [
            t.key for t in tasks if task.id in t.depends_on and t.status is TaskStatus.QUEUED
        ]
        consequence = (
            f"{', '.join(waiting)} wartet/warten auf diese Aufgabe."
            if waiting
            else "Keine andere Aufgabe hängt davon ab."
        )
        question = _question(task)
        reason = task.status_reason or ""
        if question:
            items.append(
                {
                    "id": f"task-{task.id}-question",
                    "severity": "action",
                    "title": f"Rückfrage zu {task.key} „{task.title}“",
                    "reason": question,
                    "task": task.key,
                    "task_id": task.id,
                    "consequence": consequence,
                    "actions": [
                        {
                            "action": "task:answer",
                            "label": "Antworten und fortsetzen",
                            "explain": "Ihre Antwort geht an den Worker, die Aufgabe startet neu.",
                        },
                        {"action": "task:cancel", "label": "Aufgabe abbrechen", "explain": ""},
                    ],
                }
            )
            continue
        exhausted = "correction round" in reason
        items.append(
            {
                "id": f"task-{task.id}-blocked",
                "severity": "action",
                "title": (
                    f"{task.key} „{task.title}“: Korrekturrunden aufgebraucht"
                    if exhausted
                    else f"{task.key} „{task.title}“ ist blockiert"
                ),
                "reason": reason_de(reason),
                "task": task.key,
                "task_id": task.id,
                "findings": [f.model_dump() for f in task.feedback or []][:10],
                "consequence": consequence,
                "actions": [
                    {
                        "action": "task:message_requeue",
                        "label": "Hinweis geben und neu starten",
                        "explain": "Ihr Hinweis geht mit in den neuen Versuch (frische Runden).",
                    },
                    {
                        "action": "task:requeue",
                        "label": "Neu einplanen",
                        "explain": "Neuer Versuch auf dem aktuellen Integrationsstand.",
                    },
                    {
                        "action": "task:cancel",
                        "label": "Abbrechen",
                        "explain": "Abhängige Aufgaben bleiben dann liegen.",
                    },
                ],
            }
        )
    if settings.isolation == "sandbox" and orch.sandbox is not None:
        latest = orch.sandbox.latest()
        if latest is not None and not latest["ok"]:
            items.append(
                {
                    "id": "sandbox-unverified",
                    "severity": "action",
                    "title": "Sandbox nicht nachgewiesen",
                    "reason": latest["summary"],
                    "task": None,
                    "consequence": "Isolierte Runs können nicht starten.",
                    "actions": [
                        {
                            "action": "sandbox:verify",
                            "label": "Sicherheitsprüfung wiederholen",
                            "explain": "Dauert wenige Sekunden, ohne Modellaufruf.",
                        },
                    ],
                }
            )
    if settings.agent_mode == "real":
        if not orch._allow_real:  # noqa: SLF001
            items.append(
                {
                    "id": "real-disabled",
                    "severity": "action",
                    "title": "Echte Agentenaufrufe sind ausgeschaltet",
                    "reason": "Das Projekt steht auf 'echte Agenten', config.yaml erlaubt "
                    "das nicht.",
                    "task": None,
                    "consequence": "Runs können nicht starten.",
                    "actions": [
                        {
                            "action": "info",
                            "label": "So geht's",
                            "explain": "In config.yaml 'allow_real_agent_calls: true' setzen und "
                            "AIDO neu starten.",
                        },
                    ],
                }
            )
        if names := api_key_violations():
            items.append(
                {
                    "id": "api-keys",
                    "severity": "action",
                    "title": "API-Schlüssel in der Umgebung gefunden",
                    "reason": ", ".join(names) + " ist gesetzt. Das könnte kostenpflichtige "
                    "API-Nutzung auslösen.",
                    "task": None,
                    "consequence": "Echte Runs bleiben gesperrt.",
                    "actions": [
                        {
                            "action": "info",
                            "label": "So geht's",
                            "explain": "Variable entfernen und AIDO neu starten.",
                        },
                    ],
                }
            )
        if refusal := worker_isolation_problem(settings.worker_harness, settings.isolation):
            worker = harness(settings.worker_harness)
            items.append(
                {
                    # Historical, stable id; used for every provider that cannot be isolated.
                    "id": "codex-worker-isolation",
                    "severity": "action",
                    "title": f"{worker} als Worker passt nicht zur Sandbox",
                    "reason": refusal,
                    "task": None,
                    "consequence": "Runs können nicht starten.",
                    "actions": [
                        {
                            "action": "open:settings",
                            "label": "Einstellungen öffnen",
                            "explain": "Worker auf Claude Code stellen oder die "
                            "Sicherheitsstufe ändern.",
                        },
                    ],
                }
            )
        if orch.catalog is not None:
            for role, label in (("worker", "Worker"), ("reviewer", "Reviewer")):
                problem = orch.catalog.check_selection(
                    getattr(settings, f"{role}_harness"),
                    getattr(settings, f"{role}_model"),
                    getattr(settings, f"{role}_effort"),
                )
                if problem:
                    items.append(
                        {
                            "id": f"model-{role}",
                            "severity": "action",
                            "title": f"{label}-Modell kann so nicht laufen",
                            "reason": problem,
                            "task": None,
                            "consequence": "Runs können nicht starten.",
                            "actions": [
                                {
                                    "action": "open:settings",
                                    "label": "Einstellungen öffnen",
                                    "explain": "Anderes Modell wählen oder 'Verfügbarkeit testen'.",
                                },
                            ],
                        }
                    )
    latest_run = orch.store.list_runs(project_id, limit=1)
    if latest_run and not latest_run[0].is_open:
        try:
            repo = orch._git(Path(orch.store.project_path(project_id)))  # noqa: SLF001
            state = run_git_state(orch, latest_run[0], repo)
        except GitError:
            state = None
        if (
            state
            and state.get("status") == "ready"
            and not any(f["status"] == "done" for f in state["finalizations"])
        ):
            integrated = ", ".join(state["integrated_tasks"]) or "–"
            items.append(
                {
                    "id": f"finalize-{latest_run[0].id}",
                    "severity": "decision",
                    "title": f"Geprüfte Änderungen in {state['base_branch']} übernehmen?",
                    "reason": f"{state['label']} (Aufgaben: {integrated}).",
                    "task": None,
                    "run_id": latest_run[0].id,
                    "consequence": (
                        f"Ohne Übernahme bleibt {state['base_branch']} unverändert; ein neuer "
                        "Run baut trotzdem auf dem Integrationsstand auf."
                    ),
                    "actions": [
                        {
                            "action": "run:finalize",
                            "label": f"In {state['base_branch']} übernehmen",
                            "explain": "Nur als Fast-Forward auf den getesteten, geprüften Stand.",
                        },
                        {"action": "open:git", "label": "Git-Stand ansehen", "explain": ""},
                    ],
                }
            )
    return items


def quota(
    orch: Orchestrator, project_id: str | None = None, refresh: bool = False
) -> dict[str, Any]:
    """Usage per provider as the CLIs report it, plus the configured pause thresholds."""
    settings = orch.store.get_settings(project_id)[0] if project_id else ProjectSettings()
    if refresh:
        orch.refresh_quota("codex-cli", settings, fresh=True)
    now = now_utc()
    result: dict[str, Any] = {}
    for harness_name, threshold, empty_note in (
        (
            "claude-code",
            settings.claude_pause_percent,
            "Noch kein Wert – erscheint nach dem ersten echten Claude-Aufruf.",
        ),
        (
            "codex-cli",
            settings.codex_pause_percent,
            "Noch kein Wert – wird vor jedem Codex-Aufruf ohne Modellaufruf abgefragt.",
        ),
    ):
        snapshot = orch.store.latest_quota(harness_name)
        if harness_name == "claude-code":
            source = "Von Claude Code beim letzten Aufruf gemeldet"
        else:
            source = "Von Codex abgefragt (codex app-server, ohne Modellaufruf)"
        pause = precaution(harness_name, snapshot, threshold, now)
        result[harness_name] = {
            "available": snapshot is not None,
            "snapshot": snapshot,
            "threshold": threshold,
            "reliable_windows": [w.name for w in reliable_windows(snapshot, now)],
            "pause": pause.payload() if pause else None,
            "note": (
                f"{source}; Stand {local_time(snapshot['observed_at'], True)}"
                if snapshot
                else empty_note
            ),
        }
    return result


def usage_totals(orch: Orchestrator, run_id: str) -> dict[str, Any]:
    """Token numbers reported by the CLIs, summed per role, and per completed task."""
    calls = orch.store.list_agent_calls(run_id=run_id)
    by_role: dict[str, dict[str, int]] = {}
    for call in calls:
        usage = call.usage or {}
        bucket = by_role.setdefault(
            call.role,
            {
                "calls": 0,
                "input_tokens": 0,
                "output_tokens": 0,
                "cached_input_tokens": 0,
                "reported": 0,
            },
        )
        bucket["calls"] += 1
        numbers = token_totals(usage)
        if numbers is not None:
            bucket["reported"] += 1
            # Stored split: input_tokens + cached_input_tokens = whole input of the call.
            bucket["input_tokens"] += numbers["input"] - numbers["cached"]
            bucket["cached_input_tokens"] += numbers["cached"]
            bucket["output_tokens"] += numbers["output"]
    run = orch.store.get_run(run_id)
    total_in = sum(b["input_tokens"] + b["cached_input_tokens"] for b in by_role.values())
    total_out = sum(b["output_tokens"] for b in by_role.values())
    reported = sum(b["reported"] for b in by_role.values())
    return {
        "by_role": by_role,
        "calls": len(calls),
        "reported_calls": reported,
        "input_tokens": total_in,
        "output_tokens": total_out,
        "per_completed_task": (
            {
                "calls": round(len(calls) / run.tasks_completed, 1),
                "tokens": round((total_in + total_out) / run.tasks_completed),
            }
            if run.tasks_completed and reported
            else None
        ),
        "note": (
            "Tokenzahlen wie von Claude Code/Codex gemeldet (Eingabe inkl. Cache-Lesezugriffe)."
            if reported
            else "Keine Tokenzahlen gemeldet (Mock-Modus oder ältere Läufe)."
        ),
    }


def now_utc() -> datetime:
    return datetime.now(UTC)
