"""Status matrix of a campaign: model x role x difficulty x profile, never invented values.

Cell labels: PROVISIONAL_PASS / PROVISIONAL_FAIL (objective check only - a final PASS/FAIL
needs both blind evaluations), PENDING_SANDBOX, INFRA_BLOCKED, TIMEOUT, INTERRUPTED,
NOT_RUN_ADAPTIVE, NOT_RUN_INFRA, GPU_NOT_ELIGIBLE, NOT_RUN_YET; HYBRID_MEASURED / GPU_MEASURED
for tasks consumed in the other mode. Hybrid campaigns get their own report (``hybrid_markdown``),
never mixed with the GPU profiles. The public variant contains no paths, prompts, answers or
addresses.
"""

from __future__ import annotations

import statistics
from typing import Any

from aidobench import SUITE_VERSION
from aidobench.campaign import (
    FOCUSED_PROFILE,
    HYBRID_PROFILE,
    OTHER_MODE,
    PROFILES,
    ROLE_ORDER,
    STAGES,
    Runner,
    decide,
    model_key,
)

ROLE_DE = {"planner": "Planer", "reviewer": "Reviewer", "worker": "Worker"}
STAGE_DE = {"easy": "einfach", "medium": "mittel", "hard": "schwer"}


def _label(case: dict[str, Any]) -> str:
    status = str(case.get("status"))
    if status in ("SCORED", "TRUNCATED"):
        return "PROVISIONAL_PASS" if case.get("passed") else "PROVISIONAL_FAIL"
    return status


def task_label(runner: Runner, model: dict[str, Any], task_id: str, profile: str) -> str:
    case = runner.case_state(model, task_id)
    if case["status"] != "NOT_RUN":
        return _label(case)
    if runner.hybrid:  # selected tasks only, no stage rule
        return "HYBRID_NOT_ELIGIBLE" if runner.ineligible(model, profile) else "NOT_RUN_YET"
    if runner.focused:
        return "GPU_NOT_ELIGIBLE" if runner.ineligible(model, profile) else "NOT_RUN_YET"
    if runner.ineligible(model, profile):
        return "GPU_NOT_ELIGIBLE"
    task = runner.tasks[task_id]
    if task.difficulty == "easy":
        return "NOT_RUN_YET"
    previous = STAGES[STAGES.index(task.difficulty) - 1]
    decision, _ = decide(runner.stage_cases(model, task.role, previous))
    if decision == "stop":
        return "NOT_RUN_ADAPTIVE"
    if decision == "undecided":
        before = task_label_stage(runner, model, task.role, previous)
        return "NOT_RUN_ADAPTIVE" if before == "stop" else "NOT_RUN_INFRA"
    return "NOT_RUN_YET"


def task_label_stage(runner: Runner, model: dict[str, Any], role: str, stage: str) -> str:
    """'stop' if any earlier stage of the role stopped (so later stages are adaptive)."""
    index = STAGES.index(stage)
    for earlier in STAGES[:index]:
        if decide(runner.stage_cases(model, role, earlier))[0] == "stop":
            return "stop"
    return "open"


def gpu_evidence(runner: Runner, model: dict[str, Any], profile: str) -> dict[str, Any]:
    """GPU state of this campaign; else the stored state of the campaign that measured the
    model's cases in this profile (``source``). A successor campaign does not load models
    whose tasks are all measured, so it has no state of its own for them."""
    own = runner.gpu_state(model, profile)
    if own:
        return {"status": own.get("status", "NOT_CHECKED"), "num_ctx": own.get("num_ctx")}
    key = model_key(model["tag"], model["digest"])
    for task_id in sorted(runner.tasks):
        claim = runner.store.claim_of(model["digest"], task_id)
        if not isinstance(claim, dict) or claim.get("profile") != profile:
            continue
        source = claim.get("campaign")
        if not isinstance(source, str) or source == runner.cid:
            continue
        try:
            state = runner.store.read_json(f"campaigns/{source}/gpu/{key}/{profile}.json")
        except ValueError:  # not a safe relative path: ignore
            continue
        if isinstance(state, dict):
            return {
                "status": state.get("status", "NOT_CHECKED"),
                "num_ctx": state.get("num_ctx"),
                "source": source,
            }
    return {"status": "NOT_CHECKED", "num_ctx": None}


