"""Model and effort selection inside the provider the user chose.

The provider (Claude Code or Codex CLI) of every role is always the user's
setting; nothing here ever looks at another provider. For model and effort the
user picks "automatisch" or a fixed value, per role, and may set exceptions per
task. The automatic choice is a deterministic rule set - no extra model call:

1. **Profile** of the task from its own text (size estimate, number of
   acceptance criteria and relevant files, length) and **risk** (security, Git,
   sandbox, storage, recovery, updates; for reviews also the changed paths and
   the size of the diff).
2. A **strength level** on one scale for both providers (``LADDER``): light,
   standard and frontier models (as the CLI describes them) times effort.
   Workers start at "standard model, high effort" for normal tasks (the
   setting that worked in the live runs), one lower for small tasks, one higher
   for complex ones. Reviews of risky tasks never go below level 3 (floor).
3. **Learned offset** for the task class (``aido.engine.learning``): if tasks
   of a class repeatedly needed corrections at a level, the class starts one
   level higher; if they reliably passed first time, one lower (never below the
   floor, never for risky classes).
4. **Usage**: with a reliable subscription window at >= 75 % (below the pause
   threshold) non-risky work goes one level lower.
5. **Last correction round**: one effort step more for the same model (keeps
   the resumed session).

The level is then mapped to the best runnable model of the provider and an
effort it supports. Automatic choices never use ``max``/``ultra`` (open-ended
cost); manual settings may.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import asdict, dataclass, field
from typing import Any, Protocol

AUTO = "auto"
EFFORT_ORDER = ("minimal", "low", "medium", "high", "xhigh", "max", "ultra")
AUTO_EFFORT_CEILING = "xhigh"
# (model tier, effort): 0 light, 1 standard, 2 frontier.
LADDER: tuple[tuple[int, str], ...] = (
    (0, "low"),
    (0, "medium"),
    (1, "medium"),
    (1, "high"),
    (1, "xhigh"),
    (2, "high"),
    (2, "xhigh"),
)
MAX_LEVEL = len(LADDER) - 1
LEVEL_LABELS = (
    "leicht, wenig Effort",
    "leicht, mittlerer Effort",
    "Standard, mittlerer Effort",
    "Standard, hoher Effort",
    "Standard, sehr hoher Effort",
    "stärkstes Modell, hoher Effort",
    "stärkstes Modell, sehr hoher Effort",
)
QUOTA_SAVING_PERCENT = 75
SENSITIVE_FLOOR = 3

# Claude Code reports aliases only; their order is AIDO's documented assumption
# (adjustable with ``model_tiers`` in config.yaml).
CLAUDE_TIERS = {"haiku": 0, "sonnet": 1, "opus": 2, "fable": 2}
# Within a tier the automatic choice prefers the model listed first here.
CLAUDE_PREFERENCE = ("sonnet", "opus", "fable", "haiku")

_RISK_WORDS = {
    "Sicherheit": r"sicherheit|security|secur|vulnerab|injection|xss|csrf|crypt|signatur",
    "Zugangsdaten": r"auth|login|passwor|secret|credential|token|api[_ -]?key",
    "Sandbox/Isolation": r"sandbox|isolat|permission|berechtigung|rechte",
    "Git": r"\bgit\b|merge|rebase|push|branch|worktree|commit",
    "Datenbank": r"datenbank|database|migration|schema|sqlite|storage",
    "Wiederherstellung": r"recover|wiederherstell|restore|backup|rollback|undo",
    "Update/Installation": r"updater?|install|upgrade|release",
    "Nebenläufigkeit": r"concurren|race|lock|thread|nebenläufig",
    "Löschen": r"\bdelete|löschen|entfern|remove",
}
_SENSITIVE_PATHS = re.compile(
    r"(^|/)(sandbox|git|storage|security|auth|migrations?|updater?|install)(/|\.|_)", re.I
)


class _Option(Protocol):
    harness: str
    id: str
    efforts: tuple[str, ...]
    description: str
    priority: int | None

    @property
    def runnable(self) -> bool: ...


class RoutingError(Exception):
    """No model of the chosen provider can serve the request (message is German, for the GUI)."""


@dataclass(frozen=True)
class TaskProfile:
    complexity: str  # simple | standard | complex
    risk: str  # normal | sensitive
    signals: tuple[str, ...] = ()

    @property
    def task_class(self) -> str:
        return f"{self.complexity}/{self.risk}"


@dataclass(frozen=True)
class Decision:
    role: str
    harness: str
    model: str
    effort: str
    selection: str  # manual | auto | mixed | task
    level: int | None
    task_class: str
    reasons: tuple[str, ...] = ()
    base_level: int | None = None
    offset: int = 0
    rule_id: str | None = None
    model_auto: bool = False
    effort_auto: bool = False
    extras: dict[str, Any] = field(default_factory=dict)

    def to_json(self) -> dict[str, Any]:
        data = asdict(self)
        data["reasons"] = list(self.reasons)
        data["level_label"] = LEVEL_LABELS[self.level] if self.level is not None else None
        return data

    @classmethod
    def from_json(cls, data: dict[str, Any] | None) -> Decision | None:
        if not data:
            return None
        known = {k: data[k] for k in cls.__dataclass_fields__ if k in data}
        known["reasons"] = tuple(known.get("reasons") or ())
        try:
            return cls(**known)
        except TypeError:
            return None


# --- task profile -------------------------------------------------------------------------


def _count_items(text: str) -> int:
    return len([line for line in text.splitlines() if re.match(r"\s*([-*•]|\d+[.)])\s+\S", line)])


def profile_task(
    title: str,
    description: str,
    acceptance: str,
    *,
    changed_paths: Sequence[str] = (),
    diff_lines: int | None = None,
) -> TaskProfile:
    signals: list[str] = []
    size = re.search(r"Geschätzte Größe: ([SML])\b", description)
    _, marker, listed = description.partition("Relevante Dateien:")
    files = (
        len([f for f in listed.splitlines()[0].split(",") if f.strip()])
        if marker and listed.strip()
        else 0
    )
    criteria = _count_items(acceptance) or (1 if acceptance.strip() else 0)
    score = 0
    if size:
        score += {"S": 0, "M": 1, "L": 2}[size.group(1)]
        signals.append(f"geschätzte Größe {size.group(1)}")
    else:
        if len(description) > 1500:
            score += 1
            signals.append("lange Beschreibung")
        elif len(description) > 400:
            score += 0.5
    if criteria >= 6:
        score += 1
        signals.append(f"{criteria} Akzeptanzkriterien")
    if files >= 5:
        score += 1
        signals.append(f"{files} relevante Dateien")
    if diff_lines is not None:
        if diff_lines > 600:
            score += 1
            signals.append(f"großer Diff ({diff_lines} Zeilen)")
        elif diff_lines < 60:
            score -= 0.5
    complexity = "complex" if score >= 2 else "standard" if score >= 1 else "simple"
    text = f"{title}\n{description}\n{acceptance}".lower()
    risks = [label for label, pattern in _RISK_WORDS.items() if re.search(pattern, text)]
    paths = [p for p in changed_paths if _SENSITIVE_PATHS.search(p.replace("\\", "/"))]
    if paths:
        risks.append("geänderte Pfade: " + ", ".join(paths[:3]))
    if risks:
        signals.append("Risiko: " + ", ".join(risks[:4]))
    return TaskProfile(complexity, "sensitive" if risks else "normal", tuple(signals))


def profile_request(text: str, existing_tasks: int) -> TaskProfile:
    """Planner: the size of the requirement text and the project's backlog."""
    signals = [f"{len(text)} Zeichen Anforderung"]
    complexity = "standard"
    if len(text) < 600 and existing_tasks < 20:
        complexity = "simple"
    elif len(text) > 3000 or existing_tasks > 60:
        complexity = "complex"
        signals.append(f"{existing_tasks} vorhandene Aufgaben")
    return TaskProfile(complexity, "normal", tuple(signals))


