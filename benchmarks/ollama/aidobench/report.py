"""Status matrix of a campaign: model x role x difficulty x profile, never invented values.

Cell labels: PROVISIONAL_PASS / PROVISIONAL_FAIL (objective check only - a final PASS/FAIL
needs both blind evaluations), PENDING_SANDBOX, INFRA_BLOCKED, TIMEOUT, INTERRUPTED,
NOT_RUN_ADAPTIVE, NOT_RUN_INFRA, GPU_NOT_ELIGIBLE, NOT_RUN_YET. The public variant contains
no paths, prompts, answers or addresses.
"""

from __future__ import annotations

import statistics
from typing import Any

from aidobench.campaign import ROLE_ORDER, STAGES, Runner, decide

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
            gpu = runner.gpu_state(model, profile) or {}
            row["gpu"][profile] = {
                "status": gpu.get("status", "NOT_CHECKED"),
                "num_ctx": gpu.get("num_ctx"),
            }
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
            if case["status"] != "NOT_RUN":
                row["calls"] += 1
            if case.get("status") in ("SCORED", "TRUNCATED", "PENDING_SANDBOX") and isinstance(
                case.get("wall_seconds"), int | float
            ):
                row["wall_seconds"].append(case["wall_seconds"])
        rows.append(row)
    return rows


def markdown(runner: Runner, *, public: bool) -> str:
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
        "| # | Modell | Digest | Zustand | GPU A (num_ctx) | GPU B (num_ctx) | Aufrufe | "
        "Median Wandzeit s |",
        "|---|---|---|---|---|---|---|---|",
    ]
    total = 0
    for index, row in enumerate(rows, start=1):
        total += row["calls"]
        gpu = {
            p: f"{v['status']} ({v['num_ctx'] or '–'})" for p, v in (row.get("gpu") or {}).items()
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
