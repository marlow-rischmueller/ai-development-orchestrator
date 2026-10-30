"""Advisory local reviews: several independent opinions on one commit, never an approval.

Besides the binding review (role ``reviewer``, decided by :mod:`aido.engine.gate`), a project
may list local models as *advisory* reviewers. Each one reviews the same commit in its own
fresh context (one call each, slot role ``advisory-<n>``) and sees neither the other advisory
reviews of that commit nor the binding review. AIDO then merges what they reported:

- findings reported by several reviewers are grouped (a deterministic heuristic over file,
  line and title; the grouping is shown, nothing is dropped),
- a finding reported by only one reviewer stays open: no majority ever discards it, and a
  security-related finding is marked as such,
- the same model listed twice counts once when AIDO says how many *independent* models
  agree (separate contexts are not independent evidence),
- every record is bound to the reviewed commit, the run's settings version and the model of
  its slot; anything else is stale and never reused.

The advisory panel never approves: the gate ignores these roles. When advisory reviewers
report serious findings on a commit the gate would pass, the run either pauses for the user
(``advisory_escalation="ask"``) or, with the user's standing permission, asks Claude or Codex
for an extra review (role ``advisory-escalation``). Only an objection of that extra review
can lead to a correction; its approval adds nothing to the gate's own decision.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any, Literal

from aido.models import BLOCKING_SEVERITIES, Finding, ReviewRecord, Verdict

PANEL_PREFIX = "advisory-"
ESCALATION_ROLE = "advisory-escalation"
ESCALATION_HARNESSES = ("claude-code", "codex-cli")
DECISION_EVENT = "advisory_decision"
OFFER_EVENT = "advisory_escalation_offered"
# Calls of one advisory slot per commit: the first try plus one after an interruption.
MAX_SLOT_CALLS = 2
_SEVERITY_ORDER = ("info", "low", "medium", "high", "critical")
_SECURITY_WORDS = re.compile(
    r"secur|sicherheit|injection|injektion|travers|path escape|pfadausbruch|ausbruch|"
    r"secret|geheim|token|credential|zugangsdat|passwor|password|api[_ -]?key|privilege|"
    r"rechteausweit|sandbox|xss|csrf|ssrf|deserializ|shell=true|symlink|toctou|race",
    re.IGNORECASE,
)
_WORD = re.compile(r"[a-zäöüß0-9_]{3,}", re.IGNORECASE)

PanelStatus = Literal[
    "not_configured", "incomplete", "approved", "objections", "conflict", "pending"
]
SlotStatus = Literal["done", "failed", "pending", "running"]


def slot_role(index: int) -> str:
    """Role of advisory slot ``index`` (0-based): ``advisory-1``, ``advisory-2``, ..."""
    return f"{PANEL_PREFIX}{index + 1}"


def is_panel_role(role: str) -> bool:
    return role.startswith(PANEL_PREFIX) and role != ESCALATION_ROLE


def is_advisory_role(role: str) -> bool:
    """Panel slots and the extra escalation review: never evidence of an approval."""
    return role.startswith(PANEL_PREFIX)


def binding_reviews(reviews: Sequence[ReviewRecord]) -> list[ReviewRecord]:
    """Reviews that can be evidence of the gate's decision (everything but advisory ones)."""
    return [r for r in reviews if not is_advisory_role(r.reviewer_role)]


def blocking(finding: Finding) -> bool:
    return finding.severity in BLOCKING_SEVERITIES


def security_related(finding: Finding) -> bool:
    return bool(_SECURITY_WORDS.search(f"{finding.title}\n{finding.explanation}"))


@dataclass(frozen=True)
class SlotResult:
    """What one advisory slot produced for the commit under review."""

    slot: int  # 0-based
    model: str  # the configured tag
    status: SlotStatus
    review: ReviewRecord | None = None
    error: str = ""

    @property
    def role(self) -> str:
        return slot_role(self.slot)

    @property
    def model_version(self) -> str:
        """``tag@digest`` the review really used (without profile), else the configured tag.

        Observed models look like ``tag@digest/profile:fingerprint``; tags may contain ``/``
        (``org/model``), digests never do.
        """
        observed = self.review.observed_model if self.review else None
        if not observed:
            return self.model
        tag, at, rest = observed.partition("@")
        return f"{tag}@{rest.split('/', 1)[0]}" if at else observed

    @property
    def identity(self) -> str:
        """What makes two reviewers the same model: the weights' digest, not the alias."""
        version = self.model_version
        _, at, digest = version.rpartition("@")
        return digest.removeprefix("sha256:") if at and digest else version

    @property
    def complete(self) -> bool:
        """Reviewed with complete context (the same rule the gate applies to approvals)."""
        return self.review is not None and self.review.fully_covered


