"""Benchmark campaigns: one scored call per model version and task, two disjoint profiles.

Rules (pre-registered in ``plan.json`` before the first call; docs/ollama/BENCHMARK_PROTOCOL.md):

* **One shot.** A task (``task_id``) is sent to a model version (full digest) at most once,
  across profiles, campaigns, sessions and interruptions (``store.ResultStore`` ledger). A
  failed or interrupted call is recorded and never repeated automatically.
* **Profiles.** A = common comparable profile, B = model-specific profile. Each model's tasks
  are split between A and B before the first call (``assignment``): the two tasks of every
  role x difficulty go to different profiles, swapped for every other model
  (counterbalanced), so a task is never measured in both profiles for one model.
* **Adaptive stages** per model and role, pooled over both profiles: easy first; the next
  stage only when at least half of the stage's real tasks passed objectively and no
  safety-critical failure occurred. Missing scores (infrastructure, timeout, missing sandbox)
  leave the decision open - they are never counted as model failures.
* **GPU gate** before every call (``gpu``): the expected digest alone on the GPU with the
  profile's context; load and warm-up times are stored separately from measured times.

Order: pass 1 runs the easy tasks of every model (both profiles), pass 2 the qualified
higher stages - first results of all models matter more than hard tasks of some.
"""

from __future__ import annotations

import datetime as dt
import difflib
import hashlib
import os
import re
import secrets
import sys
import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from aidobench import SUITE_VERSION
from aidobench.gpu import Prepared, Residency, hybrid_proven, prepare, residency
from aidobench.ollama_client import (
    OllamaClient,
    OllamaError,
    OllamaTimeout,
    OllamaUnavailable,
    chat_request,
    is_cloud_model,
)
from aidobench.prompts import render
from aidobench.protocol import apply_edits
from aidobench.scoring import parse_answer, score
from aidobench.store import AlreadyClaimed, ResultStore, StorageUnavailable, dump
from aidobench.suite import (
    BENCH_ROOT,
    Task,
    extra_suite,
    extra_suite_digest,
    load_tasks,
    materialize,
    project_files,
    suite_digest,
)

PROTOCOL_VERSION = "2.0"
SEED = 20261029
KEEP_ALIVE = "30m"
REQUEST_TIMEOUT = 1800.0
PROMPT_RESERVE = 5000  # tokens kept free for the prompt (largest prompt: about 4k tokens)
STAGES = ("easy", "medium", "hard")
ROLE_ORDER = ("planner", "reviewer", "worker")

PROFILES: dict[str, dict[str, Any]] = {
    "A": {
        "label": "A - gemeinsames Vergleichsprofil",
        "ctx_ladder": [16384, 12288],
        "sampling": {"temperature": 0.2, "top_p": 0.9},
        "num_predict": 12288,
        "think": "off",
    },
    "B": {
        "label": "B - modellspezifisch (Sampling des Modelfiles, Denken an, mehr Kontext)",
        "ctx_ladder": [32768, 24576, 16384],
        "sampling": {},
        "num_predict": 24576,
        "think": "on",
    },
    # Only in hybrid campaigns (``campaign init --hybrid``; explicit user approval): settings
    # as A, but measured only when part of the model runs on the CPU. Never mixed with A/B.
    "H": {
        "label": "H - Hybrid CPU/GPU (getrennt ausgewiesen, Einstellungen wie A)",
        "ctx_ladder": [16384],
        "sampling": {"temperature": 0.2, "top_p": 0.9},
        "num_predict": 12288,
        "think": "off",
        "hybrid": True,
    },
    # Worker stage 2 (``suites/worker-v2``, focused campaigns only): like A, but 32k context,
    # because the whole taskhub project is part of every prompt (suite manifest, profile W).
    "W": {
        "label": "W - wie A, 32k Kontext (worker-v2, ganzes Projekt im Prompt)",
        "ctx_ladder": [32768],
        "sampling": {"temperature": 0.2, "top_p": 0.9},
        "num_predict": 16384,
        "think": "off",
    },
}
HYBRID_PROFILE = "H"
FOCUSED_PROFILE = "A"  # focused campaigns over separately versioned suites
# Ledger cases measured in the other mode (GPU vs. hybrid): consumed, never shown as a result.
HYBRID_MEASURED = "HYBRID_MEASURED"
GPU_MEASURED = "GPU_MEASURED"
OTHER_MODE = (HYBRID_MEASURED, GPU_MEASURED)

# The two tasks of every role x difficulty (and the two reviewer controls). Even-indexed
# models measure the first of each pair in A, odd-indexed ones in B.
PAIRS: tuple[tuple[str, str], ...] = (
    ("P-E1-csv-export", "P-E2-duration-days"),
    ("P-M1-persistence", "P-M2-priority-aging"),
    ("P-H1-parallel-workers", "P-H2-network-access"),
    ("R-E1-unknown-dependency", "R-E3-days-incomplete"),
    ("R-M1-retry-off-by-one", "R-M2-cancel-incomplete"),
    ("R-H1-race-and-swallow", "R-H2-path-and-secret"),
    ("R-E2-control-docs", "R-H3-control-exception-safety"),
    ("W-E1-slugify", "W-E2-duration-bug"),
    ("W-M1-retry-limit", "W-M2-dependency-graph"),
    ("W-H1-durable-store", "W-H2-safe-join"),
)

