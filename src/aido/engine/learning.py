"""Learning routing rules from AIDO's own results, and the routing service the scheduler uses.

What is measured (no estimates, no extra model call): for every task attempt that
ends in the integration branch or is blocked after exhausting its correction
rounds, AIDO stores the worker's provider, model, effort, strength level, the
task class (``simple|standard|complex`` x ``normal|sensitive``), whether it
passed review on the first commit, the number of correction rounds and the
tokens the CLI reported. Blocks for other reasons (questions, technical errors,
oversized changes) say nothing about the model and are not counted.

Rules (per role, provider and task class, evaluated only on results gathered
since the class's last rule change, at the level the automatic choice uses):

* **raise** one level when at least ``MIN_RAISE`` results exist and the lower
  95 % Wilson bound of "needed a correction or was blocked" is >= 40 %
  (e.g. 4 of 4, 5 of 6, 7 of 10),
* **lower** one level for non-risky classes when at least ``MIN_LOWER`` results
  exist, the lower bound of "passed first time" is >= 60 % (e.g. 6 of 6,
  8 of 9) and the level below has not already failed for this class,
* **take back** a lowering when 2 of the first 3 results after it needed
  corrections.

Offsets stay within +-2 levels and above the role's floor. Every change is a
stored rule with reason and evidence, an event in the project timeline, and can
be disabled or reset by the user (that also restarts the evidence window, so an
old pattern does not immediately return). Reviewer and planner choices are not
learned: AIDO cannot observe a reviewer's missed defects, and lowering reviews
from "nothing went wrong" would trade safety for tokens.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from aido.agents.transcript import token_totals
from aido.engine.quota import reliable_windows
from aido.engine.routing import (
    AUTO,
    LADDER,
    LEVEL_LABELS,
    MAX_LEVEL,
    Decision,
    RoutingError,
    TaskProfile,
    base_level,
    decide,
    profile_request,
    profile_task,
)
from aido.models import CLAUDE_EFFORTS, CODEX_EFFORTS, ProjectSettings, Run, Task
from aido.storage.engine import EventIn
from aido.storage.routing import RoutingStore

if TYPE_CHECKING:
    from aido.engine.scheduler import Orchestrator

MIN_RAISE = 4
MIN_LOWER = 6
RAISE_BOUND = 0.40
LOWER_BOUND = 0.60
REVERT_WINDOW = 3
MAX_OFFSET = 2
LEARNED_ROLES = ("worker",)


def wilson_lower(successes: int, n: int, z: float = 1.96) -> float:
    """Lower bound of the Wilson score interval: a rate that is unlikely to be overestimated."""
    if n == 0:
        return 0.0
    p = successes / n
    denominator = 1 + z * z / n
    centre = p + z * z / (2 * n)
    spread = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return max(0.0, (centre - spread) / denominator)


@dataclass(frozen=True)
class RuleChange:
    offset: int
    reason: str
    evidence: dict[str, Any]


def _needs_fix(outcome: dict[str, Any]) -> bool:
    return outcome["outcome"] in ("corrected", "blocked")


def evaluate(
    *,
    role: str,
    profile: TaskProfile,
    offset: int,
    outcomes: Sequence[dict[str, Any]],
    lowered_last: bool,
    history: Sequence[dict[str, Any]] | None = None,
) -> RuleChange | None:
    """The rule change the results since the last change justify, or None."""
    start, floor = base_level(role, profile)
    level = max(floor, min(MAX_LEVEL, start + offset))
    # Grouped by the rule regime (offset), not by the level that ran: bounds such as a
    # highest effort may run tasks lower than the plan, they must not hide the results.
    # Only automatic choices are evidence for the automatic regime: a task the user ran with a
    # fixed (maybe much stronger) model says nothing about what "auto" would have picked.
    automatic = ("auto",)  # a fixed model or effort ("mixed") is no evidence for full auto
    here = [
        o for o in outcomes if o.get("rule_offset", 0) == offset and o.get("selection") in automatic
    ]
    earlier = history if history is not None else outcomes
    below = [
        o
        for o in earlier
        if o.get("rule_offset", 0) == offset - 1 and o.get("selection") in automatic
    ]
    n = len(here)
    fixes = sum(1 for o in here if _needs_fix(o))
    first = n - fixes
    evidence = {
        "level": level,
        "level_label": LEVEL_LABELS[level],
        "samples": n,
        "needed_fix": fixes,
        "first_pass": first,
        "avg_rounds": round(sum(o["correction_rounds"] for o in here) / n, 2) if n else None,
        "tokens_per_task": _tokens_per_success(here),
        "models": sorted({f"{o['model']}/{o['effort']}" for o in here}),
    }
    if lowered_last and len(here) >= REVERT_WINDOW and fixes >= 2 and offset < MAX_OFFSET:
        return RuleChange(
            offset + 1,
            f"Absenkung zurückgenommen: {fixes} von {n} Aufgaben brauchten auf Stufe {level} "
            "Korrekturen",
            evidence,
        )
    if n >= MIN_RAISE and offset < MAX_OFFSET and level < MAX_LEVEL:
        bound = wilson_lower(fixes, n)
        if bound >= RAISE_BOUND:
            evidence["lower_bound"] = round(bound, 3)
            return RuleChange(
                offset + 1,
                f"{fixes} von {n} Aufgaben dieser Art brauchten auf Stufe {level} "
                f"({LEVEL_LABELS[level]}) Korrekturen oder scheiterten (mindestens "
                f"{round(bound * 100)} % mit 95 % Sicherheit) - künftig eine Stufe stärker",
                evidence,
            )
    if (
        profile.risk != "sensitive"
        and n >= MIN_LOWER
        and offset > -MAX_OFFSET
        and level - 1 >= floor
    ):
        bound = wilson_lower(first, n)
        below_failed = len(below) >= 3 and sum(1 for o in below if _needs_fix(o)) * 2 >= len(below)
        if bound >= LOWER_BOUND and not below_failed:
            evidence["lower_bound"] = round(bound, 3)
            return RuleChange(
                offset - 1,
                f"{first} von {n} Aufgaben dieser Art bestanden auf Stufe {level} ohne Korrektur "
                f"(mindestens {round(bound * 100)} % mit 95 % Sicherheit) - künftig eine Stufe "
                "sparsamer",
                evidence,
            )
    return None


def _tokens_per_success(outcomes: Sequence[dict[str, Any]]) -> int | None:
    known = [o for o in outcomes if o.get("tokens") is not None]
    done = [o for o in known if o["outcome"] != "blocked"]
    if not done:
        return None
    return round(sum(o["tokens"] for o in known) / len(done))


def _attempt_of(idempotency_key: str) -> int:
    """``<task>:a<attempt>:<role>:n<k>`` -> attempt (0 if the key has another shape)."""
    parts = idempotency_key.split(":")
    if len(parts) > 1 and parts[1].startswith("a") and parts[1][1:].isdigit():
        return int(parts[1][1:])
    return 0


def class_profile(task_class: str) -> TaskProfile:
    complexity, _, risk = task_class.partition("/")
    return TaskProfile(complexity or "standard", risk or "normal")


# --- options without a CLI (mock mode, tests) ----------------------------------------------


@dataclass(frozen=True)
class StaticOption:
    harness: str
    id: str
    efforts: tuple[str, ...]
    description: str = ""
    priority: int | None = None
    runnable: bool = True


STATIC_OPTIONS = (
    StaticOption("claude-code", "haiku", CLAUDE_EFFORTS),
    StaticOption("claude-code", "sonnet", CLAUDE_EFFORTS),
    StaticOption("claude-code", "opus", CLAUDE_EFFORTS),
    StaticOption("codex-cli", "gpt-6-luna", CODEX_EFFORTS[1:6], "Fast and affordable model", 5),
    StaticOption("codex-cli", "gpt-6.1-sol", CODEX_EFFORTS[1:], "Latest workhorse model", 1),
    StaticOption("codex-cli", "gpt-6-astra", CODEX_EFFORTS[1:], "Frontier intelligence", 2),
)


# --- the service the scheduler and the planner use ---------------------------------------


class RoutingService:
    def __init__(self, orchestrator: Orchestrator, tier_overrides: dict[str, int] | None = None):
        self.orch = orchestrator
        self.store = RoutingStore(orchestrator.store.database)
        self.tier_overrides = tier_overrides or {}

    def options(self, settings: ProjectSettings, harness: str) -> list[Any]:
        catalog = self.orch.catalog
        if settings.agent_mode != "real" or catalog is None:
            return [o for o in STATIC_OPTIONS if o.harness == harness]
        for info in catalog.harnesses():
            if info.harness == harness:
                return list(info.models)
        return []

    def _quota_percent(self, harness: str) -> float | None:
        snapshot = self.orch.store.latest_quota(harness)
        windows = reliable_windows(snapshot, self.orch._clock())  # noqa: SLF001
        return max((w.utilization * 100 for w in windows), default=None)

    def _decide(
        self,
        role: str,
        settings: ProjectSettings,
        profile: TaskProfile,
        override: dict[str, str] | None = None,
        **extra: Any,
    ) -> Decision:
        harness = getattr(settings, f"{role}_harness")
        model = getattr(settings, f"{role}_model")
        effort = getattr(settings, f"{role}_effort")
        selection = ""
        if override:
            model = override.get("model") or model
            effort = override.get("effort") or effort
            selection = "task"
        offset, rule_id, rule_reason = 0, None, ""
        if role in LEARNED_ROLES and settings.routing_learning and AUTO in (model, effort):
            rule = self.store.active_offset(role, harness, profile.task_class)
            if rule:
                offset, rule_id, rule_reason = int(rule["delta"]), rule["id"], rule["reason"]
        return decide(
            role=role,
            harness=harness,
            model_setting=model,
            effort_setting=effort,
            options=self.options(settings, harness),
            profile=profile,
            offset=offset,
            rule_id=rule_id,
            rule_reason=rule_reason,
            quota_percent=self._quota_percent(harness) if AUTO in (model, effort) else None,
            allowed_models=getattr(settings, f"{role}_auto_models"),
            max_effort=getattr(settings, f"{role}_auto_max_effort"),
            selection=selection,
            tier_overrides=self.tier_overrides,
            validate_manual=settings.agent_mode == "real" and self.orch.catalog is not None,
            **extra,
        )

    def worker(self, run: Run, task: Task, kind: str, previous: Decision | None) -> Decision:
        override = self.store.task_routing(task.id).get("worker")
        profile = profile_task(task.title, task.description, task.acceptance)
        escalate = (
            kind == "correct"
            and run.settings.max_correction_rounds >= 2
            and task.correction_rounds >= run.settings.max_correction_rounds
        )
        return self._decide(
            "worker",
            run.settings,
            profile,
            override,
            previous=previous if kind == "correct" else None,
            escalate=escalate,
        )

    def reviewer(
        self,
        run: Run,
        task: Task,
        changed_paths: Sequence[str],
        diff_lines: int,
        previous: Decision | None,
    ) -> Decision:
        override = self.store.task_routing(task.id).get("reviewer")
        # Re-reviews keep the first review's choice while it is still valid (checked in decide,
        # with the profile of the current change, so a now risky change gets its floor).
        profile = profile_task(
            task.title,
            task.description,
            task.acceptance,
            changed_paths=changed_paths,
            diff_lines=diff_lines,
        )
        return self._decide("reviewer", run.settings, profile, override, previous=previous)

    def planner(self, settings: ProjectSettings, text: str, existing: int) -> Decision:
        return self._decide("planner", settings, profile_request(text, existing))

    def preview(self, settings: ProjectSettings, role: str) -> Decision:
        """What the role would get for a typical (medium, normal) task right now."""
        return self._decide(role, settings, TaskProfile("standard", "normal"))

    # --- results and rules ---------------------------------------------------------------

    def record_outcome(self, run: Run, task: Task, outcome: str) -> None:
        """Store how ``task`` ended for its worker choice and update the class's rule."""
        # Every correction round is a new attempt; the episode starts at the implementation.
        start = task.attempt - task.correction_rounds
        calls = [
            c
            for c in self.orch.store.list_agent_calls(task_id=task.id)
            if c.run_id == run.id and _attempt_of(c.idempotency_key) >= start
        ]
        worker_calls = [c for c in calls if c.role == "worker"]
        decisions = [Decision.from_json(c.routing) for c in worker_calls if c.status == "done"]
        first = next((d for d in decisions if d is not None), None)
        if first is None:
            return
        # Only real work of the routed provider is evidence (mock runs and other agents are not).
        executed = next((c.harness for c in worker_calls if c.status == "done"), None)
        if run.settings.agent_mode != "real" or executed != first.harness:
            return
        # Tokens of the whole episode (implementation, corrections and reviews), as reported.
        # Every call counts, failed ones too; one call without a report makes the sum unknown.
        totals = [token_totals(c.usage) for c in calls]
        tokens = sum(t["input"] + t["output"] for t in totals if t) if all(totals) else None
        added = self.store.add_outcome(
            project_id=run.project_id,
            task_id=task.id,
            run_id=run.id,
            attempt=start,
            role="worker",
            harness=first.harness,
            model=first.model,
            effort=first.effort,
            level=first.level,
            task_class=first.task_class,
            selection=first.selection,
            outcome=outcome,
            correction_rounds=task.correction_rounds,
            tokens=tokens,
            offset=first.offset,
        )
        if added and run.settings.routing_learning:
            self.learn(run, "worker", first.harness, first.task_class)

    def learn(self, run: Run, role: str, harness: str, task_class: str) -> dict[str, Any] | None:
        latest = self.store.latest_rule(role, harness, task_class)
        since = int(latest["evidence"].get("last_outcome_id", 0)) if latest else None
        active = self.store.active_offset(role, harness, task_class)
        offset = int(active["delta"]) if active else 0
        outcomes = self.store.outcomes(
            role=role, harness=harness, task_class=task_class, since_id=since
        )
        # Weaker levels that already failed stay known across rule changes (no pendulum).
        history = self.store.outcomes(role=role, harness=harness, task_class=task_class, limit=40)
        lowered = bool(
            latest
            and latest["status"] == "active"
            and latest["origin"] == "learned"
            and latest["evidence"].get("direction") == "lower"
        )
        change = evaluate(
            role=role,
            profile=class_profile(task_class),
            offset=offset,
            outcomes=outcomes,
            lowered_last=lowered,
            history=history,
        )
        if change is None:
            return None
        evidence = {
            **change.evidence,
            "previous_offset": offset,
            "direction": "raise" if change.offset > offset else "lower",
            "last_outcome_id": self.store.last_outcome_id(),
        }
        rule = self.store.add_rule(
            role=role,
            harness=harness,
            task_class=task_class,
            delta=change.offset,
            origin="learned",
            reason=change.reason,
            evidence=evidence,
        )
        self.orch.store.add_event(
            run.project_id,
            EventIn(
                "routing_rule_changed",
                f"routing rule for {role}/{harness}/{task_class}: offset {offset} -> "
                f"{change.offset}: {change.reason}",
                payload={"rule": rule},
            ),
            run_id=run.id,
        )
        return rule

    def reset(self, rule_id: str | None, project_id: str) -> int:
        """User correction: disable one rule or reset all; restarts the evidence windows."""
        active = self.store.rules(status="active")
        targets = [r for r in active if rule_id is None or r["id"] == rule_id]
        for rule in targets:
            self.store.set_rule_status(rule["id"], "disabled" if rule_id else "reset")
            self.store.add_rule(
                role=rule["role"],
                harness=rule["harness"],
                task_class=rule["task_class"],
                delta=0,
                origin="user",
                reason="vom Nutzer zurückgesetzt",
                evidence={"last_outcome_id": self.store.last_outcome_id(), "replaces": rule["id"]},
            )
        if targets:
            self.orch.store.add_event(
                project_id,
                EventIn(
                    "routing_rule_changed",
                    f"{len(targets)} routing rule(s) reset by the user",
                    payload={"reset": [r["id"] for r in targets]},
                ),
            )
        return len(targets)

    def summary(self) -> dict[str, Any]:
        """Statistics per class and level plus the rule history, for the GUI."""
        outcomes = self.store.outcomes(limit=2000)
        groups: dict[tuple[str, str, str, int | None], list[dict[str, Any]]] = {}
        for o in outcomes:
            groups.setdefault((o["role"], o["harness"], o["task_class"], o["level"]), []).append(o)
        stats = []
        for (role, harness, task_class, level), items in sorted(
            groups.items(), key=lambda kv: (kv[0][0], kv[0][1], kv[0][2], kv[0][3] or -1)
        ):
            n = len(items)
            fixes = sum(1 for o in items if _needs_fix(o))
            stats.append(
                {
                    "role": role,
                    "harness": harness,
                    "task_class": task_class,
                    "level": level,
                    "level_label": LEVEL_LABELS[level] if level is not None else None,
                    "samples": n,
                    "first_pass": n - fixes,
                    "first_pass_rate": round((n - fixes) / n, 3),
                    "blocked": sum(1 for o in items if o["outcome"] == "blocked"),
                    "avg_rounds": round(sum(o["correction_rounds"] for o in items) / n, 2),
                    "tokens_per_task": _tokens_per_success(items),
                    "models": sorted({f"{o['model']}/{o['effort']}" for o in items}),
                }
            )
        return {
            "stats": stats,
            "rules": self.store.rules(),
            "thresholds": {
                "min_raise": MIN_RAISE,
                "min_lower": MIN_LOWER,
                "raise_bound": RAISE_BOUND,
                "lower_bound": LOWER_BOUND,
                "max_offset": MAX_OFFSET,
            },
            "levels": [
                {"level": i, "tier": t, "effort": e, "label": LEVEL_LABELS[i]}
                for i, (t, e) in enumerate(LADDER)
            ],
        }


__all__ = ["RoutingError", "RoutingService", "evaluate", "wilson_lower"]
