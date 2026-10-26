"""Efficiency figures per run or period, computed from AIDO's own records (no model call).

What counts is the cost per *finished, checked* task, not per call. Every rate
comes with the number of tasks it is based on; with no finished task a rate is
``None`` ("noch keine Aussage") instead of a made-up 0 or 100 %. Token numbers
are exactly what the CLIs reported; calls without a report are counted
separately, so incomplete data is visible.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from statistics import median
from typing import Any

from aido.agents.transcript import token_totals
from aido.engine.narrative import reason_de
from aido.models import Run
from aido.storage.engine import EngineStore


def _rate(part: int, whole: int) -> float | None:
    return round(part / whole, 3) if whole else None


def efficiency(store: EngineStore, runs: Sequence[Run]) -> dict[str, Any]:
    run_ids = {r.id for r in runs}
    if not runs:
        return {"runs": 0, "tasks": 0, "note": "Keine Runs im Zeitraum."}
    project_ids = {r.project_id for r in runs}
    tasks = [t for pid in project_ids for t in store.list_tasks(pid)]
    calls = [c for rid in run_ids for c in store.list_agent_calls(run_id=rid)]
    reviews = [r for rid in run_ids for r in store.reviews(run_id=rid)]
    events = [e for rid in run_ids for e in store.events(run_id=rid, limit=5000)]
    keys = {t.id: t.key for t in tasks}

    started = {e.task_id: e.observed_at for e in events if e.type == "task_started" and e.task_id}
    completed_at = {
        e.task_id: e.observed_at for e in events if e.type == "task_completed" and e.task_id
    }
    touched = {c.task_id for c in calls if c.task_id} | set(started)
    in_scope = [t for t in tasks if t.id in touched]
    # History comes from the run's events, not from today's task state (a later re-queue
    # or restore must not rewrite what happened in these runs).
    rounds_done = {
        e.task_id: int(e.payload.get("rounds") or 0)
        for e in events
        if e.type == "task_completed" and e.task_id
    }
    completed = [t for t in in_scope if t.id in completed_at]
    blocked_events = {
        e.task_id: e
        for e in events
        if e.type in ("task_blocked", "corrections_exhausted") and e.task_id
    }
    blocked_events = {k: v for k, v in blocked_events.items() if k not in completed_at}
    first_pass = [t for t in completed if rounds_done.get(t.id, 0) == 0]
    retries = sum(1 for e in events if e.type in ("technical_retry", "call_interrupted"))

    minutes = [
        (completed_at[t.id] - started[t.id]).total_seconds() / 60
        for t in completed
        if t.id in started
    ]
    agent_seconds = sum(c.duration_seconds or 0 for c in calls)
    reported = [n for n in (token_totals(c.usage) for c in calls) if n is not None]
    total_in = sum(n["input"] for n in reported)
    cached = sum(n["cached"] for n in reported)
    tokens_out = sum(n["output"] for n in reported)
    by_role = Counter(c.role for c in calls)
    # Reviews of a commit that had already been reviewed with the same settings (should be 0).
    seen: Counter[tuple[str, str, str, int]] = Counter(
        (r.task_id, r.reviewed_sha, r.reviewer_role, r.settings_version) for r in reviews
    )
    repeated = sum(n - 1 for n in seen.values() if n > 1)
    pauses = [e for e in events if e.type == "waiting_limit"]
    n_done = len(completed)
    rounds = sum(rounds_done.get(t.id, 0) for t in completed)
    return {
        "runs": len(runs),
        "tasks": len(in_scope),
        "completed": n_done,
        "blocked": len(blocked_events),
        "completion_rate": _rate(n_done, len(in_scope)),
        "first_pass_rate": _rate(len(first_pass), n_done),
        "correction_rounds": rounds,
        "avg_correction_rounds": round(rounds / n_done, 2) if n_done else None,
        "technical_retries": retries,
        "median_minutes_per_task": round(median(minutes), 1) if minutes else None,
        "agent_minutes": round(agent_seconds / 60, 1),
        "calls": len(calls),
        "calls_by_role": dict(by_role),
        "calls_per_completed_task": round(len(calls) / n_done, 1) if n_done else None,
        "repeated_reviews": repeated,
        "reported_calls": len(reported),
        "input_tokens": total_in,
        "cached_input_tokens": cached,
        "cache_share": _rate(cached, total_in),
        "output_tokens": tokens_out,
        "tokens_per_completed_task": round((total_in + tokens_out) / n_done)
        if n_done and reported
        else None,
        "limit_pauses": len(pauses),
        "precaution_pauses": sum(1 for e in pauses if e.payload.get("precaution")),
        "blocked_reasons": [
            {
                "key": keys.get(task_id, "?"),
                "reason": reason_de(str(e.payload.get("reason") or "")) or e.message,
            }
            for task_id, e in blocked_events.items()
        ],
        "note": (
            f"Grundlage: {len(in_scope)} bearbeitete, {n_done} abgeschlossene Aufgabe(n). "
            f"Tokenzahlen von {len(reported)} von {len(calls)} Aufrufen gemeldet; "
            "Eingabe enthält wiederverwendeten Kontext (Cache), der separat ausgewiesen ist."
        ),
    }


def efficiency_lines(data: dict[str, Any]) -> list[str]:
    """German Markdown lines for reports."""
    if not data.get("tasks"):
        return ["Keine bearbeiteten Aufgaben – noch keine Aussage zur Effizienz."]

    def pct(value: float | None) -> str:
        return "noch keine Aussage" if value is None else f"{round(value * 100)} %"

    def num(value: Any, unit: str = "") -> str:
        if value is None:
            return "–"
        text = f"{value:,.1f}" if isinstance(value, float) else f"{value:,}"
        # German digit grouping: 1.234,5
        return text.replace(",", "_").replace(".", ",").replace("_", ".") + unit

    roles = ", ".join(f"{k}: {v}" for k, v in data["calls_by_role"].items()) or "–"
    d = data
    return [
        f"- Abgeschlossen: {d['completed']} von {d['tasks']} ({pct(d['completion_rate'])}), "
        f"blockiert: {d['blocked']}",
        f"- Ohne Korrektur freigegeben: {pct(d['first_pass_rate'])}; Korrekturrunden gesamt: "
        f"{d['correction_rounds']}; technische Wiederholungen: {d['technical_retries']}",
        f"- Zeit je abgeschlossener Aufgabe (Median): "
        f"{num(d['median_minutes_per_task'], ' min')}; Agentenlaufzeit gesamt: "
        f"{num(d['agent_minutes'], ' min')}",
        f"- Agentenaufrufe: {d['calls']} ({roles}), je abgeschlossener Aufgabe: "
        f"{num(d['calls_per_completed_task'])}; doppelte Reviews desselben Commits: "
        f"{d['repeated_reviews']}",
        (
            f"- Tokens (laut CLI): Eingabe {num(d['input_tokens'])}, davon Cache "
            f"{pct(d['cache_share'])}; Ausgabe {num(d['output_tokens'])}; je abgeschlossener "
            f"Aufgabe {num(d['tokens_per_completed_task'])}"
            if d["reported_calls"]
            else "- Tokens: von den CLIs nicht gemeldet (z. B. Mock-Modus)"
        ),
        f"- Limit-Pausen: {d['limit_pauses']} (davon vorsorglich {d['precaution_pauses']})",
        f"- {d['note']}",
    ]