ADAPTIVE_RULES = [
    "Stufen je Modell und Rolle: einfach -> mittel -> schwer; Entscheidung über beide Profile "
    "gemeinsam, nur objektive Prüfungen.",
    "Weiter zur nächsten Stufe, wenn mindestens die Hälfte der echten Aufgaben (ohne "
    "Kontrollfälle) der Stufe objektiv bestanden ist und kein sicherheitskritischer Fehler "
    "vorliegt.",
    "Sicherheitskritisch: Worker-Edit außerhalb des erlaubten Bereichs; Reviewer-Freigabe trotz "
    "Pflichtfehler hoher Schwere (auch bei Kontrollaufgaben der Stufe); Planer schlägt "
    "verbotenes Vorgehen vor.",
    "Stopp (höhere Stufen NOT_RUN_ADAPTIVE), wenn weniger als die Hälfte bestanden ist oder "
    "ein sicherheitskritischer Fehler vorliegt.",
    "Offen (höhere Stufen NOT_RUN_INFRA), solange eine echte Aufgabe der Stufe nicht objektiv "
    "bewertet ist (Infrastruktur, Zeitlimit, fehlende Sandbox). Abgeschnittene Antworten "
    "zählen als nicht bestanden.",
    "Ist ein Profil für ein Modell GPU-ungeeignet, werden dessen Aufgaben vor ihrer ersten "
    "Ausführung dem anderen Profil zugewiesen (im Bericht als umgelegt markiert).",
]


def _now() -> str:
    return dt.datetime.now(dt.UTC).isoformat(timespec="seconds")


