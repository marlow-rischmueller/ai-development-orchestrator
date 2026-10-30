"""Advisory local reviews in the review step (mixin of ``Orchestrator``).

See :mod:`aido.engine.advisory` for the rules. The step runs before the binding review of a
commit, one advisory call per tick (the GPU of a local server serves one model at a time),
and resumes from the stored records: a slot with a recorded review of exactly this commit,
settings version and model is done; a slot whose call failed is retried once, then shown as
failed; a call left ``running`` by a crash is marked interrupted. A failing advisory reviewer
never blocks the task and never makes AIDO switch to another provider on its own.

After the gate has approved the commit, ``_advisory_hold`` handles serious advisory findings:
nothing (``off``), a pause for the user's decision (``ask``) or - only with the user's
explicit decision or standing permission - an extra review by Claude or Codex, whose
objections go back to the worker as a correction.
"""

from __future__ import annotations

import threading
from collections.abc import Sequence
from typing import TYPE_CHECKING, Any

from aido.agents.base import AgentError, ReviewRequest, ReviewResult
from aido.agents.rules import rules_for
from aido.engine.advisory import (
    DECISION_EVENT,
    ESCALATION_HARNESSES,
    ESCALATION_ROLE,
    MAX_SLOT_CALLS,
    OFFER_EVENT,
    PanelSummary,
    SlotResult,
    escalation_findings,
    is_advisory_role,
    is_panel_role,
    slot_role,
    summarize,
)
from aido.engine.gate import dedupe
from aido.engine.review_context import build_material
from aido.git.repo import GitRepo
from aido.models import (
    AUTO,
    BLOCKING_SEVERITIES,
    ErrorCategory,
    ReviewRecord,
    Run,
    RunState,
    Task,
    Verdict,
)
from aido.storage.engine import ConflictError, EngineStore, EventIn
from aido.storage.store_base import AgentCallRecord

if TYPE_CHECKING:
    from aido.engine.scheduler import AgentSet

PANEL_PROFILE = "advisory"
# Failures that a second call cannot fix (model missing, cloud model, change too large).
_FINAL_CATEGORIES = {ErrorCategory.POLICY_BLOCK.value}
# Overall bound per slot and commit: cancelled calls (user stops) are no failures, but
# every call counts here, so no state can start the slot again without limit.
_MAX_CALLS_PER_SLOT = MAX_SLOT_CALLS + 2
# Offers and decisions are read from the run's events (oldest first).
_EVENT_SCAN = 200_000


def _slot_prefix(run: Run, task: Task, role: str, sha: str) -> str:
    return f"{task.id}:a{task.attempt}:{role}:{sha[:12]}:{run.id}:"


def panel_slots(
    store: EngineStore,
    run: Run,
    task: Task,
    sha: str,
    *,
    reviews: Sequence[ReviewRecord] | None = None,
    calls: Sequence[AgentCallRecord] | None = None,
) -> list[SlotResult]:
    """State of every configured advisory slot for ``sha`` under ``run``'s frozen settings."""
    models = run.settings.advisory_review_models
    if not models:
        return []
    if reviews is None:
        reviews = store.reviews(task_id=task.id, sha=sha)
    if calls is None:
        calls = store.list_agent_calls(task_id=task.id)
    results = []
    for index, model in enumerate(models):
        role = slot_role(index)
        own = [
            r
            for r in reviews
            if r.reviewer_role == role
            and r.reviewed_sha == sha
            and r.run_id == run.id
            and r.settings_version == run.settings_version
            and r.requested_model == model
            and r.coverage is not None
        ]
        if own:
            results.append(SlotResult(index, model, "done", own[-1]))
            continue
        prefix = _slot_prefix(run, task, role, sha)
        mine = [c for c in calls if c.idempotency_key.startswith(prefix)]
        # A finished call without a stored review (crash between the two) lost its result:
        # it counts as a failed try like an interrupted one.
        failed = [c for c in mine if c.status in ("failed", "interrupted", "done")]
        if any(c.status == "running" for c in mine):
            results.append(SlotResult(index, model, "running"))
        elif len(mine) >= _MAX_CALLS_PER_SLOT or (
            failed
            and (len(failed) >= MAX_SLOT_CALLS or failed[-1].error_category in _FINAL_CATEGORIES)
        ):
            last = (failed or mine)[-1]
            text = (
                "Ergebnis wurde nicht gespeichert"
                if last.status == "done"
                else (last.error_detail or last.status)
            )
            detail = text.strip().splitlines()
            results.append(SlotResult(index, model, "failed", error=(detail or ["–"])[0][:300]))
        else:
            results.append(SlotResult(index, model, "pending"))
    return results


