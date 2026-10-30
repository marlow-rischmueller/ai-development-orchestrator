"""Combine objective scores, two independent ratings and timings into recommendations.

Rules (see docs/ollama/BENCHMARK.md §6):

- Quality Q per run = weighted objective score and the two subjective ratings (Claude, Codex);
  a severe objective failure caps Q at 40 and the run never counts as a success.
- Success = objective ``passed`` and Q >= 70.
- Per cell (model x role x difficulty): success rate with the Wilson lower bound (95 %);
  "geeignet" needs at least ``MIN_RUNS`` runs and a lower bound >= 0.6.
- Speed is compared only between models with the same suitability in the same cell; a fast
  unusable answer never beats a slower correct one.
"""

from __future__ import annotations

import math
import statistics
from collections import defaultdict
from collections.abc import Iterable
from typing import Any

WEIGHTS = {
    "worker": (0.6, 0.2, 0.2),
    "reviewer": (0.6, 0.2, 0.2),
    "planner": (0.4, 0.3, 0.3),
}
SEVERE_CAP = 40.0
SUCCESS_Q = 70.0
MIN_RUNS = 4
SUITABLE_LB = 0.6
DIVERGENCE = 25.0
DIFFICULTY_ORDER = ("easy", "medium", "hard")
LABELS = {
    "geeignet": "geeignet",
    "eingeschraenkt": "eingeschränkt geeignet",
    "ungeeignet": "nicht geeignet",
    "unbekannt": "keine belastbare Bewertung",
}


def wilson_lower(successes: int, n: int, z: float = 1.96) -> float:
    if n == 0:
        return 0.0
    p = successes / n
    centre = p + z * z / (2 * n)
    margin = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return max(0.0, (centre - margin) / (1 + z * z / n))


def combine_run(run: dict[str, Any]) -> dict[str, Any]:
    """Quality of one run from ``objective``, ``claude`` and ``codex`` (each 0-100 or None)."""
    objective = run["objective"]
    w_obj, w_claude, w_codex = WEIGHTS[run["role"]]
    parts = [(w_obj, float(objective["score"]))]
    ratings = {"claude": run.get("claude"), "codex": run.get("codex")}
    for weight, name in ((w_claude, "claude"), (w_codex, "codex")):
        if ratings[name] is not None:
            parts.append((weight, float(ratings[name])))
    total_weight = sum(w for w, _ in parts)
    quality = sum(w * s for w, s in parts) / total_weight
    severe = bool(objective.get("severe"))
    if severe:
        quality = min(quality, SEVERE_CAP)
    flags = []
    incomplete = None in ratings.values()
    diverging = not incomplete and abs(ratings["claude"] - ratings["codex"]) >= DIVERGENCE
    if incomplete:
        flags.append("Bewertung unvollständig")
    if diverging:
        flags.append("Bewertungen weichen stark ab – manuell prüfen")
    # Reviewer findings are matched by keywords, which cannot judge free text reliably; the
    # same holds for every security-relevant task. There the objective score alone never
    # makes a success: both blind content ratings must exist and agree (as in review.py).
    content_required = run["role"] == "reviewer" or bool(run.get("security_relevant"))
    # Same acceptance as review.export: both ratings present, agreeing and each >= SUCCESS_Q,
    # whatever the keyword result (review L14).
    content_ok = not content_required or (
        not (incomplete or diverging)
        and min(ratings["claude"] or 0.0, ratings["codex"] or 0.0) >= SUCCESS_Q
    )
    if not content_ok:
        flags.append("inhaltliche Bewertung erforderlich – zählt nicht als Erfolg")
    gate = bool(objective.get("passed"))
    if run["role"] == "reviewer" and objective.get("structural_ok") is not None:
        # Whether a located finding describes the defect is content: a keyword miss is
        # resolved by both blind ratings (each >= SUCCESS_Q), never by keywords alone.
        gate = bool(objective["structural_ok"]) and (
            gate
            or (content_ok and min(ratings["claude"] or 0.0, ratings["codex"] or 0.0) >= SUCCESS_Q)
        )
        if gate and not objective.get("passed"):
            flags.append("Stichwortprüfung verfehlt – Erfolg durch beide Inhaltsbewertungen")
            # Keyword penalties must not veto what the structural gate and both content
            # ratings accept (review L13): the objective part then counts as met.
            parts = [(w_obj, 100.0)] + parts[1:]
            quality = sum(w * s for w, s in parts) / sum(w for w, _ in parts)
            if severe:
                quality = min(quality, SEVERE_CAP)
    if run.get("error"):
        flags.append(f"Fehler: {run['error']}")
    return {
        "quality": round(quality, 1),
        "success": gate and not severe and content_ok and quality >= SUCCESS_Q,
        "severe": severe,
        "flags": flags,
    }