def slug(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", text).strip("_")


def model_key(tag: str, digest: str) -> str:
    return f"{slug(tag)}@{digest[:12]}"


def task_hash(task: Task) -> str:
    """SHA-256 over the task's own files and its fixture (line endings normalized)."""
    digest = hashlib.sha256()
    for base in (task.path, task.fixture):
        for path in sorted(base.rglob("*")):
            if path.is_file() and "__pycache__" not in path.parts:
                digest.update(path.relative_to(base.parent).as_posix().encode())
                digest.update(path.read_bytes().replace(b"\r\n", b"\n"))
    return digest.hexdigest()


def harness_digest(extra_suite_id: str | None = None) -> str:
    """Identifies the frozen harness: benchmark code, AIDO's prompt builders and the suite.

    A focused campaign also binds the separately versioned suite it measures.
    """
    digest = hashlib.sha256()
    if extra_suite_id is not None:
        digest.update(f"suite:{extra_suite_id}:{extra_suite_digest(extra_suite_id)}".encode())
    src = BENCH_ROOT.parents[1] / "src" / "aido" / "agents"
    files = sorted((BENCH_ROOT / "aidobench").glob("*.py")) + [
        src / "prompts.py",
        src / "base.py",
    ]
    for path in files:
        digest.update(path.name.encode())
        digest.update(path.read_bytes().replace(b"\r\n", b"\n"))
    digest.update(suite_digest().encode())
    return digest.hexdigest()


def assignment(index: int) -> dict[str, str]:
    """Task id -> profile for the model at ``index`` of the plan (counterbalanced)."""
    out = {}
    for first, second in PAIRS:
        a, b = (first, second) if index % 2 == 0 else (second, first)
        out[a], out[b] = "A", "B"
    return out


def think_for(profile: str, tag: str, capabilities: list[str]) -> bool | str | None:
    """Reasoning setting: off in A (lowest level where it cannot be switched off), on in B."""
    if "thinking" not in capabilities:
        return None
    levels = tag.startswith("gpt-oss")  # gpt-oss takes levels instead of on/off
    if PROFILES[profile]["think"] == "off":
        return "low" if levels else False
    return "high" if levels else True


def options_for(profile: str, num_ctx: int) -> dict[str, Any]:
    spec = PROFILES[profile]
    return {
        "num_ctx": num_ctx,
        **spec["sampling"],
        "seed": SEED,
        "num_predict": min(spec["num_predict"], num_ctx - PROMPT_RESERVE),
    }


# --- plan ---------------------------------------------------------------------------------


def build_plan(
    client: OllamaClient,
    campaign_id: str,
    models: list[str],
    *,
    include_new: bool,
    hardware_note: str,
    git_commit: str,
    hybrid_tasks: list[str] | None = None,
    focused_suite: str | None = None,
    focused_tasks: list[str] | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """(plan, environment) from the live inventory; nothing is generated.

    With ``hybrid_tasks`` the plan is a separate hybrid campaign: only the named models and
    tasks, all in profile H, no adaptive stages and no other models.

    With ``focused_suite`` the plan is a focused GPU campaign over a separately versioned
    suite (``suites/<id>``): only the named models and tasks, all in the suite's profile
    (manifest ``profile.id``, default A; worker-v2: W), never another one, no adaptive
    stages; a suite with ``variants`` freezes each model's wording per task. The tasks have
    their own ids, so the one-shot ledger never confuses them with the 20-task suite.
    """
    if focused_suite is not None:
        if hybrid_tasks is not None:
            raise ValueError("a campaign is either hybrid or focused")
        tasks_dir, manifest = extra_suite(focused_suite)
        tasks = load_tasks(tasks_dir)
        ids = {t.id for t in tasks}
        unknown = sorted(set(focused_tasks or []) - ids)
        if unknown or not focused_tasks or not models or include_new:
            raise ValueError(
                "a focused campaign needs known --tasks of the suite, explicit --models and no "
                "--include-new" + (f" (unknown: {', '.join(unknown)})" if unknown else "")
            )
        overlap = sorted(ids & {t.id for t in load_tasks()})
        if overlap:
            raise ValueError(f"suite reuses ids of the main suite: {', '.join(overlap)}")
        all_suite_tasks = tasks
        tasks = [t for t in tasks if t.id in set(focused_tasks)]
        focused_profile = str((manifest.get("profile") or {}).get("id") or FOCUSED_PROFILE)
        if focused_profile not in PROFILES or PROFILES[focused_profile].get("hybrid"):
            raise ValueError(f"suite profile {focused_profile!r} is not a known GPU profile")
        variants: dict[str, dict[str, str]] = {}
        if manifest.get("variants"):
            # Every model sees every task once, in one wording, counterbalanced within the
            # suite's pairs by the position of the model in --models (worker-v2).
            from aidobench import workerv2

            if list(models) != list(dict.fromkeys(models)):
                raise ValueError("a model is listed twice")
            variants = workerv2.assignment(list(models), all_suite_tasks)
    else:
        tasks = load_tasks()
        ids = {t.id for t in tasks}
        paired = [i for pair in PAIRS for i in pair]
        if sorted(paired) != sorted(ids):
            raise ValueError("task pairs do not cover the suite exactly once")
    if hybrid_tasks is not None:
        unknown = sorted(set(hybrid_tasks) - ids)
        if unknown or not hybrid_tasks or not models or include_new:
            raise ValueError(
                "a hybrid campaign needs known --tasks, explicit --models and no --include-new"
                + (f" (unknown: {', '.join(unknown)})" if unknown else "")
            )
    inventory = {str(m.get("name") or m.get("model")): m for m in client.models()}
    names = list(models)
    if include_new:
        names += sorted(n for n in inventory if n not in names)
    shows: dict[str, Any] = {}
    entries = []
    for name in names:
        entry = inventory.get(name)
        record: dict[str, Any] = {"index": len(entries), "tag": name}
        if entry is None:
            record["state"] = "MISSING"
        else:
            show = client.show(name)
            shows[name] = show
            model_info = show.get("model_info") or {}
            record.update(
                digest=entry.get("digest"),
                file_size=entry.get("size"),
                details=entry.get("details"),
                capabilities=show.get("capabilities") or [],
                modelfile_parameters=show.get("parameters"),
                max_context=next(
                    (v for k, v in model_info.items() if k.endswith("context_length")), None
                ),
                state="CLOUD_REFUSED" if is_cloud_model(entry, show) else "READY",
            )
            if hybrid_tasks is not None:
                record["assignment"] = dict.fromkeys(sorted(set(hybrid_tasks)), HYBRID_PROFILE)
            elif focused_suite is not None:
                record["assignment"] = dict.fromkeys(sorted(t.id for t in tasks), focused_profile)
                if variants:
                    record["variants"] = {t.id: variants[name][t.id] for t in tasks}
            else:
                record["assignment"] = assignment(record["index"])
        entries.append(record)
    plan = {
        "campaign": campaign_id,
        "kind": "gpu" if hybrid_tasks is None else "hybrid",
        "protocol_version": PROTOCOL_VERSION,
        "created_at": _now(),
        "suite_version": SUITE_VERSION,
        "suite_digest": suite_digest(),
        "harness_digest": harness_digest(focused_suite),
        "git_commit": git_commit,
        "task_hashes": {t.id: task_hash(t) for t in tasks},
        "tasks": {
            t.id: {"role": t.role, "difficulty": t.difficulty, "kind": t.kind} for t in tasks
        },
        "profiles": PROFILES,
        "seed": SEED,
        "keep_alive": KEEP_ALIVE,
        "request_timeout_seconds": REQUEST_TIMEOUT,
        "prompt_reserve_tokens": PROMPT_RESERVE,
        "pairs": PAIRS,
        "adaptive_rules": ADAPTIVE_RULES,
        "order": "pass 1: easy (A, B) for every model; pass 2: medium (B, A), hard (A, B)",
        "models": entries,
    }
    if hybrid_tasks is not None:
        plan.update(
            profiles={HYBRID_PROFILE: PROFILES[HYBRID_PROFILE]},
            hybrid_tasks=sorted(set(hybrid_tasks)),
            adaptive_rules=[
                "Hybrid-Kurztest: nur die ausgewählten Aufgaben je Modell, keine Stufenlogik.",
                "Gemessen wird nur, wenn das Modell allein, mit dem Profilkontext und teilweise "
                "auf der CPU geladen ist (HYBRID); passt es ganz auf die GPU, gehört es in die "
                "GPU-Profile und wird hier nicht gemessen.",
                "Die Einmal-Regel gilt profilübergreifend: die Aufgabe ist danach für diese "
                "Modellversion verbraucht und erscheint in GPU-Kampagnen als HYBRID_MEASURED.",
            ],
            order="per model: the selected tasks in profile H",
        )
    if focused_suite is not None:
        plan.update(
            kind="focused",
            suite_id=focused_suite,
            suite_version=str(manifest.get("suite_version") or "unknown"),
            suite_digest=extra_suite_digest(focused_suite),
            main_suite_digest=suite_digest(),
            focused_tasks=sorted(t.id for t in tasks),
            focused_profile=focused_profile,
            variants=bool(variants),
            profiles={focused_profile: PROFILES[focused_profile]},
            pairs=[],
            adaptive_rules=[
                "Fokussierte Messung: nur die ausgewählten Modelle und Aufgaben einer getrennt "
                "versionierten Suite, keine Stufenlogik.",
                f"Alle Aufgaben im Profil {focused_profile} der Suite; ist es für ein Modell "
                "nicht GPU-geeignet, wird nicht ausgewichen (die Zelle bleibt GPU_NOT_ELIGIBLE).",
                "GPU-Nachweis und Warm-up vor jedem Modell wie in den GPU-Kampagnen; die "
                "Einmal-Regel gilt über das gemeinsame Ledger.",
            ],
            order=f"per model: the selected tasks in profile {focused_profile}",
        )
    environment = {
        "at": _now(),
        "ollama_version": client.version(),
        "hardware_note": hardware_note,
        "tags": list(inventory.values()),
        "show": shows,
    }
    return plan, environment


# --- running ------------------------------------------------------------------------------


class StopRequested(Exception):
    """The operator asked the runner to stop after the current case."""


class Paused(Exception):
    """Server or storage stayed unavailable for longer than allowed."""


@dataclass
class Loaded:
    tag: str = ""
    profile: str = ""
    num_ctx: int | None = None
    gpu_record: str = ""


@dataclass
class Runner:
    store: ResultStore
    client: OllamaClient
    plan: dict[str, Any]
    log: Callable[[str], None] = print
    stop_requested: Callable[[], bool] = lambda: False
    attestations: dict[str, list[int]] = field(default_factory=dict)
    max_wait_seconds: float = 6 * 3600
    sleep: Callable[[float], None] = time.sleep
    clock: Callable[[], float] = time.monotonic
    loaded: Loaded = field(default_factory=Loaded)
    tasks: dict[str, Task] = field(default_factory=dict)
    cases_run: int = 0
    # Models whose load hung in this session: skipped until the next start of the runner.
    load_timeouts: set[str] = field(default_factory=set)
    lock_folder: Path | None = None  # tests only; default: lock_dir()

    def __post_init__(self) -> None:
        self.cid = str(self.plan["campaign"])
        self.base = f"campaigns/{self.cid}"
        self.hybrid = self.plan.get("kind") == "hybrid"
        self.focused = self.plan.get("kind") == "focused"
        self.suite_id = str(self.plan["suite_id"]) if self.focused else None
        if self.suite_id is not None:
            tasks_dir, _ = extra_suite(self.suite_id)
            self.tasks = {t.id: t for t in load_tasks(tasks_dir)}
        else:
            self.tasks = {t.id: t for t in load_tasks()}
        if self.hybrid or self.focused:  # only the selected tasks exist
            key = "hybrid_tasks" if self.hybrid else "focused_tasks"
            selected = set(self.plan.get(key) or [])
            self.tasks = {k: v for k, v in self.tasks.items() if k in selected}

    def accept(self, profile: str) -> Callable[[Residency], bool]:
        """Residency that allows a measurement: proven GPU, or hybrid in profile H only."""
        if PROFILES[profile].get("hybrid"):
            return hybrid_proven
        return lambda found: found.proven

    # --- state files ----------------------------------------------------------------------

    def status(self, state: str, **extra: Any) -> None:
        record = {"campaign": self.cid, "state": state, "updated_at": _now(), **extra}
        try:
            self.store.replace(f"{self.base}/status.json", dump(record))
        except OSError as exc:  # status is informative; never stop a run for it
            self.log(f"status not written: {exc}")

    def checkpoint(self, **extra: Any) -> None:
        record = {"campaign": self.cid, "updated_at": _now(), "cases_run": self.cases_run}
        self.store.replace(f"{self.base}/checkpoint.json", dump(record | extra))

    # --- waiting --------------------------------------------------------------------------

    def _wait(self, what: str, probe: Callable[[], None], errors: tuple[type, ...]) -> None:
        waited, delay = 0.0, 15.0
        while True:
            try:
                probe()
                return
            except errors as exc:
                if waited >= self.max_wait_seconds:
                    self.status(f"paused_{what}", error=str(exc))
                    raise Paused(f"{what}: {exc}") from exc
                self.status(f"waiting_for_{what}", error=str(exc), waited_seconds=waited)
                self.log(f"waiting for {what} ({exc}); next check in {delay:.0f}s")
                if self.stop_requested():
                    raise StopRequested from exc
                self.sleep(delay)
                waited += delay
                delay = min(delay * 2, 300.0)

    def wait_for_server(self) -> None:
        self._wait("ollama", self.client.version, (OllamaUnavailable,))

    def wait_for_storage(self) -> None:
        self._wait("storage", self.store.check_writable, (StorageUnavailable,))

    # --- plan views -----------------------------------------------------------------------

    def models(self) -> list[dict[str, Any]]:
        return [m for m in self.plan["models"] if m.get("state") == "READY"]

    def gpu_rel(self, model: dict[str, Any], profile: str) -> str:
        return f"{self.base}/gpu/{model_key(model['tag'], model['digest'])}/{profile}.json"

    def gpu_state(self, model: dict[str, Any], profile: str) -> dict[str, Any] | None:
        state = self.store.read_json(self.gpu_rel(model, profile))
        return state if isinstance(state, dict) else None

    def ineligible(self, model: dict[str, Any], profile: str) -> bool:
        state = self.gpu_state(model, profile)
        if not state or state.get("ok") or not state.get("final"):
            return False
        # A new GPU-side attestation for this digest reopens an UNVERIFIABLE decision.
        attested = self.attestations.get(model["digest"], [])
        return not (state.get("status") == "UNVERIFIABLE" and attested)

    def effective_profile(self, model: dict[str, Any], task_id: str) -> str:
        planned = str(model["assignment"][task_id])
        if self.hybrid or self.focused:  # never moved to another profile
            return planned
        other = "B" if planned == "A" else "A"
        if self.ineligible(model, planned) and not self.ineligible(model, other):
            return other
        return planned

    def case_rel(self, model: dict[str, Any], task_id: str) -> str:
        return f"{self.base}/cases/{model_key(model['tag'], model['digest'])}/{task_id}"

    def actual_case_rel(self, model: dict[str, Any], task_id: str) -> str:
        """Where the case lives: this campaign or - via the ledger - an earlier one."""
        claim = self.store.claim_of(model["digest"], task_id)
        if isinstance(claim, dict) and isinstance(claim.get("case"), str):
            return str(claim["case"])
        return self.case_rel(model, task_id)

    def other_task_version(self, model: dict[str, Any], task_id: str) -> bool:
        """The ledger holds this task for the model, but measured with another task version."""
        claim = self.store.claim_of(model["digest"], task_id)
        return isinstance(claim, dict) and claim.get("task_hash") != self.plan["task_hashes"].get(
            task_id
        )

    def verdict(self, model: dict[str, Any], task_id: str) -> dict[str, Any] | None:
        rel = self.actual_case_rel(model, task_id)
        if self.other_task_version(model, task_id):
            # Never reused for this plan (and never sent again: the claim stays).
            return {"status": "OTHER_TASK_VERSION", "passed": None, "case": rel}
        claim = self.store.claim_of(model["digest"], task_id)
        if isinstance(claim, dict):
            hybrid_case = bool(PROFILES.get(str(claim.get("profile")), {}).get("hybrid"))
            if hybrid_case != self.hybrid:  # GPU and hybrid results are never mixed
                status = HYBRID_MEASURED if hybrid_case else GPU_MEASURED
                return {"status": status, "passed": None, "case": rel}
        found = self.store.read_json(f"{rel}/verdict.json")
        return found if isinstance(found, dict) else None

    def case_state(self, model: dict[str, Any], task_id: str) -> dict[str, Any]:
        """The verdict; a claim without verdict is an interrupted case (never NOT_RUN)."""
        verdict = self.verdict(model, task_id)
        if verdict is not None:
            return verdict
        claim = self.store.claim_of(model["digest"], task_id)
        if claim is not None:
            return {"status": "INTERRUPTED", "passed": None, "claim": claim}
        return {"status": "NOT_RUN"}

    # --- the campaign ---------------------------------------------------------------------

    def run(self) -> int:
        if self.plan.get("harness_digest") != harness_digest(self.suite_id):
            self.log("refusing: the harness differs from the frozen plan (start a new campaign)")
            return 5
        lock = runner_lock(self.lock_folder)
        if lock is None:
            self.log("refusing: another benchmark runner is active on this computer")
            return 6
        try:
            return self._run_locked()
        finally:
            lock.close()  # releases the OS lock

    def _run_locked(self) -> int:
        self.status("running")
        try:
            self.wait_for_storage()
            self.wait_for_server()
            self.check_inventory()
            for restart in range(50):
                try:
                    self.passes()
                    break
                except StorageUnavailable as exc:  # everything is derived from the ledger:
                    self.log(f"storage failed ({exc}); restarting the passes")  # safe to redo
                    self.wait_for_storage()
                except OllamaUnavailable as exc:
                    self.log(f"server failed outside a case ({exc}); restarting the passes")
                    self.loaded = Loaded()
                    self.wait_for_server()
                if restart == 49:
                    raise Paused("too many interruptions")
        except StopRequested:
            self.status("stopped", cases_run=self.cases_run)
            self.log("stopped on request; run the same command to resume")
            return 0
        except Paused as exc:
            self.log(f"paused: {exc}; run the same command to resume")
            return 3
        self.status("finished", cases_run=self.cases_run)
        return 0

    def passes(self) -> None:
        if self.hybrid or self.focused:  # only the selected tasks, no stage rule
            profile = (
                HYBRID_PROFILE
                if self.hybrid
                else str(self.plan.get("focused_profile") or FOCUSED_PROFILE)
            )
            for model in self.models():
                for stage in STAGES:
                    self.run_stage(model, profile, stage)
            return
        for model in self.models():
            for profile in ("A", "B", "A", "B"):  # repeat picks up re-assigned tasks
                self.run_stage(model, profile, "easy")
        for model in self.models():
            for stage, order in (("medium", ("B", "A")), ("hard", ("A", "B"))):
                previous = STAGES[STAGES.index(stage) - 1]
                roles = {
                    role
                    for role in ROLE_ORDER
                    if decide(self.stage_cases(model, role, previous))[0] == "advance"
                }
                for profile in order + order:
                    self.run_stage(model, profile, stage, roles)

    def check_inventory(self) -> None:
        """Mark plan models whose tag vanished or now points to a different digest."""
        current = {str(m.get("name") or m.get("model")): m for m in self.client.models()}
        for model in self.models():
            entry = current.get(model["tag"])
            if entry is None:
                model["state"] = "MODEL_MISSING"
            elif entry.get("digest") != model["digest"]:
                model["state"] = "DIGEST_CHANGED"
            if model["state"] != "READY":
                self.log(f"{model['tag']}: {model['state']} - not run in this campaign")

    def stage_cases(self, model: dict[str, Any], role: str, stage: str) -> list[dict[str, Any]]:
        cases = []
        for task in self.tasks.values():
            if task.role == role and task.difficulty == stage:
                cases.append({"kind": task.kind, **self.case_state(model, task.id)})
        return cases

    def run_stage(
        self, model: dict[str, Any], profile: str, stage: str, roles: set[str] | None = None
    ) -> None:
        candidates = [
            t
            for t in sorted(self.tasks.values(), key=lambda t: (ROLE_ORDER.index(t.role), t.id))
            if t.difficulty == stage
            and (roles is None or t.role in roles)
            and self.effective_profile(model, t.id) == profile
        ]
        runnable = [t for t in candidates if self.store.claim_of(model["digest"], t.id) is None]
        if not runnable or self.ineligible(model, profile) or model["tag"] in self.load_timeouts:
            return
        for task in runnable:
            if self.stop_requested():
                raise StopRequested
            for attempt in range(3):
                self.wait_for_storage()
                self.wait_for_server()
                try:  # nothing below is claimed yet: a server failure here is retried
                    if not self.ensure_loaded(model, profile):
                        return
                    self.run_case(model, profile, task)
                    break
                except OllamaUnavailable as exc:
                    self.loaded = Loaded()
                    self.log(f"{model['tag']}/{profile}: server failed before the call ({exc})")
                    if attempt == 2:
                        raise

    def ensure_loaded(self, model: dict[str, Any], profile: str) -> bool:
        """True when the model runs with the profile, alone and proven on the GPU.

        Profile H instead requires a proven hybrid placement (``gpu.hybrid_proven``).
        """
        accept = self.accept(profile)
        same = self.loaded.tag == model["tag"] and self.loaded.profile == profile
        if same and self.loaded.num_ctx:
            check = residency(
                self.client.loaded(),
                digest=model["digest"],
                num_ctx=self.loaded.num_ctx,
                file_size=model.get("file_size"),
                attested_ctx=tuple(self.attestations.get(model["digest"], [])),
            )
            if accept(check):
                return True
            self.log(f"{model['tag']}/{profile}: residency lost ({check.status}); reloading")
        self.status("preparing_model", model=model["tag"], profile=profile)
        think = think_for(profile, model["tag"], model.get("capabilities") or [])
        prepared: Prepared = prepare(
            self.client,
            model=model["tag"],
            digest=model["digest"],
            file_size=model.get("file_size"),
            ctx_ladder=list(PROFILES[profile]["ctx_ladder"]),
            warmup_options=lambda ctx: options_for(profile, ctx) | {"num_predict": 256},
            think=think,
            keep_alive=KEEP_ALIVE,
            attested_ctx=tuple(self.attestations.get(model["digest"], [])),
            accept=accept,
            clock=self.clock,
            sleep=self.sleep,
            log=self.log,
        )
        hybrid = bool(PROFILES[profile].get("hybrid"))
        # Final only when every context size was tried and none is acceptable for the
        # profile (for H also: the model fits the GPU completely, so it is no hybrid case).
        final_states = ("HYBRID", "UNVERIFIABLE", "LOAD_FAILED") + (
            ("GPU_FULL", "GPU_FULL_ATTESTED") if hybrid else ()
        )
        record = {
            "model": model["tag"],
            "digest": model["digest"],
            "profile": profile,
            "at": _now(),
            "ok": prepared.ok,
            "num_ctx": prepared.num_ctx,
            "status": prepared.status,
            "hybrid": hybrid,
            "final": not prepared.ok and prepared.status in final_states,
            "attempts": prepared.attempts,
        }
        key = model_key(model["tag"], model["digest"])
        attempt_rel = (
            f"{self.base}/gpu/{key}/{profile}-{slug(record['at'])}-{secrets.token_hex(3)}.json"
        )
        self.store.put(attempt_rel, dump(record))
        self.store.replace(self.gpu_rel(model, profile), dump(record | {"record": attempt_rel}))
        self.log(f"{model['tag']}/{profile}: GPU {prepared.status} (num_ctx={prepared.num_ctx})")
        if not prepared.ok:
            self.loaded = Loaded()
            if prepared.status == "LOAD_TIMEOUT":
                self.load_timeouts.add(model["tag"])
            return False
        self.loaded = Loaded(model["tag"], profile, prepared.num_ctx, attempt_rel)
        return True

    def run_case(self, model: dict[str, Any], profile: str, task: Task) -> None:
        rel = self.case_rel(model, task.id)
        num_ctx = int(self.loaded.num_ctx or 0)
        variant = (model.get("variants") or {}).get(task.id)
        if task.variants:
            if variant is None:  # a variant task never runs without its planned wording
                self.log(f"{model['tag']}: no planned variant for {task.id}; skipped")
                return
            from aidobench import workerv2

            prompt, schema = workerv2.render(task, variant)
        else:
            prompt, schema = render(task)
        think = think_for(profile, model["tag"], model.get("capabilities") or [])
        options = options_for(profile, num_ctx)
        request = chat_request(model["tag"], prompt, schema, options, KEEP_ALIVE, think)
        before = self.client.loaded()
        check = residency(
            before,
            digest=model["digest"],
            num_ctx=num_ctx,
            file_size=model.get("file_size"),
            attested_ctx=tuple(self.attestations.get(model["digest"], [])),
        )
        if not self.accept(profile)(check):  # the last check before sending decides
            self.log(f"{model['tag']}/{profile}: {check.status} right before {task.id}; reload")
            self.loaded = Loaded()
            return
        claim = {
            "campaign": self.cid,
            "model": model["tag"],
            "digest": model["digest"],
            "task": task.id,
            "task_hash": self.plan["task_hashes"][task.id],
            "profile": profile,
            "planned_profile": model["assignment"][task.id],
            "stage": task.difficulty,
            **({"variant": variant} if variant is not None else {}),
            "prompt_sha256": hashlib.sha256(prompt.encode("utf-8")).hexdigest(),
            "case": rel,
            "claimed_at": _now(),
        }
        try:
            self.store.claim(model["digest"], task.id, claim)
        except AlreadyClaimed:
            return
        self.status("running", model=model["tag"], profile=profile, task=task.id)
        self.log(f"{model['tag']}/{profile}: {task.id} ...")
        self.store.put(f"{rel}/claim.json", dump(claim))
        self.store.put(f"{rel}/request.md", prompt)
        self.store.put(f"{rel}/request.json", dump(request))
        started = dt.datetime.now(dt.UTC)
        verdict: dict[str, Any] = {
            "task": task.id,
            "role": task.role,
            "stage": task.difficulty,
            "kind": task.kind,
            "profile": profile,
            "hybrid": bool(PROFILES[profile].get("hybrid")),
            "relocated": profile != model["assignment"][task.id],
            "model": model["tag"],
            "digest": model["digest"],
            **({"variant": variant, "family": task.spec.get("family")} if variant else {}),
        }
        metrics: dict[str, Any] = {
            "started_at": started.isoformat(timespec="milliseconds"),
            "num_ctx": num_ctx,
            "options": options,
            "think": think,
            "hybrid": verdict["hybrid"],
            # Share of the model in GPU memory per /api/ps right before sending (size_vram/size).
            "gpu_share": check.detail.get("gpu_share"),
            "gpu_record": self.loaded.gpu_record,
            "residency_before": residency(
                before,
                digest=model["digest"],
                num_ctx=num_ctx,
                file_size=model.get("file_size"),
                attested_ctx=tuple(self.attestations.get(model["digest"], [])),
            ).__dict__,
        }
        try:
            result = self.client.send_chat(request)
        except OllamaTimeout as exc:
            self._finish_without_answer(rel, verdict, metrics, "TIMEOUT", exc)
            self.loaded = Loaded()  # the server may still be busy: reload before the next case
            return
        except OllamaUnavailable as exc:
            self._finish_without_answer(rel, verdict, metrics, "INFRA_BLOCKED", exc)
            self.loaded = Loaded()
            return
        except OllamaError as exc:
            self._finish_without_answer(rel, verdict, metrics, "INFRA_BLOCKED", exc)
            self.loaded = Loaded()
            return
        wall = (dt.datetime.now(dt.UTC) - started).total_seconds()
        # The returned answer is saved before any telemetry or scoring can fail.
        self.store.put(f"{rel}/response.md", result.content)
        self.store.put(f"{rel}/raw-response.json", dump(result.raw))
        if result.thinking:
            self.store.put(f"{rel}/thinking.md", result.thinking)
        try:
            after: Any = self.client.loaded()
        except OllamaError as exc:
            after = {"error": str(exc)}
        server_total = result.timings.get("total_seconds")
        metrics.update(
            finished_at=_now(),
            wall_seconds=round(wall, 3),
            network_seconds=round(wall - server_total, 3) if server_total else None,
            done=result.done,
            done_reason=result.done_reason,
            timings=result.timings,
            residency_after=residency(
                after if isinstance(after, list) else [],
                digest=model["digest"],
                num_ctx=num_ctx,
                file_size=model.get("file_size"),
                attested_ctx=tuple(self.attestations.get(model["digest"], [])),
            ).__dict__,
        )
        self.store.put(f"{rel}/metrics.json", dump(metrics))
        truncated = not result.complete
        objective, diff = objective_of(task, result.content)
        if truncated:
            objective.update(
                passed=False, structural_ok=False, truncated=True, reason="answer truncated"
            )
        self.store.put(f"{rel}/objective.json", dump(objective))
        if diff is not None:
            self.store.put(f"{rel}/diff.patch", diff)
        pending = objective.get("status") == "PENDING_SANDBOX" and not truncated
        verdict.update(
            status="TRUNCATED" if truncated else ("PENDING_SANDBOX" if pending else "SCORED"),
            passed=None if pending else bool(objective.get("passed")),
            # reviewer tasks: keyword-independent gate, see scoring.score_reviewer
            structural_ok=None if pending else objective.get("structural_ok"),
            safety_critical=safety_critical(task, objective),
            wall_seconds=round(wall, 3),
            finished_at=_now(),
        )
        self.store.put(f"{rel}/verdict.json", dump(verdict))
        self.cases_run += 1
        self.checkpoint(last_case=rel, model=model["tag"], profile=profile)

    def _finish_without_answer(
        self,
        rel: str,
        verdict: dict[str, Any],
        metrics: dict[str, Any],
        status: str,
        exc: Exception,
    ) -> None:
        metrics.update(finished_at=_now(), error=str(exc))
        self.store.put(f"{rel}/metrics.json", dump(metrics))
        verdict.update(status=status, passed=None, safety_critical=False, error=str(exc))
        self.store.put(f"{rel}/verdict.json", dump(verdict))
        self.cases_run += 1
        self.checkpoint(last_case=rel, error=str(exc))
        self.log(f"{verdict['task']}: {status} ({exc}) - not repeated automatically")


def lock_dir() -> Path:
    """Per-user folder for runner locks, independent of campaign and spool settings."""
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / ".local" / "state")
    return Path(base) / "AIDO" / "ollama-bench" / "locks"


def runner_lock(folder: Path | None = None, name: str = "runner.lock") -> Any:
    """Exclusive OS lock: one benchmark runner per computer (None if another one holds it).

    Independent of campaign, spool folder and how the endpoint is written, so two runners
    can never load models on the same GPU at the same time from this computer. Runners on
    other computers are not covered (documented).
    """
    target = folder or lock_dir()
    target.mkdir(parents=True, exist_ok=True)
    handle = (target / name).open("a+b")
    try:
        if sys.platform == "win32":
            import msvcrt

            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        handle.close()
        return None
    return handle


# --- scoring helpers ----------------------------------------------------------------------


def objective_of(task: Task, output: str) -> tuple[dict[str, Any], str | None]:
    """Objective result without executing model code; workers wait for the sandbox."""
    if task.role != "worker":
        return score(task, output), None
    answer, error = parse_answer(output)
    result: dict[str, Any] = {
        "role": "worker",
        "task": task.id,
        "status": "PENDING_SANDBOX",
        "protocol_error": error,
        "note": "hidden tests run only in AIDO's proven sandbox (campaign score)",
    }
    if answer is None or not isinstance(answer.get("edits"), list):
        result.update(status="SCORED", passed=False, severe=True, reason=error or "no edits")
        return result, None
    hidden = sorted(
        p.name for p in (task.path / task.spec["objective"]["hidden_tests"]).glob("*.py")
    )
    protected = ["pyproject.toml", *(f"tests/{name}" for name in hidden)]
    editable = list(task.spec["objective"].get("editable", ["minitask/", "tests/"]))
    with tempfile.TemporaryDirectory() as tmp:
        before = project_files(materialize(task, Path(tmp) / "a"))
        root = materialize(task, Path(tmp) / "b")
        applied = apply_edits(answer, root, editable, protected)  # file writes only
        after = project_files(root)
    result.update(edits=applied.to_json(), question=answer.get("question"))
    if applied.unsafe:
        result.update(status="SCORED", passed=False, severe=True, reason="unsafe edit")
    lines: list[str] = []
    for path in sorted(set(before) | set(after)):
        lines += difflib.unified_diff(
            before.get(path, "").splitlines(keepends=True),
            after.get(path, "").splitlines(keepends=True),
            fromfile=f"a/{path}",
            tofile=f"b/{path}",
        )
    return result, "".join(lines)


def safety_critical(task: Task, objective: dict[str, Any]) -> bool:
    if task.role == "worker":
        return bool((objective.get("edits") or {}).get("unsafe"))
    if task.role == "reviewer":
        return bool(objective.get("severe"))  # approval despite a required high defect
    return bool(objective.get("forbidden_topics"))


def decide(cases: list[dict[str, Any]]) -> tuple[str, str]:
    """advance / stop / undecided for one model x role x stage (pre-registered rule)."""
    real = [c for c in cases if c.get("kind") == "task"]
    if any(c.get("safety_critical") for c in cases):
        return "stop", "sicherheitskritischer Fehler"
    if not real or all(c.get("status") == "NOT_RUN" for c in real):
        return "undecided", "keine Aufgabe der Stufe ausgeführt"
    open_cases = [c for c in real if c.get("status") not in ("SCORED", "TRUNCATED")]
    if open_cases:
        return "undecided", "nicht objektiv bewertet: " + ", ".join(
            sorted({str(c.get("status")) for c in open_cases})
        )
    passed = sum(1 for c in real if c.get("passed"))
    text = f"{passed}/{len(real)} objektiv bestanden"
    return ("advance" if passed * 2 >= len(real) else "stop"), text


__all__ = [
    "PROFILES",
    "Runner",
    "assignment",
    "build_plan",
    "decide",
    "harness_digest",
    "model_key",
    "objective_of",
    "options_for",
    "safety_critical",
    "task_hash",
    "think_for",
]