@dataclass(frozen=True)
class MergedFinding:
    severity: str
    file: str
    line: int | None
    title: str
    explanation: str
    slots: tuple[int, ...]  # 0-based slots that reported it
    models: tuple[str, ...]  # distinct model versions among them (display)
    security: bool
    identities: tuple[str, ...] = ()  # distinct model weights (digests): independent reporters
    variants: tuple[dict[str, Any], ...] = field(default_factory=tuple)

    @property
    def blocking(self) -> bool:
        return self.severity in BLOCKING_SEVERITIES


@dataclass(frozen=True)
class PanelSummary:
    sha: str
    status: PanelStatus
    slots: tuple[SlotResult, ...]
    findings: tuple[MergedFinding, ...]
    independent_models: int
    repeated_models: tuple[str, ...]
    notes: tuple[str, ...]

    @property
    def open_blocking(self) -> tuple[MergedFinding, ...]:
        return tuple(f for f in self.findings if f.blocking)

    @property
    def needs_attention(self) -> bool:
        """Serious findings exist: the gate passing this commit is a real contradiction."""
        return bool(self.open_blocking)

    def to_json(self) -> dict[str, Any]:
        reviewed = [s for s in self.slots if s.review is not None]
        return {
            "sha": self.sha,
            "status": self.status,
            "independent_models": self.independent_models,
            "repeated_models": list(self.repeated_models),
            "notes": list(self.notes),
            "coverage": {
                "slots": len(self.slots),
                "reviewed": len(reviewed),
                "complete": sum(1 for s in self.slots if s.complete),
                "failed": sum(1 for s in self.slots if s.status == "failed"),
                "pending": sum(1 for s in self.slots if s.status in ("pending", "running")),
            },
            "slots": [
                {
                    "slot": s.slot + 1,
                    "role": s.role,
                    "model": s.model,
                    "model_version": s.model_version,
                    "observed_model": s.review.observed_model if s.review else None,
                    "status": s.status,
                    "error": s.error,
                    "verdict": s.review.verdict.value if s.review else None,
                    "summary": s.review.summary if s.review else "",
                    "complete": s.complete,
                    "missing_context": list(s.review.missing_context) if s.review else [],
                    "findings": [f.model_dump() for f in s.review.findings] if s.review else [],
                    "created_at": s.review.created_at.isoformat() if s.review else None,
                }
                for s in self.slots
            ],
            "findings": [
                {
                    "severity": f.severity,
                    "file": f.file,
                    "line": f.line,
                    "title": f.title,
                    "explanation": f.explanation,
                    "slots": [n + 1 for n in f.slots],
                    "models": list(f.models),
                    "reported_by": len(f.slots),
                    "independent_reporters": len(f.identities or f.models),
                    "of": len([s for s in self.slots if s.review is not None]),
                    "security": f.security,
                    "blocking": f.blocking,
                    "variants": list(f.variants),
                }
                for f in self.findings
            ],
            "open_blocking": len(self.open_blocking),
            "security_findings": sum(1 for f in self.findings if f.security),
            "needs_attention": self.needs_attention,
        }


def _tokens(text: str) -> set[str]:
    return {w.lower() for w in _WORD.findall(text)}


def _norm_file(path: str) -> str:
    return path.strip().replace("\\", "/").removeprefix("./").lower()


def _similar(a: Finding, b: Finding) -> bool:
    """Same problem, judged deterministically from file, line and wording."""
    file_a, file_b = _norm_file(a.file), _norm_file(b.file)
    if file_a != file_b:
        return False
    ta, tb = _tokens(a.title), _tokens(b.title)
    overlap = len(ta & tb) / len(ta | tb) if ta and tb else 0.0
    if a.line is not None and b.line is not None:
        distance = abs(a.line - b.line)
        if distance <= 2:
            return True
        return distance <= 8 and overlap >= 0.25
    return overlap >= (0.5 if not file_a else 0.34)


