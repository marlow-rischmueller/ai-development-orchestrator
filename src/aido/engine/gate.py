"""Review gate: decides from AIDO's own records whether commit H is approved.

The gate never trusts agent prose. It reads the actual branch tip from Git,
AIDO's own test execution records and structured review records, all bound to
the full SHA. A review or test of H says nothing about H2.

A reviewer of the same harness as the worker is accepted (the user chose it);
it always works in a fresh session on a frozen checkout, and the record says
``independence="same-provider"`` so reports show the weaker independence.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Literal

from aido.models import BLOCKING_SEVERITIES, Finding, ReviewRecord, Run, TestRecord, Verdict

Outcome = Literal["approved", "changes_requested", "pending", "blocked"]

# Which reviewer harnesses each agent mode accepts. Mock reviews never count for real runs.
ACCEPTED_REVIEWERS = {
    "mock": frozenset({"mock-reviewer"}),
    "real": frozenset({"codex-cli", "claude-code"}),
}
REQUIRED_ROLES = {"single-review": ("reviewer",)}
# Reviews by local models (only in real mode): advisory unless bound (see evaluate_gate).
LOCAL_REVIEWER = "ollama"


@dataclass(frozen=True)
class GateDecision:
    outcome: Outcome
    reasons: tuple[str, ...]
    findings: tuple[Finding, ...] = field(default_factory=tuple)


def evaluate_run_gate(
    *,
    run: Run,
    sha: str,
    branch_tip: str | None,
    tests: Sequence[TestRecord],
    reviews: Sequence[ReviewRecord],
    binding_local_reviewers: frozenset[str] = frozenset(),
) -> GateDecision:
    """Apply the frozen run policy at both task approval and final transfer boundaries."""
    allowed = set(run.settings.review_check_ids)
    # Requests survive context reloads. Legacy reviews without coverage are repeated.
    requested = [
        c
        for r in reviews
        if r.reviewed_sha == sha
        and r.verdict is Verdict.APPROVED
        and r.settings_version == run.settings_version
        and r.coverage is not None
        for c in r.requested_checks
        if c in allowed
    ]
    return evaluate_gate(
        sha=sha,
        branch_tip=branch_tip,
        test_command_id=run.settings.test_command_id,
        required_checks=[*run.settings.extra_check_ids, *requested],
        tests=tests,
        reviews=reviews,
        required_roles=REQUIRED_ROLES[run.settings.review_profile],
        agent_mode=run.settings.agent_mode,
        settings_version=run.settings_version,
        binding_local_reviewers=binding_local_reviewers,
    )


def evaluate_gate(
    *,
    sha: str,
    branch_tip: str | None,
    test_command_id: str | None,
    tests: Sequence[TestRecord],
    reviews: Sequence[ReviewRecord],
    required_roles: Sequence[str],
    agent_mode: str,
    settings_version: int,
    required_checks: Sequence[str] = (),
    binding_local_reviewers: frozenset[str] = frozenset(),
) -> GateDecision:
    if branch_tip != sha:
        return GateDecision(
            "blocked",
            (f"task branch is at {branch_tip or 'unknown'}, not the reviewed commit {sha}",),
        )
    if not test_command_id:
        return GateDecision("blocked", ("no approved test command configured",))
    own_tests = [t for t in tests if t.sha == sha and t.command_id == test_command_id]
    if not own_tests:
        return GateDecision("blocked", (f"no test execution recorded for {sha}",))
    if own_tests[-1].status != "passed":
        return GateDecision(
            "blocked", (f"latest test execution for {sha} is {own_tests[-1].status}",)
        )
    # Mandatory extra checks and checks the reviewer requested: each must have passed on H.
    for check_id in dict.fromkeys(required_checks):
        runs = [t for t in tests if t.sha == sha and t.command_id == check_id]
        if not runs:
            return GateDecision("blocked", (f"check {check_id} has not run on {sha}",))
        if runs[-1].status != "passed":
            return GateDecision(
                "blocked", (f"latest run of check {check_id} on {sha} is {runs[-1].status}",)
            )

    accepted = ACCEPTED_REVIEWERS.get(agent_mode, frozenset())
    reasons: list[str] = []
    findings: list[Finding] = []
    pending = False
    rejected = False
    for role in required_roles:
        candidates = [
            r
            for r in reviews
            if r.reviewed_sha == sha
            and r.reviewer_role == role
            and r.settings_version == settings_version
        ]
        if not candidates:
            pending = True
            reasons.append(f"no {role} review for {sha} yet")
            continue
        review = candidates[-1]
        blocking = [f for f in review.findings if f.severity in BLOCKING_SEVERITIES]
        local = agent_mode == "real" and review.harness == LOCAL_REVIEWER
        if local and review.verdict is Verdict.APPROVED and not blocking:
            # Local reviews are advisory: objections lead to corrections, an approval binds
            # only for an explicitly activated model version with a complete assessment.
            # observed_model = tag@digest/profile:fingerprint of the options used.
            if review.observed_model not in binding_local_reviewers:
                return GateDecision(
                    "blocked",
                    (
                        f"{role} ({review.harness}, {review.observed_model or 'unbekannt'}) "
                        f"approved {sha}, but local reviews are advisory for this project: "
                        "no binding activation with a current suitability assessment",
                    ),
                )
        elif review.harness not in accepted and not local:
            return GateDecision(
                "blocked", (f"review by {review.harness!r} is not accepted in {agent_mode} mode",)
            )
        if review.verdict is Verdict.APPROVED and not blocking and not review.fully_covered:
            # An approval of code the reviewer did not (fully) see is no approval.
            missing = "; ".join(review.missing_context) or (
                "the reviewer did not see every change"
                if review.context_complete is not False
                else "the reviewer reported missing context"
            )
            return GateDecision(
                "blocked",
                (f"{role} ({review.harness}) approved {sha} without complete context: {missing}",),
            )
        if review.verdict is Verdict.APPROVED and not blocking:
            reasons.append(f"{role} ({review.harness}) approved {sha}")
        elif review.verdict in (Verdict.APPROVED, Verdict.CHANGES_REQUESTED):
            rejected = True
            findings.extend(review.findings if review.findings else blocking)
            reasons.append(f"{role} ({review.harness}) requested changes on {sha}")
        else:
            pending = True
            reasons.append(f"{role} review of {sha} is {review.verdict}")
    if rejected:
        return GateDecision("changes_requested", tuple(reasons), tuple(dedupe(findings)))
    if pending:
        return GateDecision("pending", tuple(reasons))
    return GateDecision("approved", tuple(reasons))


def dedupe(findings: Sequence[Finding]) -> list[Finding]:
    seen: set[tuple[str, int | None, str]] = set()
    unique = []
    for finding in findings:
        key = finding.dedup_key()
        if key not in seen:
            seen.add(key)
            unique.append(finding)
    return unique