# --- models -------------------------------------------------------------------------------


@dataclass(frozen=True)
class Tier:
    tier: int | None
    current: bool
    rank: int
    basis: str


def tier_of(option: _Option, overrides: dict[str, int] | None = None) -> Tier:
    name = option.id.lower()
    if overrides and option.id in overrides:
        return Tier(overrides[option.id], True, 0, "config.yaml (model_tiers)")
    if option.harness == "claude-code":
        for alias, tier in CLAUDE_TIERS.items():
            if alias in name:
                rank = CLAUDE_PREFERENCE.index(alias)
                return Tier(tier, True, rank, "Modellfamilie (AIDO-Annahme)")
        return Tier(None, True, 99, "unbekannte Modellfamilie")
    desc = (option.description or "").lower()
    current = not any(w in desc for w in ("older", "previous generation", "legacy"))
    rank = option.priority if option.priority is not None else 99
    if any(w in desc for w in ("frontier", "most demanding", "most capable")):
        return Tier(2, current, rank, "Beschreibung der CLI")
    if any(w in desc for w in ("affordable", "easier", "efficient", "straightforward", "fast ")):
        return Tier(0, current, rank, "Beschreibung der CLI")
    if any(w in desc for w in ("workhorse", "everyday", "coding")):
        return Tier(1, current, rank, "Beschreibung der CLI")
    for word, tier in (("astra", 2), ("luna", 0), ("terra", 0), ("mini", 0), ("sol", 1)):
        if word in name:
            return Tier(tier, current, rank, "Modellname")
    return Tier(None, current, rank, "unbekannt")


