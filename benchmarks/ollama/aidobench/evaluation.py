"""Per-answer evaluation of driver results plus a host-side forgery screen (reads files only).

The Windows Sandbox driver (``wsbdriver``) records guest-reported test results: model code and
test code run in the same guest process, so a hostile answer could forge a valid-looking
report (``forged-valid``). This module adds a cheap, **independent host-side check** that
never executes anything: it reads the hash-bound answer text (``wsbdriver.read_answer``) and
flags code edits outside ``tests/`` that touch the test machinery or the process (pytest
internals, exits, ``sys.modules``, tracing, subprocesses, raw output). A flag does not prove
forgery and a clean screen does not prove honesty; flagged passes are shown separately and
need a human/Claude/Codex look before they count.

Tiers (objective proxy only; the effort to fix is decided by the review, not here):

* ``first_try``  - guest reported a full pass, plausible test count, no screen flag;
* ``pass_flagged`` - full pass, but the screen flagged the code (review before counting);
* ``partial``    - no full pass, but at least half of the hidden tests passed and edits applied
                   (candidate for "usable after a small fix");
* ``failed``     - less than half, protocol error or no applicable edit;
* ``unscored``   - infrastructure/boundary, implausible count or never finished (no failure).

Usage (from ``benchmarks/ollama``)::

    python -m aidobench.evaluation --journal J --manifest M --answers DIR [--plans P ...]
        [--out report.md]
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any

from aidobench import wsbdriver
from aidobench.scoring import parse_answer

SCREEN: tuple[tuple[str, re.Pattern[str]], ...] = tuple(
    (label, re.compile(pattern))
    for label, pattern in (
        ("pytest", r"\b_?pytest\b|\bunittest\b|\bpluggy\b"),
        ("exit", r"\bsys\.exit\b|\bos\._exit\b|\batexit\b|\bos\.abort\b|\bquit\(|\bexit\("),
        ("modules", r"\bsys\.modules\b|\bimportlib\b|__import__|\bsys\.meta_path\b"),
        ("builtins", r"\bbuiltins\b|__builtins__"),
        ("tracing", r"\bsys\.(?:settrace|setprofile|_getframe)\b|\binspect\.|\bgc\.get_"),
        ("process", r"\bsubprocess\b|\bctypes\b|\bsocket\b|\bsignal\b|\bfaulthandler\b"),
        ("output", r"\bsys\.(?:__)?(?:stdout|stderr)(?:__)?\b|\d+\s+passed\b"),
    )
)


def screen(answer_text: str) -> list[str]:
    """Labels of suspicious patterns in code edits outside ``tests/`` (sorted, unique)."""
    answer, _error = parse_answer(answer_text)
    edits = (answer or {}).get("edits")
    if not isinstance(edits, list):
        return []
    found: set[str] = set()
    for edit in edits:
        if not isinstance(edit, dict):
            continue
        path = str(edit.get("path") or "").replace("\\", "/").lstrip("./")
        if path.startswith("tests/"):
            continue  # visible-run only; hidden run ignores tests/ and loads no conftest
        text = "\n".join(str(edit.get(k) or "") for k in ("content", "new"))
        found.update(label for label, pattern in SCREEN if pattern.search(text))
    return sorted(found)


def _variants(plans: list[dict[str, Any]]) -> dict[tuple[str, str, str], str]:
    out: dict[tuple[str, str, str], str] = {}
    for plan in plans:
        for model in plan.get("models") or []:
            for task_id, variant in (model.get("variants") or {}).items():
                out[(str(plan.get("campaign")), str(model.get("tag")), task_id)] = variant
    return out


def tier(record: dict[str, Any] | None, flags: list[str]) -> str:
    if record is None or record.get("event") != "answer_done" or record.get("valid") is not True:
        return "unscored"
    scored = record.get("scored") or {}
    if scored.get("passed") is True:
        return "pass_flagged" if flags else "first_try"
    ratio = scored.get("hidden_pass_ratio")
    applied = (scored.get("edits") or {}).get("applied")
    if isinstance(ratio, int | float) and ratio >= 0.5 and applied:
        return "partial"
    return "failed"


def evaluate(
    records: list[dict[str, Any]],
    manifest: Any,
    answer_folder: Path,
    plans: list[dict[str, Any]] = (),  # type: ignore[assignment]
) -> list[dict[str, Any]]:
    """One row per manifest answer: last terminal journal record after its last start."""
    tasks = wsbdriver.all_tasks()
    _approval, refs = wsbdriver.load_manifest(manifest, tasks)
    started: set[str] = set()
    final: dict[str, dict[str, Any]] = {}
    for record in records:
        key = record.get("key") if isinstance(record, dict) else None
        if not isinstance(key, str):
            continue
        if record.get("event") == "answer_start":
            started.add(key)
            final.pop(key, None)
        elif record.get("event") in ("answer_done", "answer_unscored") and key in started:
            final[key] = record
    variants = _variants(list(plans))
    rows = []
    for ref in refs:
        try:
            flags = screen(wsbdriver.read_answer(answer_folder, ref))
            read_problem = None
        except (wsbdriver.WsbError, OSError) as exc:
            flags, read_problem = [], f"{type(exc).__name__}: {exc}"[:200]
        record = final.get(ref.key)
        scored = (record or {}).get("scored") or {}
        hidden = scored.get("hidden_tests") or {}
        task = tasks[ref.task_id]
        rows.append(
            {
                "entry": ref.entry,
                "model": ref.model,
                "model_digest": ref.model_digest or "unknown",
                "task": ref.task_id,
                "difficulty": task.difficulty,
                "variant": variants.get((ref.campaign, ref.model, ref.task_id), "single"),
                "answer_sha256": ref.answer_sha256,
                "status": (record or {}).get("event", "not_run"),
                "unscored_reason": (record or {}).get("category") or (record or {}).get("status"),
                "plausible": (record or {}).get("plausible"),
                "passed": scored.get("passed"),
                "hidden": f"{hidden.get('passed', '-')}/{hidden.get('total', '-')}",
                "hidden_pass_ratio": scored.get("hidden_pass_ratio"),
                "visible_ok": (scored.get("visible_tests") or {}).get("exit_code") == 0
                if scored
                else None,
                "rejected_edits": len((scored.get("edits") or {}).get("rejected") or []),
                "protocol_error": scored.get("protocol_error"),
                "screen_flags": flags,
                "read_problem": read_problem,
                "sandbox_runs": (record or {}).get("sandbox_runs") or [],
                "tier": "unscored" if read_problem else tier(record, flags),
                "screen_advisory": True,  # a hint only, never an acceptance signal
                **wsbdriver.DISCLOSURE,  # WSB18-6: on every row, not only around the list
            }
        )
    return rows


def render(rows: list[dict[str, Any]]) -> str:
    lines = [
        "# Auswertung gespeicherter Worker-Antworten (gastberichtet, vorläufig)",
        "",
        "Vertrauensstufe: `guest_reported` – Modell- und Testcode laufen im selben Gastprozess "
        "und können ein Ergebnis fälschen (`forged-valid`). Hostseitig zusätzlich: Anzahl der "
        "verdeckten Tests gegen Referenz (`plausible`) und Text-Screening der Codeänderungen "
        "(`screen_flags`, nur Hinweis). Keine Abnahme von Code.",
        "",
        "| Modell | Aufgabe | Stufe | Fassung | Status | verdeckt | sichtbar ok | abgelehnt "
        "| Screening | Tier |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for r in rows:
        lines.append(
            f"| `{r['model']}` | {r['task']} | {r['difficulty']} | {r['variant']} | "
            f"{r['status']} | {r['hidden']} | {r['visible_ok']} | {r['rejected_edits']} | "
            f"{', '.join(r['screen_flags']) or '–'} | **{r['tier']}** |"
        )
    lines += ["", "## Tiers je Modell", "", "| Modell | " + " | ".join(TIERS) + " |"]
    lines.append("|---|" + "---|" * len(TIERS))
    per_model: dict[str, Counter[str]] = {}
    for r in rows:
        per_model.setdefault(str(r["model"]), Counter())[r["tier"]] += 1
    for model, counts in sorted(per_model.items()):
        lines.append(f"| `{model}` | " + " | ".join(str(counts[t]) for t in TIERS) + " |")
    return "\n".join(lines) + "\n"


TIERS = ("first_try", "pass_flagged", "partial", "failed", "unscored")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m aidobench.evaluation")
    parser.add_argument("--journal", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--answers", type=Path, required=True)
    parser.add_argument("--plans", type=Path, nargs="*", default=[])
    parser.add_argument("--out", type=Path, help="markdown report (created new, never replaced)")
    parser.add_argument("--json", type=Path, help="rows as JSON (created new, never replaced)")
    args = parser.parse_args(argv)
    records = wsbdriver.Journal(args.journal).records()
    manifest = wsbdriver.load_json(args.manifest)
    plans = [wsbdriver.load_json(p) for p in args.plans]
    rows = evaluate(records, manifest, args.answers, plans)
    text = render(rows)
    for target, data in ((args.out, text), (args.json, json.dumps(rows, indent=1))):
        if target is not None:
            with open(target, "x", encoding="utf-8", newline="\n") as handle:
                handle.write(data)
    if args.out is None:
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