def matrix(runner: Runner) -> list[dict[str, Any]]:
    rows = []
    for model in runner.plan["models"]:
        row: dict[str, Any] = {
            "model": model["tag"],
            "digest": (model.get("digest") or "")[:12],
            "state": model.get("state"),
            "cells": {},
            "gpu": {},
            "calls": 0,
            "wall_seconds": [],
        }
        if model.get("state") != "READY":
            rows.append(row)
            continue
        for profile in ("A", "B"):
            row["gpu"][profile] = gpu_evidence(runner, model, profile)
        for task in runner.tasks.values():
            profile = runner.effective_profile(model, task.id)
            key = f"{task.role}|{task.difficulty}|{profile}"
            label = task_label(runner, model, task.id, profile)
            if task.kind == "control":
                label = f"Kontrolle {label}"
            if model["assignment"][task.id] != profile:
                label += " (umgelegt)"
            row["cells"].setdefault(key, []).append(f"{task.id}: {label}")
            case = runner.case_state(model, task.id)
            if case["status"] not in ("NOT_RUN", *OTHER_MODE):  # a hybrid call is no GPU call
                row["calls"] += 1
            if case.get("status") in ("SCORED", "TRUNCATED", "PENDING_SANDBOX") and isinstance(
                case.get("wall_seconds"), int | float
            ):
                row["wall_seconds"].append(case["wall_seconds"])
        rows.append(row)
    return rows


def _number(value: Any, digits: int = 1) -> str:
    return f"{value:.{digits}f}" if isinstance(value, int | float) else "unbekannt"


def hybrid_rows(runner: Runner) -> list[dict[str, Any]]:
    """One row per model x selected task of a hybrid or focused campaign (stored files)."""
    profile = HYBRID_PROFILE if runner.hybrid else FOCUSED_PROFILE
    rows = []
    for model in runner.plan["models"]:
        if model.get("state") != "READY":
            rows.append({"model": model["tag"], "state": model.get("state")})
            continue
        current = runner.gpu_state(model, profile) or {}
        for task_id in sorted(runner.tasks):
            case = runner.case_state(model, task_id)
            metrics: dict[str, Any] = {}
            if case.get("status") not in ("NOT_RUN", *OTHER_MODE):
                found = runner.store.read_json(
                    f"{runner.actual_case_rel(model, task_id)}/metrics.json"
                )
                metrics = found if isinstance(found, dict) else {}
            # A measured call shows its own immutable preparation record and the residency
            # checked right before sending - never a later preparation of the same model.
            gpu, status = current, current.get("status", "NOT_CHECKED")
            if metrics:
                record = metrics.get("gpu_record")
                found = (
                    runner.store.read_json(record) if isinstance(record, str) and record else None
                )
                gpu = found if isinstance(found, dict) else {}
                status = (metrics.get("residency_before") or {}).get("status", "unbekannt")
            ctx = metrics.get("num_ctx") or gpu.get("num_ctx")
            chosen = next(
                (a for a in reversed(gpu.get("attempts") or []) if a.get("num_ctx") == ctx), {}
            )
            timings = metrics.get("timings") or {}
            rows.append(
                {
                    "model": model["tag"],
                    "digest": (model.get("digest") or "")[:12],
                    "state": model.get("state"),
                    "task": task_id,
                    "label": task_label(runner, model, task_id, profile),
                    "gpu_status": status,
                    "gpu_share": metrics.get("gpu_share"),
                    "num_ctx": ctx,
                    "load_seconds": chosen.get("preload_seconds"),
                    "warmup_seconds": chosen.get("warmup_seconds"),
                    "wall_seconds": metrics.get("wall_seconds"),
                    "server_seconds": timings.get("total_seconds"),
                    "prompt_tokens": timings.get("prompt_tokens"),
                    "prompt_tps": timings.get("prompt_tokens_per_second"),
                    "output_tokens": timings.get("output_tokens"),
                    "tps": timings.get("tokens_per_second"),
                    "done_reason": metrics.get("done_reason"),
                }
            )
    return rows