def strength(tier: int, effort: str) -> int:
    return tier * 2 + EFFORT_ORDER.index(effort)


def level_of(tier: int | None, effort: str) -> int | None:
    """The ladder level closest to a (tier, effort) combination."""
    if tier is None or effort not in EFFORT_ORDER:
        return None
    value = strength(tier, effort)
    distances = [abs(strength(t, e) - value) for t, e in LADDER]
    return distances.index(min(distances))


def _allowed_efforts(option: _Option, ceiling: str) -> list[str]:
    limit = EFFORT_ORDER.index(ceiling)
    return [e for e in option.efforts if e in EFFORT_ORDER and EFFORT_ORDER.index(e) <= limit]


def _effort_for(option: _Option, tier: int, level: int, ceiling: str) -> str | None:
    """The supported effort of ``option`` whose strength is closest to the level's."""
    target = strength(*LADDER[level])
    efforts = _allowed_efforts(option, ceiling)
    if not efforts:
        return None
    return min(efforts, key=lambda e: (abs(strength(tier, e) - target), -EFFORT_ORDER.index(e)))


def _best_in_tier(
    options: Sequence[_Option], tier: int, overrides: dict[str, int] | None
) -> _Option | None:
    candidates = [(tier_of(o, overrides), o) for o in options]
    matching = [(t, o) for t, o in candidates if t.tier == tier]
    if not matching:
        return None
    matching.sort(key=lambda pair: (not pair[0].current, pair[0].rank, pair[1].id))
    return matching[0][1]


# --- decision -----------------------------------------------------------------------------


def base_level(role: str, profile: TaskProfile) -> tuple[int, int]:
    """(start level, floor) for a role and task profile."""
    sensitive = profile.risk == "sensitive"
    if role == "reviewer":
        start = {"simple": 2, "standard": 3, "complex": 3}[profile.complexity]
        if sensitive:
            start = max(start, SENSITIVE_FLOOR + (1 if profile.complexity == "complex" else 0))
        return start, SENSITIVE_FLOOR if sensitive else 2
    if role == "planner":
        return {"simple": 2, "standard": 3, "complex": 4}[profile.complexity], 2
    start = {"simple": 2, "standard": 3, "complex": 4}[profile.complexity]
    if sensitive and profile.complexity == "complex":
        start = 5
    return start, 2 if sensitive else 0