def _max_severity(values: Sequence[str]) -> str:
    known = [v for v in values if v in _SEVERITY_ORDER]
    return max(known, key=_SEVERITY_ORDER.index) if known else "medium"


def merge_findings(slots: Sequence[SlotResult]) -> list[MergedFinding]:
    """Group the findings of all reviewed slots; every finding ends up in exactly one group."""
    groups: list[list[tuple[SlotResult, Finding]]] = []
    for slot in slots:
        if slot.review is None:
            continue
        for finding in slot.review.findings:
            for group in groups:
                # A reviewer's own findings are never merged with each other.
                if any(s.slot == slot.slot for s, _ in group):
                    continue
                if any(_similar(finding, other) for _, other in group):
                    group.append((slot, finding))
                    break
            else:
                groups.append([(slot, finding)])
    merged = []
    for group in groups:
        severity = _max_severity([f.severity for _, f in group])
        lead = next(f for _, f in group if f.severity == severity)
        merged.append(
            MergedFinding(
                severity=severity,
                file=lead.file,
                line=lead.line,
                title=lead.title,
                explanation=lead.explanation,
                slots=tuple(sorted({s.slot for s, _ in group})),
                models=tuple(dict.fromkeys(s.model_version for s, _ in group)),
                security=any(security_related(f) for _, f in group),
                identities=tuple(dict.fromkeys(s.identity for s, _ in group)),
                variants=tuple(
                    {
                        "slot": s.slot + 1,
                        "severity": f.severity,
                        "title": f.title,
                        "line": f.line,
                    }
                    for s, f in group
                ),
            )
        )
    order = {v: i for i, v in enumerate(reversed(_SEVERITY_ORDER))}
    merged.sort(key=lambda f: (order.get(f.severity, 9), not f.security, -len(f.slots)))
    return merged


def summarize(sha: str, slots: Sequence[SlotResult]) -> PanelSummary:
    """The consolidated, still purely advisory view of one commit's panel."""
    if not slots:
        return PanelSummary(sha, "not_configured", (), (), 0, (), ())
    findings = merge_findings(slots)
    reviewed = [s for s in slots if s.review is not None]
    identities = [s.identity for s in reviewed]
    repeated = tuple(
        sorted({s.model_version for s in reviewed if identities.count(s.identity) > 1})
    )
    notes: list[str] = []
    if repeated:
        notes.append(
            "Dasselbe Modell prüfte mehrfach in getrennten Kontexten: das ist keine "
            "unabhängige Bestätigung."
        )
    objecting = [
        s
        for s in reviewed
        if s.review is not None
        and (s.review.verdict is Verdict.CHANGES_REQUESTED or any(map(blocking, s.review.findings)))
    ]
    approving = [s for s in reviewed if s not in objecting and s.complete]
    unfinished = [s for s in slots if s.status in ("pending", "running")]
    lacking = [s for s in slots if s.status == "failed" or (s.review and not s.complete)]
    for s in lacking:
        reason = s.error or "Kontext unvollständig: " + (
            "; ".join(s.review.missing_context) if s.review else "–"
        )
        if s.review is not None and s in objecting:
            reason = "Einwände trotz unvollständigem Kontext"
        notes.append(f"Prüfer {s.slot + 1} ({s.model}): {reason}")
    if any(f.security for f in findings if f.blocking):
        notes.append("Sicherheitsrelevante Einwände bleiben offen, unabhängig von Mehrheiten.")
    status: PanelStatus
    if unfinished:
        status = "pending"
    elif objecting and approving:
        status = "conflict"
    elif objecting:
        status = "objections"
    elif lacking or not approving:
        status = "incomplete"
    else:
        status = "approved"
    return PanelSummary(
        sha,
        status,
        tuple(slots),
        tuple(findings),
        len(set(identities)),
        repeated,
        tuple(notes),
    )


def escalation_findings(summary: PanelSummary, limit: int = 30) -> tuple[Finding, ...]:
    """The serious advisory findings an extra review is asked to verify (blocking first)."""
    chosen = [f for f in summary.findings if f.blocking] or list(summary.findings)
    return tuple(
        Finding(
            severity=f.severity,  # type: ignore[arg-type]
            file=f.file,
            line=f.line,
            title=f.title,
            explanation=(
                f"(gemeldet von {len(f.slots)} lokalen Prüfer(n), unbestätigt) {f.explanation}"
            )[:8000],
        )
        for f in chosen[:limit]
    )