def panel_summary(store: EngineStore, run: Run, task: Task, sha: str) -> PanelSummary:
    return summarize(sha, panel_slots(store, run, task, sha))


def decisions(store: EngineStore, run: Run, task: Task, sha: str) -> list[dict[str, Any]]:
    """The user's escalation decisions for ``sha`` in ``run`` (oldest first)."""
    return [
        dict(e.payload)
        for e in store.events(run_id=run.id, limit=_EVENT_SCAN)
        if e.type == DECISION_EVENT
        and e.payload.get("sha") == sha
        and e.payload.get("task_id") == task.id
    ]


def escalation_review(
    store: EngineStore, run: Run, task: Task, sha: str, tag: str
) -> ReviewRecord | None:
    found = [
        r
        for r in store.reviews(task_id=task.id, sha=sha)
        if r.reviewer_role == ESCALATION_ROLE
        and r.run_id == run.id
        and r.profile == f"{ESCALATION_ROLE}:{tag}"
    ]
    return found[-1] if found else None


def advisory_view(store: EngineStore, task: Task) -> dict[str, Any] | None:
    """Everything the task page shows about advisory reviews (None if never configured).

    Only the panel of the commit under review (or integrated) is "current"; panels of earlier
    commits are listed as outdated and never merged into the current view.
    """
    reviews = store.reviews(task_id=task.id)
    advisory = [r for r in reviews if is_advisory_role(r.reviewer_role)]
    run_id = task.run_id or (advisory[-1].run_id if advisory else None)
    if run_id is None:
        return None
    run = store.get_run(run_id)
    if not run.settings.advisory_review_models and not advisory:
        return None
    sha = task.head_sha or task.integrated_sha or ""
    current = (
        summarize(
            sha,
            panel_slots(
                store, run, task, sha, reviews=[r for r in reviews if r.reviewed_sha == sha]
            ),
        )
        if sha
        else None
    )
    stale: dict[str, int] = {}
    for review in advisory:
        if review.reviewed_sha != sha and is_panel_role(review.reviewer_role):
            stale[review.reviewed_sha] = stale.get(review.reviewed_sha, 0) + 1
    return {
        "run_id": run.id,
        "models": list(run.settings.advisory_review_models),
        "profile": run.settings.advisory_review_effort,
        "escalation_mode": run.settings.advisory_escalation,
        "current": current.to_json() if current else None,
        "outdated": [{"sha": s, "reviews": n} for s, n in stale.items()],
        "escalations": [
            {
                "sha": r.reviewed_sha,
                "current": r.reviewed_sha == sha,
                "harness": r.harness,
                "verdict": r.verdict.value,
                "summary": r.summary,
                "findings": [f.model_dump() for f in r.findings],
                "decision": r.profile.removeprefix(f"{ESCALATION_ROLE}:"),
                "created_at": r.created_at.isoformat(),
            }
            for r in reviews
            if r.reviewer_role == ESCALATION_ROLE
        ],
        "offer_pending": bool(sha) and offer_pending(store, run, task, sha),
        "decisions": decisions(store, run, task, sha) if sha else [],
    }


def offer_pending(store: EngineStore, run: Run, task: Task, sha: str) -> bool:
    """True while ``run`` waits for the user's decision on ``sha``'s advisory findings."""
    if run.state is not RunState.NEEDS_USER or run.active_task_id != task.id:
        return False
    offers = [
        e
        for e in store.events(run_id=run.id, limit=_EVENT_SCAN)
        if e.type == OFFER_EVENT
        and e.payload.get("sha") == sha
        and e.payload.get("task_id") == task.id
    ]
    return len(offers) > len(decisions(store, run, task, sha))