def decide(
    *,
    role: str,
    harness: str,
    model_setting: str,
    effort_setting: str,
    options: Sequence[_Option],
    profile: TaskProfile,
    offset: int = 0,
    rule_id: str | None = None,
    rule_reason: str = "",
    quota_percent: float | None = None,
    allowed_models: Sequence[str] = (),
    max_effort: str = "",
    selection: str = "",
    previous: Decision | None = None,
    escalate: bool = False,
    tier_overrides: dict[str, int] | None = None,
    validate_manual: bool = True,
) -> Decision:
    """Model and effort for one call; raises RoutingError if the provider has no usable model.

    ``validate_manual=False`` (mock mode) accepts fixed settings without a catalog.
    """
    from aido.engine.narrative import harness as harness_label

    provider = harness_label(harness)
    runnable = [o for o in options if o.harness == harness and o.runnable]
    model_auto = model_setting == AUTO
    effort_auto = effort_setting == AUTO
    if not model_auto and not effort_auto:
        option = next((o for o in runnable if o.id == model_setting), None)
        # Local models are checked against the live server by the adapter at call time (a
        # server that is switched off must lead to waiting, not to a settings error here).
        if option is None and (not validate_manual or harness == "ollama"):
            return Decision(
                role,
                harness,
                model_setting,
                effort_setting,
                selection or "manual",
                None,
                profile.task_class,
                ("Modell und Effort fest eingestellt",),
            )
        if option is None:
            raise RoutingError(
                f"Das eingestellte Modell '{model_setting}' ist bei {provider} nicht verfügbar. "
                "Der Anbieter bleibt Ihre Vorgabe - bitte ein anderes Modell dieses Anbieters "
                "oder 'automatisch' wählen."
            )
        if effort_setting not in option.efforts:
            raise RoutingError(
                f"Effort '{effort_setting}' wird von '{model_setting}' nicht unterstützt."
            )
        return Decision(
            role,
            harness,
            model_setting,
            effort_setting,
            selection or "manual",
            level_of(tier_of(option, tier_overrides).tier, effort_setting),
            profile.task_class,
            ("Modell und Effort fest eingestellt",),
        )
    pool = [o for o in runnable if not allowed_models or o.id in allowed_models]
    if not pool:
        raise RoutingError(
            f"Für {provider} ist kein verfügbares Modell freigegeben"
            + (" (Auswahl in den Einstellungen eingeschränkt)" if allowed_models else "")
            + ". Der Anbieter wird nicht automatisch gewechselt - bitte Anbieter oder "
            "Modellauswahl in den Einstellungen ändern."
        )
    ceiling = AUTO_EFFORT_CEILING
    if max_effort in EFFORT_ORDER and EFFORT_ORDER.index(max_effort) < EFFORT_ORDER.index(ceiling):
        ceiling = max_effort
    start, floor = base_level(role, profile)
    reasons = [
        "Aufgabe "
        + {"simple": "klein", "standard": "mittel", "complex": "groß"}[profile.complexity]
        + ("; " + "; ".join(profile.signals) if profile.signals else ""),
        f"Startstufe {start} ({LEVEL_LABELS[start]})"
        + (f", Mindeststufe {floor} wegen Risiko" if profile.risk == "sensitive" else ""),
    ]
    level = start
    if offset:
        level = max(floor, min(MAX_LEVEL, start + offset))
        reasons.append(
            f"gelernte Regel: {'+' if offset > 0 else ''}{offset} Stufe(n)"
            + (f" - {rule_reason}" if rule_reason else "")
        )
    if (
        quota_percent is not None
        and quota_percent >= QUOTA_SAVING_PERCENT
        and profile.risk != "sensitive"
        and level > floor
    ):
        level -= 1
        reasons.append(f"Kontingent bei {round(quota_percent)} % - eine Stufe sparsamer")
    if escalate:
        reasons.append("letzte erlaubte Korrekturrunde - eine Effort-Stufe mehr")
    # Corrections continue the same session and re-reviews keep the first review's choice:
    # same model, as long as it is still usable, supports the effort and meets the floor.
    if previous is not None:
        option = next(
            (o for o in (pool if model_auto else runnable) if o.id == previous.model), None
        )
        if not model_auto and previous.model != model_setting:
            option = None
        effort = previous.effort if effort_auto else effort_setting
        if option is not None and effort not in option.efforts:
            option = None  # the CLI no longer offers it: choose afresh
        if (
            option is not None
            and effort_auto
            and EFFORT_ORDER.index(effort) > EFFORT_ORDER.index(ceiling)
        ):
            option = None  # above today's automatic limit (e.g. an exception was removed)
        if option is not None and previous.selection == "task" and selection != "task":
            option = None  # the task exception that chose it is gone: choose afresh
        tier = tier_of(option, tier_overrides).tier if option is not None else None
        if option is not None and escalate and effort_auto:
            allowed = _allowed_efforts(option, ceiling)
            higher = [e for e in allowed if EFFORT_ORDER.index(e) > EFFORT_ORDER.index(effort)]
            effort = higher[0] if higher else effort
        reused_level = level_of(tier, effort) if option is not None else None
        if option is not None and (
            not (model_auto or effort_auto) or (reused_level is not None and reused_level >= floor)
        ):
            return Decision(
                role,
                harness,
                option.id,
                effort,
                previous.selection,
                reused_level,
                profile.task_class,
                (*previous.reasons, "Korrektur: gleiches Modell wie die Umsetzung", *reasons[2:]),
                previous.base_level,
                previous.offset,
                previous.rule_id,
                previous.model_auto,
                previous.effort_auto,
            )
    if escalate:
        level = min(MAX_LEVEL, level + 1)
    if not model_auto:
        option = next((o for o in runnable if o.id == model_setting), None)
        if option is None:
            raise RoutingError(
                f"Das eingestellte Modell '{model_setting}' ist bei {provider} nicht verfügbar."
            )
        tier = tier_of(option, tier_overrides).tier
        effort = _effort_for(option, 1 if tier is None else tier, level, ceiling)
        if effort is None:
            raise RoutingError(f"'{model_setting}' bietet keine passende Effort-Stufe.")
        chosen, chosen_effort = option, effort
    else:
        chosen, chosen_effort = _pick(
            pool, level, effort_setting, effort_auto, ceiling, tier_overrides
        )
        if chosen is None or chosen_effort is None:
            raise RoutingError(
                f"Für {provider} passt kein verfügbares Modell zur eingestellten Effort-Stufe "
                f"'{effort_setting}'."
            )
    tier = tier_of(chosen, tier_overrides)
    chosen_level = level_of(tier.tier, chosen_effort)
    if chosen_level is None or chosen_level < floor:
        # Never below the floor of risky work: raise the effort of this model if it can,
        # otherwise stop and let the user decide (no silent weaker review).
        better = [
            e
            for e in _allowed_efforts(chosen, ceiling)
            if tier.tier is not None and (level_of(tier.tier, e) or 0) >= floor
        ]
        if better and effort_auto:
            chosen_effort = better[0]
            chosen_level = level_of(tier.tier, chosen_effort)
        else:
            raise RoutingError(
                f"Für diese {'sensible ' if profile.risk == 'sensitive' else ''}Aufgabe ist bei "
                f"{provider} kein ausreichend starkes Modell verfügbar (nötig: Stufe {floor}, "
                f"{LEVEL_LABELS[floor]}). Der Anbieter wird nicht automatisch gewechselt - bitte "
                "Modellauswahl oder Anbieter in den Einstellungen anpassen."
            )
    reasons.append(
        f"gewählt: {chosen.id} ({_tier_label(tier.tier)}, {tier.basis}) mit Effort {chosen_effort}"
    )
    return Decision(
        role,
        harness,
        chosen.id,
        chosen_effort,
        selection or ("auto" if model_auto and effort_auto else "mixed"),
        chosen_level,
        profile.task_class,
        tuple(reasons),
        start,
        offset,
        rule_id,
        model_auto,
        effort_auto,
    )


