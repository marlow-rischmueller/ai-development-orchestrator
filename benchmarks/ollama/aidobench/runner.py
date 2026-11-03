"""Command line of the benchmark (``python -m aidobench <command>`` from benchmarks/ollama).

validate   check all task definitions (no network)
prepare    render every prompt and schema into a run directory (no network)
inventory  list the server's models with details (network, no generation)
run        retired: repeated calls break the one-shot rule; use ``campaign run``
campaign   init / run / status / sync of a one-shot campaign (docs/ollama/BENCHMARK_PROTOCOL.md)
score      objective scoring of all answers of a run (local tests, no network)
blind      anonymized packages for the two independent evaluators
aggregate  combine objective scores, evaluations and timings into a summary

Raw files are written once: an existing result directory is never overwritten.
"""

from __future__ import annotations

import argparse
import datetime as dt
import difflib
import json
import os
import random
import re
import sys
import tempfile
from pathlib import Path
from typing import Any

from aidobench import SUITE_VERSION
from aidobench.aggregate import recommendation_text, summarize
from aidobench.execution import SandboxUnavailable, sandbox_runner
from aidobench.ollama_client import (
    OllamaClient,
    OllamaError,
    OllamaUnavailable,
    Transport,
    is_cloud_model,
)
from aidobench.prompts import EDITABLE, render
from aidobench.protocol import apply_edits
from aidobench.scoring import parse_answer, score
from aidobench.suite import Task, load_tasks, materialize, problems, project_files, suite_digest

DEFAULT_OPTIONS = {"num_ctx": 32768, "temperature": 0.2, "top_p": 0.9}
# Tests inject a fake transport here; None = real HTTP (urllib, no system proxy).
TRANSPORT: Transport | None = None
# Builds the runner for model-written code: AIDO's verified sandbox (tests may replace it
# when the scored answers are the suite's own reference solutions).
RUNNER_FACTORY = sandbox_runner


def _now() -> str:
    return dt.datetime.now(dt.UTC).isoformat(timespec="milliseconds")