class AdvisorySteps:
    """Advisory panel and extra review (mixin of ``Orchestrator``)."""

    def decide_advisory(self, task_id: str, sha: str, choice: str) -> Run:
        """Record the user's answer to an advisory offer and let the run continue.

        ``choice`` is ``claude-code`` or ``codex-cli`` (one extra, advisory review by that
        provider) or ``continue`` (no extra review). Only the open offer for exactly the
        commit under review can be answered; a stale page cannot decide for a newer commit.
        """
        if choice not in (*ESCALATION_HARNESSES, "continue"):
            raise ValueError(f"unknown choice {choice!r}")
        task = self.store.get_task(task_id)
        if task.run_id is None:
            raise ConflictError("the task is not part of a run")
        run = self.store.get_run(task.run_id)
        if task.head_sha != sha:
            raise ConflictError("the decision refers to another commit than the one under review")
        if not offer_pending(self.store, run, task, sha):
            raise ConflictError("no advisory decision is pending for this commit")
        done = len(decisions(self.store, run, task, sha))
        self.store.add_event(
            run.project_id,
            EventIn(
                DECISION_EVENT,
                f"{task.key}: user decided on the advisory findings for {sha[:12]}: {choice}",
                dedup_key=f"{task.id}:{sha}:{run.id}:advisory-decision:{done + 1}",
                payload={
                    "sha": sha,
                    "run_id": run.id,
                    "task_id": task.id,
                    "choice": choice,
                    "number": done + 1,
                },
            ),
            run_id=run.id,
            task_id=task.id,
        )
        return self.control(run.id, "resume")

    def _advisory_panel(
        self,
        run: Run,
        task: Task,
        agents: AgentSet,
        repo: GitRepo,
        sha: str,
        cancel: threading.Event,
    ) -> bool:
        """True once every advisory slot of ``sha`` is done or failed; else runs one call."""
        if not run.settings.advisory_review_models:
            return True
        slots = panel_slots(self.store, run, task, sha)
        todo = [s for s in slots if s.status in ("pending", "running")]
        if not todo:
            return True
        slot = todo[0]
        prefix = _slot_prefix(run, task, slot.role, sha)
        calls = [
            c
            for c in self.store.list_agent_calls(task_id=task.id)
            if c.idempotency_key.startswith(prefix)
        ]
        if slot.status == "running":
            # Steps run one at a time under the scheduler lease: a running record is a crash.
            for call in calls:
                if call.status == "running" and not self.store.interrupt_call(
                    call.id,
                    "the outcome of this advisory call was not recorded",
                    lease=self._tick_lease,
                ):
                    raise ConflictError("an advisory call of this task changed meanwhile")
            return False
        self._advisory_call(run, task, agents, repo, sha, slot, len(calls) + 1, cancel)
        return False

    def _advisory_call(
        self,
        run: Run,
        task: Task,
        agents: AgentSet,
        repo: GitRepo,
        sha: str,
        slot: SlotResult,
        number: int,
        cancel: threading.Event,
    ) -> None:
        reviewer = agents.advisory[slot.slot] if slot.slot < len(agents.advisory) else None
        role = slot.role
        effort = run.settings.advisory_review_effort
        log = self._log_path(run, task, f"{role}-n{number}")
        call, created = self.store.start_agent_call(
            run_id=run.id,
            task_id=task.id,
            idempotency_key=_slot_prefix(run, task, role, sha) + f"n{number}",
            role=role,
            harness=reviewer.harness if reviewer is not None else "ollama",
            requested_model=slot.model,
            effort=effort,
            log_path=str(log),
            kind="advisory-review",
        )
        if not created:
            return
        material = build_material(
            repo,
            task.base_sha or "",
            sha,
            inline=True,
            diff_budget=run.settings.review_diff_budget_kb * 1000,
        )
        problem = None
        if reviewer is None:
            problem = "kein beratender Prüfer für diesen Platz eingerichtet"
        elif not material.complete:
            problem = (
                "Änderung zu groß für eine vollständige lokale Prüfung "
                f"({len(material.omitted_diffs)} Datei(en) über der Grenze)"
            )
        if problem:
            self.store.finish_agent_call(
                call.id,
                status="failed",
                error_category=ErrorCategory.POLICY_BLOCK.value,
                error_detail=problem,
            )
            self._event(
                run,
                task,
                "advisory_review_failed",
                f"{task.key}: advisory reviewer {slot.slot + 1} ({slot.model}) skipped: {problem}",
                payload={"sha": sha, "role": role, "model": slot.model, "reason": problem},
            )
            return
        if reviewer is None:  # narrowed above; kept for the type checker
            return
        checkout = self.data_dir / "checkouts" / task.id / f"{role}-a{task.attempt}"
        coverage = material.coverage()
        earlier = self._earlier_reviews(task, sha)

        def invoke() -> ReviewResult:
            self._fresh_checkout(repo, checkout, sha)
            contents = tuple(
                (f.path, (f"Outline:\n{f.outline}\n\n" if f.outline else "") + f.text)
                for f in material.files
                if f.mode in ("full", "excerpt")
            )
            self._event(
                run,
                task,
                "advisory_review_started",
                f"{task.key}: advisory review {slot.slot + 1}/"
                f"{len(run.settings.advisory_review_models)} of {sha} by {slot.model} "
                f"(profile {effort}, own context)",
                payload={"sha": sha, "role": role, "model": slot.model, "call_id": call.id},
            )
            request = ReviewRequest(
                task_key=task.key,
                title=task.title,
                description=task.description,
                acceptance=task.acceptance,
                checkout=checkout,
                base_sha=task.base_sha or "",
                sha=sha,
                diff="".join(c.diff for c in material.changes),
                diff_truncated=not material.diff_complete,
                attempt=task.attempt,
                test_summary=self._test_summary(task, sha),
                previous_findings=tuple(dedupe([f for r in earlier for f in r.findings])[-30:]),
                previous_sha=earlier[-1].reviewed_sha if earlier else None,
                test_output=self._last_test_output(task, sha),
                file_contents=contents,
                can_read_files=False,
                model=slot.model,
                effort=effort,
                timeout_seconds=run.settings.reviewer_timeout_minutes * 60,
                log_path=log,
                work_dir=self.data_dir / "checkouts" / task.id / f"{role}-a{task.attempt}-io",
                isolation=run.settings.isolation,
                read_roots=self._runtime_roots(run),
                cancel=cancel,
                project_rules=rules_for(
                    run.settings.project_rules, run.settings.project_rules_roles, "reviewer"
                ),
                coverage_manifest=material.manifest(),
            )
            return reviewer.review(request)

        try:
            result = self._call_agent(call, reviewer.harness, invoke)
        except AgentError as exc:
            if exc.category is ErrorCategory.CANCELLED:
                raise
            # Advisory: the failure is recorded and shown; the task goes on (no provider switch).
            self._event(
                run,
                task,
                "advisory_review_failed",
                f"{task.key}: advisory reviewer {slot.slot + 1} ({slot.model}) failed: "
                f"{exc.category.value}: {str(exc)[:300]}",
                payload={
                    "sha": sha,
                    "role": role,
                    "model": slot.model,
                    "category": exc.category.value,
                    "reason": str(exc)[:500],
                },
            )
            return
        finally:
            repo.remove_worktree(checkout)
        self.store.add_review(
            task_id=task.id,
            run_id=run.id,
            attempt=task.attempt,
            reviewer_role=role,
            harness=reviewer.harness,
            requested_model=slot.model,
            observed_model=result.observed_model,
            effort=effort,
            session_id=result.session_id,
            reviewed_sha=sha,
            verdict=result.verdict,
            summary=result.summary,
            findings=result.findings,
            profile=PANEL_PROFILE,
            settings_version=run.settings_version,
            independence=independence_of(agents, reviewer.harness),
            requested_checks=(),  # advisory reviewers cannot make AIDO run anything
            context_complete=result.context_complete,
            missing_context=result.missing_context,
            coverage=coverage,
        )
        self._event(
            run,
            task,
            "advisory_review_recorded",
            f"{task.key}: advisory reviewer {slot.slot + 1} ({slot.model}) {result.verdict} "
            f"for {sha} with {len(result.findings)} finding(s)",
            payload={
                "sha": sha,
                "role": role,
                "model": slot.model,
                "observed_model": result.observed_model,
                "verdict": result.verdict.value,
                "findings": len(result.findings),
                "blocking": sum(1 for f in result.findings if f.severity in BLOCKING_SEVERITIES),
                "context_complete": result.context_complete,
                "usage": result.usage,
            },
        )

    def _advisory_hold(
        self,
        run: Run,
        task: Task,
        agents: AgentSet,
        repo: GitRepo,
        sha: str,
        cancel: threading.Event,
    ) -> bool:
        """Called after the gate approved ``sha``; True if the approval must wait (or is undone)."""
        mode = run.settings.advisory_escalation
        if not run.settings.advisory_review_models or mode == "off":
            return False
        summary = panel_summary(self.store, run, task, sha)
        if not summary.needs_attention:
            return False
        made = decisions(self.store, run, task, sha)
        if made:
            choice, tag = str(made[-1].get("choice")), f"d{len(made)}"
        elif mode in ESCALATION_HARNESSES:
            choice, tag = mode, "auto"  # the user's standing permission (project setting)
        else:
            self._advisory_offer(run, task, sha, summary, len(made), None)
            return True
        if choice == "continue":
            return False
        if choice not in ESCALATION_HARNESSES:
            self._advisory_offer(run, task, sha, summary, len(made), f"unknown choice {choice!r}")
            return True
        review = escalation_review(self.store, run, task, sha, tag)
        if review is None:
            prefix = _slot_prefix(run, task, ESCALATION_ROLE, sha)
            key = prefix + tag
            earlier_call = next(
                (
                    c
                    for c in self.store.list_agent_calls(task_id=task.id)
                    if c.idempotency_key == key
                ),
                None,
            )
            if earlier_call is not None:
                if earlier_call.status == "running" and not self.store.interrupt_call(
                    earlier_call.id,
                    "the outcome of this call was not recorded",
                    lease=self._tick_lease,
                ):
                    raise ConflictError("an advisory call of this task changed meanwhile")
                text = (
                    "Ergebnis wurde nicht gespeichert"
                    if earlier_call.status == "done"
                    else (earlier_call.error_detail or earlier_call.status)
                )
                reason = text.strip().splitlines()
                self._advisory_offer(
                    run,
                    task,
                    sha,
                    summary,
                    len(made),
                    f"die Zusatzprüfung durch {choice} kam nicht zustande: "
                    f"{(reason or ['–'])[0][:300]}",
                )
                return True
            if self._escalation_paused(run, task, choice):
                return True
            self._escalation_call(run, task, agents, repo, sha, summary, choice, key, tag, cancel)
            review = escalation_review(self.store, run, task, sha, tag)
            if review is None:
                return True  # failed: the next tick offers the decision again
        objections = [f for f in review.findings if f.severity in BLOCKING_SEVERITIES]
        if review.verdict is Verdict.CHANGES_REQUESTED or objections:
            self._request_changes(run, task, list(review.findings), source="advisory-escalation")
            return True
        if not review.fully_covered:
            # An approval of code the extra reviewer did not (fully) see resolves nothing.
            missing = "; ".join(review.missing_context) or "Kontext unvollständig"
            self._advisory_offer(
                run,
                task,
                sha,
                summary,
                len(made),
                f"die Zusatzprüfung durch {choice} gab ohne vollständigen Kontext frei ({missing})",
            )
            return True
        return False

    def _advisory_offer(
        self,
        run: Run,
        task: Task,
        sha: str,
        summary: PanelSummary,
        decided: int,
        problem: str | None,
    ) -> None:
        serious = summary.open_blocking
        security = sum(1 for f in serious if f.security)
        reason = (
            f"{task.key}: Die verbindliche Prüfung gibt {sha[:12]} frei, aber lokale "
            f"Zusatzprüfer melden {len(serious)} schwerwiegende(n) Einwand/Einwände"
            + (f", davon {security} sicherheitsrelevant" if security else "")
            + ". Bitte entscheiden: zusätzliche Prüfung durch Claude oder Codex, oder ohne "
            "Zusatzprüfung fortsetzen." + (f" Hinweis: {problem}." if problem else "")
        )
        self.store.update_run(
            run.id,
            state=RunState.NEEDS_USER,
            state_reason=reason,
            events=[
                EventIn(
                    OFFER_EVENT,
                    reason,
                    dedup_key=f"{task.id}:{sha}:{run.id}:advisory-offer:{decided}",
                    payload={
                        "sha": sha,
                        "run_id": run.id,
                        "task_id": task.id,
                        "status": summary.status,
                        "open_blocking": len(serious),
                        "security": security,
                        "problem": problem,
                        "choices": ["claude-code", "codex-cli", "continue"],
                    },
                )
            ],
        )
        self._checkpoint(run.id, task, f"advisory decision for {sha} needed")

    def _escalation_paused(self, run: Run, task: Task, harness: str) -> bool:
        """Respect the provider's usage precaution before an extra call (wait, never switch)."""
        pause = self.quota_pause_for(harness, run.settings, fresh=True)
        if pause is None:
            return False
        percent = round(pause.utilization * 100)
        self.store.update_run(
            run.id,
            state=RunState.WAITING_LIMIT,
            resume_at=pause.resume_at,
            state_reason=f"usage precaution before the extra review: {pause.window} at "
            f"{percent}% (threshold {pause.threshold}%) until {pause.resume_at.isoformat()}",
            events=[
                EventIn(
                    "waiting_limit",
                    f"{task.key}: {harness} {pause.window} window at {percent}% before the extra "
                    f"advisory review; waiting until {pause.resume_at.isoformat()}",
                    payload=pause.payload(),
                )
            ],
        )
        self._checkpoint(run.id, task, f"extra review after {pause.resume_at.isoformat()}")
        return True

    def _escalation_call(
        self,
        run: Run,
        task: Task,
        agents: AgentSet,
        repo: GitRepo,
        sha: str,
        summary: PanelSummary,
        harness: str,
        key: str,
        tag: str,
        cancel: threading.Event,
    ) -> None:
        reviewer = agents.escalation.get(harness)
        same = harness == run.settings.reviewer_harness
        model = (
            run.settings.reviewer_model if same and run.settings.reviewer_model != AUTO else None
        )
        effort = (
            run.settings.reviewer_effort if same and run.settings.reviewer_effort != AUTO else None
        )
        log = self._log_path(run, task, f"advisory-escalation-{tag}")
        call, created = self.store.start_agent_call(
            run_id=run.id,
            task_id=task.id,
            idempotency_key=key,
            role=ESCALATION_ROLE,
            harness=harness,
            requested_model=model,
            effort=effort,
            log_path=str(log),
            kind="advisory-escalation",
            stream_path=str(log.with_suffix(".jsonl")),
        )
        if not created:
            return
        if reviewer is None:
            self.store.finish_agent_call(
                call.id,
                status="failed",
                error_category=ErrorCategory.POLICY_BLOCK.value,
                error_detail=f"{harness} ist für Zusatzprüfungen nicht verfügbar",
            )
            return
        from aido.agents.capabilities import needs_inline_material

        inline = needs_inline_material(harness, run.settings.isolation)
        material = build_material(
            repo,
            task.base_sha or "",
            sha,
            inline=inline,
            diff_budget=run.settings.review_diff_budget_kb * 1000,
        )
        if not material.complete:
            self.store.finish_agent_call(
                call.id,
                status="failed",
                error_category=ErrorCategory.POLICY_BLOCK.value,
                error_detail=(
                    "Änderung zu groß für eine vollständige Zusatzprüfung "
                    f"({len(material.omitted_diffs)} Datei(en) über der Grenze)"
                ),
            )
            return
        checkout = self.data_dir / "checkouts" / task.id / f"advisory-escalation-a{task.attempt}"
        coverage = material.coverage()
        disputed = escalation_findings(summary)

        def invoke() -> ReviewResult:
            self._fresh_checkout(repo, checkout, sha)
            contents = tuple(
                (f.path, (f"Outline:\n{f.outline}\n\n" if f.outline else "") + f.text)
                for f in material.files
                if f.mode in ("full", "excerpt")
            )
            self._event(
                run,
                task,
                "advisory_escalation_started",
                f"{task.key}: extra review of {sha} by {harness} to verify "
                f"{len(disputed)} advisory finding(s)",
                payload={"sha": sha, "harness": harness, "call_id": call.id, "tag": tag},
            )
            earlier = self._earlier_reviews(task, sha)
            request = ReviewRequest(
                task_key=task.key,
                title=task.title,
                description=task.description,
                acceptance=task.acceptance,
                checkout=checkout,
                base_sha=task.base_sha or "",
                sha=sha,
                diff="".join(c.diff for c in material.changes),
                diff_truncated=not material.diff_complete,
                attempt=task.attempt,
                test_summary=self._test_summary(task, sha),
                previous_findings=tuple(dedupe([f for r in earlier for f in r.findings])[-30:]),
                previous_sha=earlier[-1].reviewed_sha if earlier else None,
                test_output=self._last_test_output(task, sha),
                file_contents=contents,
                can_read_files=not material.inline,
                model=model,
                effort=effort,
                timeout_seconds=run.settings.reviewer_timeout_minutes * 60,
                log_path=log,
                stream_path=log.with_suffix(".jsonl"),
                work_dir=self.data_dir
                / "checkouts"
                / task.id
                / f"advisory-escalation-a{task.attempt}-io",
                isolation=run.settings.isolation,
                read_roots=self._runtime_roots(run),
                cancel=cancel,
                project_rules=rules_for(
                    run.settings.project_rules, run.settings.project_rules_roles, "reviewer"
                ),
                coverage_manifest=material.manifest(),
                advisory_findings=disputed,
            )
            return reviewer.review(request)

        try:
            result = self._call_agent(call, harness, invoke)
        except AgentError as exc:
            if exc.category is ErrorCategory.CANCELLED:
                raise
            self._event(
                run,
                task,
                "advisory_escalation_failed",
                f"{task.key}: extra review by {harness} failed: {exc.category.value}: "
                f"{str(exc)[:300]}",
                payload={"sha": sha, "harness": harness, "category": exc.category.value},
            )
            return
        finally:
            repo.remove_worktree(checkout)
        self.store.add_review(
            task_id=task.id,
            run_id=run.id,
            attempt=task.attempt,
            reviewer_role=ESCALATION_ROLE,
            harness=harness,
            requested_model=model,
            observed_model=result.observed_model,
            effort=effort,
            session_id=result.session_id,
            reviewed_sha=sha,
            verdict=result.verdict,
            summary=result.summary,
            findings=result.findings,
            profile=f"{ESCALATION_ROLE}:{tag}",
            settings_version=run.settings_version,
            independence=independence_of(agents, harness),
            requested_checks=(),
            context_complete=result.context_complete,
            missing_context=result.missing_context,
            coverage=coverage,
        )
        self._event(
            run,
            task,
            "advisory_escalation_recorded",
            f"{task.key}: extra review by {harness}: {result.verdict} for {sha} with "
            f"{len(result.findings)} finding(s)",
            payload={
                "sha": sha,
                "harness": harness,
                "verdict": result.verdict.value,
                "findings": len(result.findings),
                "tag": tag,
                "usage": result.usage,
            },
        )


def independence_of(agents: AgentSet, harness: str) -> str:
    return "same-provider" if agents.worker.harness == harness else "separate-provider"