def _tier_label(tier: int | None) -> str:
    return {0: "leichtes Modell", 1: "Standardmodell", 2: "stärkstes Modell"}.get(
        tier if tier is not None else -1, "Modell unbekannter Stufe"
    )


def _pick(
    pool: Sequence[_Option],
    level: int,
    effort_setting: str,
    effort_auto: bool,
    ceiling: str,
    overrides: dict[str, int] | None,
) -> tuple[_Option | None, str | None]:
    """Model (and effort) for ``level``; prefers the next stronger step if a tier is missing."""
    if not effort_auto:
        # Fixed effort: the tier whose combination with it comes closest to the level.
        target = strength(*LADDER[level])
        fitting = [
            (tier, option)
            for tier in (2, 1, 0)
            if (option := _best_in_tier(pool, tier, overrides)) is not None
            and effort_setting in option.efforts
        ]
        if fitting and effort_setting in EFFORT_ORDER:
            _, option = min(fitting, key=lambda p: abs(strength(p[0], effort_setting) - target))
            return option, effort_setting
    order = [level] + [
        step
        for distance in range(1, MAX_LEVEL + 1)
        for step in (level + distance, level - distance)
        if 0 <= step <= MAX_LEVEL
    ]
    for step in order:
        tier, ladder_effort = LADDER[step]
        option = _best_in_tier(pool, tier, overrides)
        if option is None:
            continue
        if effort_auto:
            effort = _effort_for(option, tier, step, ceiling)
            if effort is not None:
                return option, effort
        elif effort_setting in option.efforts:
            return option, effort_setting
    # Models without a known tier: the provider's own first-listed model.
    for option in sorted(pool, key=lambda o: o.priority if o.priority is not None else 99):
        if effort_auto:
            efforts = _allowed_efforts(option, ceiling)
            if efforts:
                wanted = LADDER[level][1]
                return option, wanted if wanted in efforts else efforts[-1]
        elif effort_setting in option.efforts:
            return option, effort_setting
    return None, None