def hybrid_markdown(runner: Runner, *, public: bool) -> str:
    plan = runner.plan
    spec = PROFILES[HYBRID_PROFILE]
    lines = [
        "# Hybrid-Kurztest (CPU+GPU) – getrennt von den GPU-Profilen",
        "",
        f"Kampagne `{plan['campaign']}` · Protokoll {plan['protocol_version']} · Harness "
        f"`{plan['harness_digest'][:12]}` · Plan erstellt {plan['created_at']}",
        "",
        f"Profil H: num_ctx {spec['ctx_ladder']}, Sampling {spec['sampling']}, Denken aus "
        "(wie A). Gemessen nur, wenn das Modell allein und teilweise auf der CPU geladen war; "
        "GPU-Anteil = `size_vram/size` laut `/api/ps` direkt vor dem Aufruf. Einzelmessung, "
        "kein Eignungsnachweis, kein Export nach AIDO; nicht mit A/B vergleichbar ohne "
        "diesen Hinweis.",
        "",
        "| Modell | Digest | Aufgabe | Ergebnis | GPU-Status | GPU-Anteil | num_ctx | "
        "Laden s | Warm-up s | Wandzeit s | Serverzeit s | Prompt-Token (tok/s) | "
        "Ausgabe-Token | Token/s | Ende |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for row in hybrid_rows(runner):
        if "task" not in row:
            lines.append(f"| `{row['model']}` | – | – | {row['state']} |" + " – |" * 11)
            continue
        share = row["gpu_share"]
        lines.append(
            f"| `{row['model']}` | `{row['digest']}` | {row['task']} | {row['label']} | "
            f"{row['gpu_status']} | "
            f"{f'{share:.0%}' if isinstance(share, int | float) else 'unbekannt'} | "
            f"{row['num_ctx'] or '–'} | {_number(row['load_seconds'])} | "
            f"{_number(row['warmup_seconds'])} | {_number(row['wall_seconds'])} | "
            f"{_number(row['server_seconds'])} | {row['prompt_tokens'] or 'unbekannt'} "
            f"({_number(row['prompt_tps'])}) | {row['output_tokens'] or 'unbekannt'} | "
            f"{_number(row['tps'])} | {row['done_reason'] or '–'} |"
        )
    if not public:
        lines += ["", "## Ablage", "", f"Ergebnisordner: `{runner.store.root}`"]
    return "\n".join(lines) + "\n"


def focused_markdown(runner: Runner, *, public: bool) -> str:
    plan = runner.plan
    lines = [
        "# Fokussierte Messung – getrennt versionierte Suite",
        "",
        f"Kampagne `{plan['campaign']}` · Suite `{plan['suite_id']}` {plan['suite_version']} "
        f"(`{plan['suite_digest'][:12]}`) · Protokoll {plan['protocol_version']} · Harness "
        f"`{plan['harness_digest'][:12]}` · Plan erstellt {plan['created_at']}",
        "",
        "Nur die ausgewählten Modelle und Aufgaben, alle im Vergleichsprofil A mit GPU-Nachweis "
        "und Warm-up. Neue Aufgaben-Ids: getrennt von den historischen Messungen der Suite "
        f"{SUITE_VERSION}, keine Wiederholung gemessener Aufgaben. `PROVISIONAL_*` = nur "
        "objektive Prüfung (Einzelmessung); Bewertung durch Claude/Codex folgt getrennt.",
        "",
        "| Modell | Digest | Aufgabe | Ergebnis | GPU-Status | num_ctx | Laden s | Warm-up s | "
        "Wandzeit s | Prompt-Token | Ausgabe-Token | Token/s | Ende |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for row in hybrid_rows(runner):
        if "task" not in row:
            lines.append(f"| `{row['model']}` | – | – | {row['state']} |" + " – |" * 9)
            continue
        lines.append(
            f"| `{row['model']}` | `{row['digest']}` | {row['task']} | {row['label']} | "
            f"{row['gpu_status']} | {row['num_ctx'] or '–'} | {_number(row['load_seconds'])} | "
            f"{_number(row['warmup_seconds'])} | {_number(row['wall_seconds'])} | "
            f"{row['prompt_tokens'] or 'unbekannt'} | {row['output_tokens'] or 'unbekannt'} | "
            f"{_number(row['tps'])} | {row['done_reason'] or '–'} |"
        )
    if not public:
        lines += ["", "## Ablage", "", f"Ergebnisordner: `{runner.store.root}`"]
    return "\n".join(lines) + "\n"


def markdown(runner: Runner, *, public: bool) -> str:
    if runner.hybrid:
        return hybrid_markdown(runner, public=public)
    if runner.focused:
        return focused_markdown(runner, public=public)
    rows = matrix(runner)
    plan = runner.plan
    lines = [
        "# Live-Benchmark-Status (Ollama)",
        "",
        f"Kampagne `{plan['campaign']}` · Protokoll {plan['protocol_version']} · "
        f"Suite {plan['suite_version']} (`{plan['suite_digest'][:12]}`) · Harness "
        f"`{plan['harness_digest'][:12]}` · Plan erstellt {plan['created_at']}",
        "",
        "Werte stammen ausschließlich aus gespeicherten Fall-Dateien. `PROVISIONAL_*` = nur "
        "objektive Prüfung (Einzelmessung, keine Wiederholung); endgültige Eignung erst mit "
        "beiden blinden Bewertungen. Infrastruktur-, Zeitlimit- und Sandboxlücken sind keine "
        "Modellfehler.",
        "",
        "## Modelle, GPU-Nachweis und einmalige Aufrufe",
        "",
        "GPU-Spalten: Nachweis dieser Kampagne; hat sie ein Modell nicht geladen (alle Aufgaben "
        "des Profils schon gemessen), der gespeicherte Nachweis der messenden Kampagne "
        "(„aus …“). `NOT_CHECKED` = in keiner Kampagne für dieses Profil geprüft.",
        "",
        "| # | Modell | Digest | Zustand | GPU A (num_ctx) | GPU B (num_ctx) | Aufrufe | "
        "Median Wandzeit s |",
        "|---|---|---|---|---|---|---|---|",
    ]
    total = 0
    for index, row in enumerate(rows, start=1):
        total += row["calls"]
        gpu = {
            p: f"{v['status']} ({v['num_ctx'] or '–'}"
            + (f"; aus `{v['source']}`" if v.get("source") else "")
            + ")"
            for p, v in (row.get("gpu") or {}).items()
        }
        median = (
            f"{statistics.median(row['wall_seconds']):.1f}" if row["wall_seconds"] else "unbekannt"
        )
        lines.append(
            f"| {index} | `{row['model']}` | `{row['digest'] or '–'}` | {row['state']} | "
            f"{gpu.get('A', '–')} | {gpu.get('B', '–')} | {row['calls']} | {median} |"
        )
    lines += [
        "",
        f"Bewertete Modellaufrufe insgesamt: **{total}** (je Modell/Aufgabe höchstens 1).",
        "",
    ]
    for role in ROLE_ORDER:
        lines += [
            f"## {ROLE_DE[role]}",
            "",
            "| Modell | " + " | ".join(f"{STAGE_DE[s]} A | {STAGE_DE[s]} B" for s in STAGES) + " |",
            "|---|" + "---|" * (2 * len(STAGES)),
        ]
        for row in rows:
            cells = []
            for stage in STAGES:
                for profile in ("A", "B"):
                    entries = row["cells"].get(f"{role}|{stage}|{profile}", [])
                    cells.append("<br>".join(entries) if entries else "–")
            lines.append(f"| `{row['model']}` | " + " | ".join(cells) + " |")
        lines.append("")
    if not public:
        lines += ["## Ablage", "", f"Ergebnisordner: `{runner.store.root}`", ""]
    return "\n".join(lines) + "\n"


DONE = ("PROVISIONAL_PASS", "PROVISIONAL_FAIL")
BLOCKED = ("GPU_NOT_ELIGIBLE", "NOT_RUN_ADAPTIVE", "NOT_RUN_INFRA")
OPEN_CALL = ("INFRA_BLOCKED", "TIMEOUT", "INTERRUPTED", "PENDING_SANDBOX")


def progress(runner: Runner) -> dict[str, Any]:
    """Counts per model: answered, objectively scored, open, not run (with reason)."""
    out: dict[str, Any] = {"models": [], "totals": {}}
    totals = {"answered": 0, "scored": 0, "pending": 0, "open": 0, "skipped": 0}
    for model in runner.plan["models"]:
        row: dict[str, Any] = {"model": model["tag"], "state": model.get("state")}
        counts = dict.fromkeys(totals, 0)
        reasons: dict[str, int] = {}
        if model.get("state") == "READY":
            for task in runner.tasks.values():
                profile = runner.effective_profile(model, task.id)
                label = task_label(runner, model, task.id, profile)
                if label in DONE:
                    counts["answered"] += 1
                    counts["scored"] += 1
                elif label == "PENDING_SANDBOX":
                    counts["answered"] += 1  # answer stored, hidden tests not yet run
                elif label in OPEN_CALL:
                    counts["pending"] += 1
                elif label == "NOT_RUN_YET":
                    counts["open"] += 1
                else:
                    counts["skipped"] += 1
                    reasons[label] = reasons.get(label, 0) + 1
        row.update(counts, reasons=reasons)
        for key in totals:
            totals[key] += counts[key]
        out["models"].append(row)
    out["totals"] = totals
    return out


def current_status(runner: Runner) -> str:
    """Human-readable current state (text + tables) for the results folder, not for Git."""
    state = runner.store.read_json(f"{runner.base}/status.json") or {}
    info = progress(runner)
    totals = info["totals"]
    lines = [
        "# Aktueller Stand – Ollama-Benchmark",
        "",
        f"Erzeugt: {_now()} (UTC) · Kampagne `{runner.cid}` · wird regelmäßig ersetzt.",
        "",
        "## Kurz",
        "",
        f"- Läufer: **{state.get('state', 'unbekannt')}**"
        + (
            f", gerade `{state.get('model')}` / Profil {state.get('profile')}"
            if state.get("model")
            else ""
        )
        + (f" / `{state.get('task')}`" if state.get("task") else "")
        + f" (Stand {state.get('updated_at', '?')}).",
        f"- Beantwortete Aufgaben: **{totals['answered']}**, davon objektiv bewertet "
        f"{totals['scored']}; Worker-Antworten ohne Testausführung (Sandbox blockiert) zählen "
        "als beantwortet, aber unbewertet.",
        f"- Aufgaben ohne Ergebnis wegen Infrastruktur/Zeitlimit: {totals['pending']}.",
        f"- Noch offen (werden in diesem Lauf noch versucht): **{totals['open']}**.",
        f"- Nicht ausgeführt (GPU-Nachweis fehlt, adaptiv gestoppt oder Vorstufe offen): "
        f"{totals['skipped']}.",
        "- `PROVISIONAL_*` heißt: nur objektive Prüfung einer Einzelmessung; endgültig erst mit "
        "den blinden Bewertungen von Claude und Codex.",
        "",
        f"## Fortschritt je Modell ({len(runner.tasks)} Aufgaben je Modell)",
        "",
        "| Modell | Zustand | beantwortet | objektiv bewertet | Infra/Zeitlimit | offen | "
        "nicht ausgeführt (Grund) |",
        "|---|---|---|---|---|---|---|",
    ]
    for row in info["models"]:
        reasons = ", ".join(f"{k} ×{v}" for k, v in sorted(row["reasons"].items())) or "–"
        lines.append(
            f"| `{row['model']}` | {row['state']} | {row['answered']} | {row['scored']} | "
            f"{row['pending']} | {row['open']} | {row['skipped']} ({reasons}) |"
        )
    detail = markdown(runner, public=False).split("\n", 2)[2]
    return "\n".join(lines) + "\n\n" + detail


def _now() -> str:
    import datetime as dt

    return dt.datetime.now(dt.UTC).isoformat(timespec="seconds")