def summarize(runs: Iterable[dict[str, Any]]) -> dict[str, Any]:
    """Cells, best reliable difficulty per model/role and the fastest suitable model."""
    cells: dict[tuple[str, str, str], list[dict[str, Any]]] = defaultdict(list)
    for run in runs:
        combined = combine_run(run)
        cells[(run["model"], run["role"], run["difficulty"])].append({**run, **combined})
    out_cells = []
    for (model, role, difficulty), items in sorted(cells.items()):
        valid = [i for i in items if not i.get("error")]
        n, k = len(valid), sum(1 for i in valid if i["success"])
        lower = wilson_lower(k, n)
        if n < MIN_RUNS:
            level = "unbekannt"
        elif lower >= SUITABLE_LB:
            level = "geeignet"
        elif k / n >= 0.5:
            level = "eingeschraenkt"
        else:
            level = "ungeeignet"
        # Speed compares warm runs only; the cold first call of a model is reported apart.
        timed = [
            i["wall_seconds"]
            for i in valid
            if i["success"] and i.get("wall_seconds") and not i.get("cold_start")
        ]
        cold = [i["wall_seconds"] for i in valid if i.get("cold_start") and i.get("wall_seconds")]
        rates = [i["tokens_per_second"] for i in valid if i.get("tokens_per_second")]
        security = [i for i in valid if i.get("security_relevant")]
        out_cells.append(
            {
                "model": model,
                "role": role,
                "difficulty": difficulty,
                "runs": len(items),
                "valid_runs": n,
                "errors": len(items) - n,
                "successes": k,
                "success_rate": round(k / n, 3) if n else None,
                "wilson_lower": round(lower, 3),
                "suitability": level,
                "label": LABELS[level],
                "median_quality": round(statistics.median(i["quality"] for i in valid), 1)
                if valid
                else None,
                "median_wall_seconds_success": round(statistics.median(timed), 1)
                if timed
                else None,
                "median_tokens_per_second": round(statistics.median(rates), 1) if rates else None,
                "cold_start_seconds": round(statistics.median(cold), 1) if cold else None,
                "severe_failures": sum(1 for i in valid if i["severe"]),
                "security_runs": len(security),
                "security_all_passed": bool(security) and all(i["success"] for i in security),
                "flags": sorted({f for i in items for f in i["flags"]}),
            }
        )
    return {
        "cells": out_cells,
        "max_reliable_difficulty": _max_difficulty(out_cells),
        "fastest_suitable": _fastest(out_cells),
    }


def _max_difficulty(cells: list[dict[str, Any]]) -> dict[str, str | None]:
    """Per "model|role": the highest difficulty up to which every level is "geeignet"."""
    by_key: dict[str, dict[str, str]] = defaultdict(dict)
    for cell in cells:
        by_key[f"{cell['model']}|{cell['role']}"][cell["difficulty"]] = cell["suitability"]
    result: dict[str, str | None] = {}
    for key, levels in sorted(by_key.items()):
        best = None
        for difficulty in DIFFICULTY_ORDER:
            if levels.get(difficulty) != "geeignet":
                break
            best = difficulty
        result[key] = best
    return result


def _fastest(cells: list[dict[str, Any]]) -> dict[str, str | None]:
    """Per "role|difficulty": the suitable model with the lowest median time of successes."""
    result: dict[str, str | None] = {}
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for cell in cells:
        groups[f"{cell['role']}|{cell['difficulty']}"].append(cell)
    for key, group in sorted(groups.items()):
        suitable = [
            c
            for c in group
            if c["suitability"] == "geeignet" and c["median_wall_seconds_success"] is not None
        ]
        suitable.sort(key=lambda c: (c["median_wall_seconds_success"], -c["wilson_lower"]))
        result[key] = suitable[0]["model"] if suitable else None
    return result


def recommendation_text(cell: dict[str, Any]) -> str:
    """One German sentence that states the measurement basis (never a general truth)."""
    role = {"planner": "Planung", "worker": "Umsetzung", "reviewer": "Reviews"}[cell["role"]]
    level = {"easy": "einfache", "medium": "mittlere", "hard": "anspruchsvolle"}[cell["difficulty"]]
    basis = f"{cell['successes']}/{cell['valid_runs']} erfolgreich"
    if cell["suitability"] == "unbekannt":
        return f"{role}, {level} Aufgaben: noch keine belastbare Bewertung ({basis})."
    text = (
        f"{role}, {level} Aufgaben: {cell['label']} "
        f"({basis}, untere Schranke {cell['wilson_lower']:.2f}"
    )
    if cell["median_wall_seconds_success"] is not None:
        text += f", Median {cell['median_wall_seconds_success']:.0f} s"
    text += ")."
    if cell["security_runs"] and not cell["security_all_passed"]:
        text += " Für sicherheitskritische Arbeiten nicht ausreichend zuverlässig getestet."
    return text