def _slug(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", text).strip("_")


def _write_new(path: Path, text: str) -> None:
    """Publish a complete file under a new name; an existing file is never overwritten.

    Written to a temporary name first and then hard-linked into place, so an interruption
    leaves either nothing or the complete file (never a partial record).
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        raise FileExistsError(path)
    temp = path.with_name(f".{path.name}.{os.getpid()}.part")
    with temp.open("x", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
        handle.flush()
        os.fsync(handle.fileno())
    try:
        os.link(temp, path)  # fails if the target exists - no overwrite
    finally:
        temp.unlink()


def _dump(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2) + "\n"


def _select(tasks: list[Task], ids: str | None) -> list[Task]:
    if not ids:
        return tasks
    wanted = set(ids.split(","))
    return [t for t in tasks if t.id in wanted]


def cmd_validate(_: argparse.Namespace) -> int:
    tasks = load_tasks()
    bad = {t.id: problems(t) for t in tasks if problems(t)}
    counts: dict[str, int] = {}
    for t in tasks:
        counts[f"{t.role}/{t.difficulty}"] = counts.get(f"{t.role}/{t.difficulty}", 0) + 1
    print(_dump({"tasks": len(tasks), "cells": counts, "problems": bad, "digest": suite_digest()}))
    return 1 if bad else 0


def cmd_prepare(args: argparse.Namespace) -> int:
    out = Path(args.out)
    for task in _select(load_tasks(), args.tasks):
        prompt, schema = render(task, numbered_files=args.numbered_files)
        base = out / "prompts" / task.id
        _write_new(base / "prompt.md", prompt)
        _write_new(base / "schema.json", _dump(schema))
        _write_new(base / "task.json", _dump(task.spec))
    _write_new(
        out / "prepared.json",
        _dump({"suite_version": SUITE_VERSION, "suite_digest": suite_digest(), "at": _now()}),
    )
    print(f"prompts written to {out / 'prompts'}")
    return 0


def cmd_inventory(args: argparse.Namespace) -> int:
    client = OllamaClient(args.endpoint, transport=TRANSPORT, timeout=60)
    models = client.models()
    details = {}
    for entry in models:
        name = entry.get("name") or entry.get("model")
        info = client.show(str(name))
        details[str(name)] = {
            "cloud": is_cloud_model(entry, info),
            "digest": entry.get("digest"),
            "size": entry.get("size"),
            "details": info.get("details"),
            "capabilities": info.get("capabilities"),
            "parameters": info.get("parameters"),
            "model_info_context_length": next(
                (
                    v
                    for k, v in (info.get("model_info") or {}).items()
                    if k.endswith("context_length")
                ),
                None,
            ),
        }
    report = {
        "endpoint": client.endpoint,
        "version": client.version(),
        "at": _now(),
        "models": details,
    }
    if args.out:
        _write_new(
            Path(args.out) / "environment" / f"inventory-{_slug(_now())}.json", _dump(report)
        )
    print(_dump(report))
    return 0


def cmd_run(_: argparse.Namespace) -> int:
    print(
        "refusing: 'run' is retired - a task may be sent to a model version only once; "
        "use 'campaign init' and 'campaign run' (docs/ollama/BENCHMARK_PROTOCOL.md)",
        file=sys.stderr,
    )
    return 2


FINAL_STATES = ("complete", "truncated", "error")


def _meta(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        return {"status": "interrupted", "error": f"unreadable record {path.name}: {exc}"}
    return data if isinstance(data, dict) else {"status": "interrupted", "error": "bad record"}


def _one(
    client: OllamaClient,
    model: str,
    task: Task,
    rep: int,
    options: dict[str, Any],
    target: Path,
    cold: bool,
) -> bool:
    """One attempt; False if the server became unreachable (recorded as interrupted)."""
    prompt, schema = render(task)
    meta: dict[str, Any] = {
        "test_id": f"{task.id}/{model}/r{rep}",
        "task": task.id,
        "role": task.role,
        "difficulty": task.difficulty,
        "kind": task.kind,
        "model": model,
        "repetition": rep,
        "options": options,
        "cold_start": cold,
        "suite_version": SUITE_VERSION,
        "started_at": _now(),
    }
    # Identity first: an attempt that dies without meta.json (crash, Ctrl+C) is still found.
    _write_new(target / "attempt.json", _dump(meta))
    _write_new(target / "prompt.md", prompt)
    started = dt.datetime.now(dt.UTC)
    try:
        before = client.loaded()
        request, result = client.chat(model, prompt, schema=schema, options=options)
    except OllamaUnavailable as exc:
        meta.update(finished_at=_now(), status="interrupted", error=str(exc))
        _write_new(target / "meta.json", _dump(meta))
        return False
    except OllamaError as exc:
        meta.update(finished_at=_now(), status="error", error=str(exc))
        _write_new(target / "meta.json", _dump(meta))
        return True
    wall = (dt.datetime.now(dt.UTC) - started).total_seconds()
    # The returned answer is saved before any optional telemetry can fail.
    _write_new(target / "request.json", _dump(request))
    _write_new(target / "response.raw.json", _dump(result.raw))
    _write_new(target / "output.md", result.content)
    if result.thinking:
        _write_new(target / "thinking.md", result.thinking)
    try:
        after: Any = client.loaded()
    except OllamaError as exc:
        after = {"error": str(exc)}
    meta.update(
        finished_at=_now(),
        wall_seconds=round(wall, 3),
        status="complete" if result.complete else "truncated",
        done_reason=result.done_reason,
        timings=result.timings,
        loaded_before=before,
        loaded_after=after,
    )
    _write_new(target / "meta.json", _dump(meta))
    return True


def _results(run: Path) -> list[tuple[Task, Path, dict[str, Any]]]:
    tasks = {t.id: t for t in load_tasks()}
    found = []
    for sample in sorted(run.glob("results/*/*/r*")):
        metas = []
        for attempt in sorted(p for p in sample.glob("a*") if p.is_dir()):
            identity = (
                _meta(attempt / "attempt.json") if (attempt / "attempt.json").is_file() else {}
            )
            if (attempt / "meta.json").is_file():
                meta = _meta(attempt / "meta.json")
                metas.append((attempt, meta if "task" in meta else {**identity, **meta}))
            elif (attempt / "attempt.json").is_file():  # ended without a record: interrupted
                metas.append(
                    (attempt, {**_meta(attempt / "attempt.json"), "status": "interrupted"})
                )
        finished = [(f, m) for f, m in metas if m.get("status") in FINAL_STATES]
        # The finished attempt counts; a sample with only interrupted attempts counts as an
        # error, so it can never silently disappear from the evaluation.
        chosen = finished[-1] if finished else (metas[-1] if metas else None)
        if chosen and chosen[1].get("task") in tasks:
            found.append((tasks[chosen[1]["task"]], chosen[0], chosen[1]))
    return found


def cmd_score(args: argparse.Namespace) -> int:
    run = Path(args.run)
    results = _results(run)
    runner = None
    if any(
        t.role == "worker" for t, _, m in results if m.get("status") in ("complete", "truncated")
    ):
        # Model-written code runs only in AIDO's verified sandbox; no host fallback.
        try:
            runner = RUNNER_FACTORY(run / "sandbox-check")
        except SandboxUnavailable as exc:
            print(f"refusing to run model-written code: {exc}", file=sys.stderr)
            return 4
    for task, folder, meta in results:
        if (folder / "objective.json").exists() or meta.get("status") not in (
            "complete",
            "truncated",
        ):
            continue
        output = (folder / "output.md").read_text(encoding="utf-8")
        objective = score(task, output, runner=runner)
        if meta.get("status") == "truncated":
            objective.update(
                passed=False, structural_ok=False, severe=True, reason="answer truncated"
            )
        _write_new(folder / "objective.json", _dump(objective))
        if task.role == "worker":
            _write_new(folder / "changes.diff", worker_diff(task, output))
    return 0


def worker_diff(task: Task, output: str) -> str:
    answer, _ = parse_answer(output)
    with tempfile.TemporaryDirectory() as tmp:
        before = project_files(materialize(task, Path(tmp) / "a"))
        root = materialize(task, Path(tmp) / "b")
        if answer:
            apply_edits(answer, root, EDITABLE, ["pyproject.toml"])
        after = project_files(root)
    lines: list[str] = []
    for path in sorted(set(before) | set(after)):
        lines += difflib.unified_diff(
            before.get(path, "").splitlines(keepends=True),
            after.get(path, "").splitlines(keepends=True),
            fromfile=f"a/{path}",
            tofile=f"b/{path}",
        )
    return "".join(lines)


def cmd_blind(args: argparse.Namespace) -> int:
    run = Path(args.run)
    items = _results(run)
    codes = list(range(1, len(items) + 1))
    random.Random(args.seed).shuffle(codes)  # noqa: S311 - anonymous order, not a secret
    mapping = {}
    for (task, folder, _meta), number in zip(items, codes, strict=True):
        code = f"B{number:03d}"
        mapping[code] = str(folder.relative_to(run).as_posix())
        base = run / "blind" / code
        _write_new(base / "task.md", task.statement)
        _write_new(base / "prompt.md", (folder / "prompt.md").read_text(encoding="utf-8"))
        output = folder / "output.md"
        _write_new(
            base / "output.md", output.read_text(encoding="utf-8") if output.exists() else ""
        )
        if (folder / "changes.diff").exists():
            _write_new(base / "changes.diff", (folder / "changes.diff").read_text(encoding="utf-8"))
        _write_new(
            base / "info.json",
            _dump({"code": code, "role": task.role, "difficulty": task.difficulty}),
        )
    _write_new(run / "blind_mapping.json", _dump(mapping))  # keep away from the evaluators
    print(f"{len(mapping)} blind packages in {run / 'blind'}")
    return 0


def _evaluation(run: Path, evaluator: str, code: str | None) -> float | None:
    if code is None:
        return None
    from aidobench.review import valid_evaluation

    path = run / "evaluations" / evaluator / f"{code}.json"
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except ValueError:
        return None
    # Invalid, mismatched or score-only records count as missing (review L11).
    return valid_evaluation(data, evaluator, code)


def cmd_aggregate(args: argparse.Namespace) -> int:
    run = Path(args.run)
    mapping_path = run / "blind_mapping.json"
    reverse = {}
    if mapping_path.exists():
        reverse = {v: k for k, v in json.loads(mapping_path.read_text(encoding="utf-8")).items()}
    rows = []
    for task, folder, meta in _results(run):
        objective_path = folder / "objective.json"
        objective = (
            json.loads(objective_path.read_text(encoding="utf-8"))
            if objective_path.exists()
            else {"score": 0, "passed": False, "severe": True}
        )
        code = reverse.get(folder.relative_to(run).as_posix())
        rows.append(
            {
                "model": meta["model"],
                "role": task.role,
                "difficulty": task.difficulty,
                "task": task.id,
                "objective": objective,
                "claude": _evaluation(run, "claude", code),
                "codex": _evaluation(run, "codex", code),
                "error": meta.get("error")
                or (None if meta.get("status") != "interrupted" else "interrupted"),
                "wall_seconds": meta.get("wall_seconds"),
                "cold_start": bool(meta.get("cold_start")),
                "tokens_per_second": (meta.get("timings") or {}).get("tokens_per_second"),
                "security_relevant": bool(task.spec["objective"].get("security_relevant")),
            }
        )
    summary = summarize(rows)
    lines = ["# Benchmark-Zusammenfassung", "", f"Erzeugt {_now()} aus {len(rows)} Läufen.", ""]
    for cell in summary["cells"]:
        lines.append(f"- **{cell['model']}** – {recommendation_text(cell)}")
    target = run / "aggregate" / f"summary-{_slug(_now())}"
    _write_new(target.with_suffix(".json"), _dump(summary))
    _write_new(target.with_suffix(".md"), "\n".join(lines) + "\n")
    print(f"summary written to {target}.md")
    return 0


LOCAL_CONFIG = Path(__file__).resolve().parents[1] / "aidobench.local.json"


def _config(path: str | None) -> dict[str, Any]:
    """Local, untracked configuration: endpoint, results folder, spool, GPU attestations."""
    source = Path(path) if path else LOCAL_CONFIG
    if not source.is_file():
        raise SystemExit(f"local configuration missing: {source} (see docs/ollama/RUNBOOK.md)")
    data = json.loads(source.read_text(encoding="utf-8"))
    for key in ("endpoint", "results_root", "spool_root"):
        if not data.get(key):
            raise SystemExit(f"local configuration lacks {key!r}")
    data["results_root"] = Path(os.path.expandvars(data["results_root"]))
    data["spool_root"] = Path(os.path.expandvars(data["spool_root"]))
    return data


def _campaign_parts(args: argparse.Namespace) -> tuple[dict[str, Any], Any, Any]:
    from aidobench.campaign import REQUEST_TIMEOUT
    from aidobench.store import ResultStore, safe_rel

    config = _config(args.config)
    safe_rel(args.id)
    store = ResultStore(config["results_root"], config["spool_root"])
    client = OllamaClient(config["endpoint"], transport=TRANSPORT, timeout=REQUEST_TIMEOUT)
    return config, store, client


def _git_commit() -> str:
    head = Path(__file__).resolve().parents[3] / ".git"
    try:
        import subprocess

        return subprocess.run(  # noqa: S603 - fixed argv, no shell
            ["git", "-C", str(head.parent), "rev-parse", "HEAD"],  # noqa: S607
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def cmd_workerv2(args: argparse.Namespace) -> int:
    """No model call and no model-written code: suite checks and the variant plan only."""
    from aidobench import workerv2
    from aidobench.execution import TrustedHostRunner

    if args.action == "validate":
        found = workerv2.validate()
        print(_dump({"suite": workerv2.SUITE_ID, "tasks": len(workerv2.load()), "problems": found}))
        return 1 if found else 0
    if args.action == "plan":
        models = [m for m in (args.models or "").split(",") if m]
        if not models:
            print("--models is required", file=sys.stderr)
            return 2
        print(_dump(workerv2.assignment(models)))
        return 0
    results = [workerv2.self_check(t, TrustedHostRunner()) for t in workerv2.load()]
    print(_dump(results))
    return 0 if all(r["ok"] for r in results) else 1


def cmd_answers(args: argparse.Namespace) -> int:
    """Stored worker answers in Windows Sandbox (``wsbdriver``). ``plan`` starts nothing;
    ``run`` needs ``--execute`` and an approval recorded in the manifest."""
    from aido.sandbox import wsb
    from aido.sandbox.wsb import WindowsSandboxLauncher, WsbError
    from aidobench import wsbdriver

    if args.action == "calibrate":  # the suite's own reference code only, on the host
        from aidobench.execution import TrustedHostRunner

        data = wsbdriver.calibrate(TrustedHostRunner())
        print(_dump(data))
        return 1 if data["problems"] else 0
    if args.action == "reference-manifest":  # trusted reference answers for the first trial
        if not (args.answers and args.tasks and args.manifest):
            print("reference-manifest needs --answers, --tasks and --manifest", file=sys.stderr)
            return 2
        data = wsbdriver.reference_manifest(Path(args.answers), args.tasks.split(","))
        with open(args.manifest, "x", encoding="utf-8") as handle:
            handle.write(_dump(data))
        print(_dump(data))
        return 0
    if args.action == "release":  # WSB18-1: the block to approve; reads files and git only
        if not args.root:
            print("release needs --root (pilot root, for the guest tools digest)", file=sys.stderr)
            return 2
        try:
            identity = wsbdriver.release_identity()
            root, tools = wsbdriver.preflight_tools(Path(args.root))
            volume = wsb.load_output_volume(root)
            if volume is None:
                raise WsbError("no output-volume.json in the pilot root (WSB18-3)")
            wsb.check_output_volume(volume)
        except (wsbdriver.DriverHalt, WsbError, OSError, ValueError) as exc:
            print(f"refusing: {type(exc).__name__}: {exc}", file=sys.stderr)
            return 2
        block = {k: identity[k] for k in ("git_sha", "digest", "python")}
        block |= {"tools_digest": tools, "output_volume": wsbdriver.output_volume_digest(volume)}
        print(_dump({"release": block, "files": identity["files"], "output_volume": volume}))
        return 0
    if args.action == "summary":  # journal (+ plans) -> pass rates; reads files only
        if not args.journal:
            print("summary needs --journal (and optionally --plans)", file=sys.stderr)
            return 2
        plans = [wsbdriver.load_json(Path(p)) for p in (args.plans or "").split(",") if p]
        records = wsbdriver.Journal(Path(args.journal)).records()
        print(_dump(wsbdriver.summary(records, plans)))
        return 0
    if args.action == "export":  # reads the result store; copies answer bytes, runs nothing
        if not (args.config and args.campaign and args.answers and args.manifest):
            print("export needs --config, --campaign, --answers and --manifest", file=sys.stderr)
            return 2
        from aidobench.store import ResultStore, safe_rel

        config = _config(args.config)
        safe_rel(args.campaign)
        store = ResultStore(config["results_root"], config["spool_root"])
        try:
            # WSB17-3: the manifest is reserved (created empty, exclusively) before any
            # answer file is written; a failed export removes only this empty reservation.
            manifest_handle = open(args.manifest, "x", encoding="utf-8")  # noqa: SIM115
        except OSError as exc:
            print(f"refusing: manifest: {type(exc).__name__}: {exc}", file=sys.stderr)
            return 2
        written = False
        try:
            with manifest_handle:
                try:
                    data = wsbdriver.export_campaign(store, args.campaign, Path(args.answers))
                except (wsbdriver.ManifestError, WsbError, OSError) as exc:
                    print(f"refusing: {type(exc).__name__}: {exc}", file=sys.stderr)
                    return 2
                manifest_handle.write(_dump(data["manifest"]))
                written = True
        finally:
            if not written:  # any failure, also an interrupt (SUB-L1): drop our reservation
                Path(args.manifest).unlink(missing_ok=True)
        print(_dump({"answers": len(data["manifest"]["answers"]), "skipped": data["skipped"]}))
        return 0
    if not (args.manifest and args.answers):
        print("plan/run need --manifest and --answers", file=sys.stderr)
        return 2
    try:
        manifest = wsbdriver.load_json(Path(args.manifest))
        if args.action == "plan":
            data = wsbdriver.plan(manifest, Path(args.answers))
            print(_dump(data))
            return 0 if data["ok"] else 1
        if not (args.root and args.journal):
            print("run needs --root and --journal", file=sys.stderr)
            return 2
        data = wsbdriver.run_series(
            manifest,
            answer_folder=Path(args.answers),
            root=Path(args.root),
            journal=wsbdriver.Journal(Path(args.journal)),
            launcher=WindowsSandboxLauncher(),
            execute=args.execute,
            acknowledge_halt=args.acknowledge_halt,
            retry_unscored=args.retry_unscored,
        )
    except (wsbdriver.DriverHalt, wsbdriver.ManifestError, WsbError, OSError, ValueError) as exc:
        print(f"refusing: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    print(_dump(data))
    return 1 if data["halted"] else 0


def cmd_campaign(args: argparse.Namespace) -> int:
    from aidobench import report
    from aidobench.campaign import Runner, build_plan
    from aidobench.store import dump

    config, store, client = _campaign_parts(args)
    base = f"campaigns/{args.id}"
    if args.action == "init":
        store.check_writable()
        if store.exists(f"{base}/plan.json"):
            print(f"campaign {args.id} exists; its plan is frozen", file=sys.stderr)
            return 1
        hybrid_tasks = None
        focused_tasks = None
        selected = [t for t in (args.tasks or "").split(",") if t]
        if args.hybrid and args.suite:
            print("--hybrid and --suite exclude each other", file=sys.stderr)
            return 2
        if args.hybrid:
            hybrid_tasks = selected
        elif args.suite:
            focused_tasks = selected
        elif args.tasks:
            print("--tasks is only valid with --hybrid or --suite", file=sys.stderr)
            return 2
        try:
            plan, environment = build_plan(
                client,
                args.id,
                [m for m in (args.models or "").split(",") if m],
                include_new=args.include_new,
                hardware_note=args.hardware_note or config.get("hardware_note", ""),
                git_commit=_git_commit(),
                hybrid_tasks=hybrid_tasks,
                focused_suite=args.suite,
                focused_tasks=focused_tasks,
            )
        except ValueError as exc:
            print(f"refusing: {exc}", file=sys.stderr)
            return 2
        if hybrid_tasks is not None or focused_tasks is not None:  # the one-shot rule
            used = [
                f"{m['tag']}/{t}"
                for m in plan["models"]
                if m.get("state") == "READY"
                for t in plan["hybrid_tasks" if hybrid_tasks is not None else "focused_tasks"]
                if store.claim_of(m["digest"], t) is not None
            ]
            if used:
                print(f"refusing: already measured: {', '.join(used)}", file=sys.stderr)
                return 2
        store.put(f"{base}/plan.json", dump(plan))
        store.put(f"{base}/environment.json", dump(environment))
        for model in plan["models"]:
            print(f"{model['index']:>2} {model['tag']:<40} {model['state']}")
        return 0
    plan = store.read_json(f"{base}/plan.json")
    if not isinstance(plan, dict):
        print(f"campaign {args.id} has no plan (run 'campaign init' first)", file=sys.stderr)
        return 1
    stop_files = [store.root / base / "STOP", store.spool / base / "STOP"]

    def log(text: str) -> None:
        print(f"{_now()} {text}", flush=True)

    runner = Runner(
        store,
        client,
        plan,
        log=log,
        stop_requested=lambda: any(p.exists() for p in stop_files),
        attestations={k: list(v) for k, v in (config.get("gpu_attestations") or {}).items()},
        max_wait_seconds=float(args.max_wait_minutes) * 60,
    )
    if args.action == "run":
        if not args.confirm_model_calls:
            print("refusing: model calls need --confirm-model-calls", file=sys.stderr)
            return 2
        local = store.spool / base
        local.mkdir(parents=True, exist_ok=True)
        (local / "runner.pid").write_text(str(os.getpid()), encoding="utf-8")
        log(f"campaign {args.id}: pid {os.getpid()}, harness {plan['harness_digest'][:12]}")
        code = runner.run()
        log(f"campaign {args.id}: exit {code}")
        return code
    if args.action == "sync":
        print(_dump(store.sync()))
        return 0
    if args.action in ("blind", "handoff", "export"):
        from aidobench import review

        if args.action == "blind":
            print(_dump({"new_packages": review.blind(runner)}))
        elif args.action == "handoff":
            print(_dump({"written": review.handoff(runner)}))
        else:
            try:
                data = review.export(runner)
            except ValueError as exc:
                print(f"refusing: {exc}", file=sys.stderr)
                return 2
            if args.out:
                Path(args.out).write_text(_dump(data), encoding="utf-8", newline="\n")
            print(_dump({"assessments": len(data["assessments"])}))
        return 0
    if args.current:
        text = report.current_status(runner)
        runner.store.replace(f"{base}/AKTUELLER_STAND.md", text)
        runner.store.replace("AKTUELLER_STAND.md", text)
        print(f"AKTUELLER_STAND.md updated ({len(text)} characters)")
        return 0
    text = report.markdown(runner, public=bool(args.public))
    if args.public:
        Path(args.public).write_text(text, encoding="utf-8", newline="\n")
    else:
        store.put(f"{base}/summaries/status-{_slug(_now())}.md", text)
    print(text)
    return 0


def cmd_evalround(args: argparse.Namespace) -> int:
    from aidobench import evalround
    from aidobench.store import ResultStore, safe_rel

    config = _config(args.config)
    safe_rel(args.id)
    store = ResultStore(config["results_root"], config["spool_root"])
    try:
        if args.action == "init":
            store.check_writable()
            campaigns = [c for c in (args.campaigns or "").split(",") if c]
            for cid in campaigns:
                safe_rel(cid)
            data: Any = evalround.init(store, args.id, campaigns, block_size=args.block_size)
        elif args.action == "status":
            data = {e: evalround.write_progress(store, args.id, e) for e in evalround.EVALUATORS}
        elif args.action == "ingest":
            if not args.file or not args.evaluator:
                print("ingest needs --evaluator and --file", file=sys.stderr)
                return 2
            text = Path(args.file).read_text(encoding="utf-8")
            data = evalround.ingest(store, args.id, args.evaluator, text)
        else:
            data = evalround.collect(store, args.id)
    except ValueError as exc:
        print(f"refusing: {exc}", file=sys.stderr)
        return 2
    print(_dump(data))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="aidobench", description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("validate").set_defaults(func=cmd_validate)
    p = sub.add_parser("prepare")
    p.add_argument("--out", required=True)
    p.add_argument("--tasks")
    p.add_argument("--numbered-files", action="store_true")
    p.set_defaults(func=cmd_prepare)
    p = sub.add_parser("inventory")
    p.add_argument("--endpoint", required=True)
    p.add_argument("--out")
    p.set_defaults(func=cmd_inventory)
    p = sub.add_parser("run")
    p.set_defaults(func=cmd_run)
    p = sub.add_parser("campaign")
    p.add_argument(
        "action", choices=("init", "run", "status", "sync", "blind", "handoff", "export")
    )
    p.add_argument(
        "--out", help="export: file for the assessments (for aido ollama import-assessments)"
    )
    p.add_argument("--id", required=True)
    p.add_argument("--config")
    p.add_argument("--models", help="comma-separated tags in plan order (init)")
    p.add_argument("--include-new", action="store_true", help="add other local models (init)")
    p.add_argument(
        "--hybrid",
        action="store_true",
        help="init: separate hybrid (CPU+GPU) short test in profile H - explicit approval only",
    )
    p.add_argument("--tasks", help="hybrid/focused init: comma-separated task ids")
    p.add_argument(
        "--suite",
        help="init: focused GPU campaign (profile A) over suites/<id> - explicit approval only",
    )
    p.add_argument("--hardware-note")
    p.add_argument("--max-wait-minutes", type=float, default=360)
    p.add_argument("--public", help="write the data-poor status (no paths) to this file")
    p.add_argument(
        "--current",
        action="store_true",
        help="status: replace AKTUELLER_STAND.md in the results folder (text + tables)",
    )
    p.add_argument("--confirm-model-calls", action="store_true")
    p.set_defaults(func=cmd_campaign)
    p = sub.add_parser("workerv2", help="worker stage 2: validate, plan variants, self-check")
    p.add_argument("action", choices=("validate", "plan", "self-check"))
    p.add_argument("--models", help="plan: comma-separated model tags in plan order")
    p.set_defaults(func=cmd_workerv2)
    p = sub.add_parser("answers", help="stored worker answers in Windows Sandbox (approval only)")
    p.add_argument(
        "action",
        choices=("plan", "run", "calibrate", "reference-manifest", "export", "summary", "release"),
    )
    p.add_argument("--plans", help="summary: comma-separated campaign plan.json files")
    p.add_argument("--config", help="export: aidobench.local.json (results root)")
    p.add_argument("--campaign", help="export: campaign id whose worker answers are exported")
    p.add_argument("--tasks", help="reference-manifest: comma-separated worker task ids")
    p.add_argument("--manifest", help="answer manifest (schema 1)")
    p.add_argument("--answers", help="local import folder with the answer files")
    p.add_argument("--root", help="run: Windows Sandbox pilot root")
    p.add_argument("--journal", help="run: append-only journal file (outside the pilot root)")
    p.add_argument("--execute", action="store_true", help="run: really start sandboxes")
    p.add_argument("--acknowledge-halt", action="store_true")
    p.add_argument(
        "--retry-unscored", action="store_true", help="run: run unscored answers once more"
    )
    p.set_defaults(func=cmd_answers)
    p = sub.add_parser("evalround", help="blind evaluation round across campaigns")
    p.add_argument("action", choices=("init", "status", "ingest", "collect"))
    p.add_argument("--id", required=True)
    p.add_argument("--config")
    p.add_argument("--campaigns", help="init: comma-separated campaign ids (first wins)")
    p.add_argument("--block-size", type=int, default=12)
    p.add_argument("--evaluator", choices=("claude", "codex"))
    p.add_argument("--file", help="ingest: answer file of the evaluator")
    p.set_defaults(func=cmd_evalround)
    for name, func in (("score", cmd_score), ("blind", cmd_blind), ("aggregate", cmd_aggregate)):
        p = sub.add_parser(name)
        p.add_argument("--run", required=True)
        p.add_argument("--seed", type=int, default=7)
        p.set_defaults(func=func)
    args = parser.parse_args(argv)
    return int(args.func(args))
