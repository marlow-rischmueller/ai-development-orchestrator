"""Deterministic mock agents: exercise the whole engine without any model usage.

``MockWorker`` writes ``aido-mock/<task key>.md`` in the worktree (a new line
per attempt). ``MockReviewer`` approves unless the task description contains
``[mock-review:changes=N]``; then the first N attempts get one concrete
finding each. ``[mock-question]`` in the description makes the first worker
attempt ask the user a question (until a user note exists). ``MockPlanner``
turns every non-empty line of the request into one task that depends on the
previous one. Results depend only on persisted data, so they are
reproducible across restarts.
"""

from __future__ import annotations

import re

from aido.agents.base import (
    PlanRequest,
    PlanResult,
    ReviewRequest,
    ReviewResult,
    WorkerRequest,
    WorkerResult,
)
from aido.models import Finding, Verdict

_CHANGES = re.compile(r"\[mock-review:changes=(\d)\]")
_CHECK = re.compile(r"\[mock-review:check=([a-z0-9][a-z0-9_\-]{0,39})\]")
# "[mock-review:incomplete]": every approval says context is missing;
# "[mock-review:incomplete-once]": only until AIDO provided the requested context.
_INCOMPLETE = re.compile(r"\[mock-review:incomplete(-once)?\]")


class MockWorker:
    harness = "mock-worker"
    live_messages = False

    def implement(self, request: WorkerRequest) -> WorkerResult:
        if "[mock-question]" in request.description and not request.user_notes:
            return WorkerResult(
                summary="AIDO-QUESTION: Soll die Ausgabe auf Deutsch oder Englisch sein?",
                observed_model="mock",
                question="Soll die Ausgabe auf Deutsch oder Englisch sein?",
            )
        target = request.worktree / "aido-mock" / f"{request.task_key}.md"
        target.parent.mkdir(parents=True, exist_ok=True)
        lines = [] if not target.exists() else target.read_text(encoding="utf-8").splitlines()
        if not lines:
            lines = [f"# {request.task_key}: {request.title}", ""]
        lines.append(f"- attempt {request.attempt} ({request.kind})")
        for finding in request.feedback:
            lines.append(f"  - addressed: {finding.title}")
        for note in request.user_notes:
            lines.append(f"  - user note: {note}")
        target.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return WorkerResult(
            summary=f"mock {request.kind} attempt {request.attempt}",
            observed_model="mock",
            session_id=f"mock-session-{request.task_key}",
        )


class MockReviewer:
    harness = "mock-reviewer"
    role = "reviewer"
    # Check ids an approving mock review asks for (tests; "[mock-review:check=ID]" also works).
    requested_checks: tuple[str, ...] = ()

    def review(self, request: ReviewRequest) -> ReviewResult:
        match = _CHANGES.search(request.description)
        wanted = int(match.group(1)) if match else 0
        if request.attempt <= wanted:
            finding = Finding(
                severity="medium",
                file=f"aido-mock/{request.task_key}.md",
                line=1,
                title=f"mock finding for attempt {request.attempt}",
                explanation="Scripted by [mock-review:changes=N] in the task description.",
            )
            return ReviewResult(
                Verdict.CHANGES_REQUESTED,
                f"mock review of {request.sha[:12]}: changes requested",
                (finding,),
                observed_model="mock",
                context_complete=True,
            )
        checks = tuple(self.requested_checks) + tuple(_CHECK.findall(request.description))
        incomplete = _INCOMPLETE.search(request.description)
        if incomplete and not (incomplete.group(1) and request.reload_sections):
            return ReviewResult(
                Verdict.APPROVED,
                f"mock review of {request.sha[:12]}: approved, but context was missing",
                requested_checks=checks,
                observed_model="mock",
                context_complete=False,
                missing_context=(f"aido-mock/{request.task_key}.md:1-2",),
            )
        return ReviewResult(
            Verdict.APPROVED,
            f"mock review of {request.sha[:12]}: approved",
            requested_checks=checks,
            observed_model="mock",
            context_complete=True,
        )


class MockPlanner:
    harness = "mock-planner"

    def plan(self, request: PlanRequest) -> PlanResult:
        lines = [
            line.strip(" -*\t") for line in request.request_text.splitlines() if line.strip(" -*\t")
        ]
        tasks = []
        for number, line in enumerate(lines, 1):
            tasks.append(
                {
                    "ref": f"P{number}",
                    "title": line[:120],
                    "description": f"{line}\n\n(Mock-Plan: aus Zeile {number} der Anforderung)",
                    "acceptance": f"Ergebnis von '{line[:60]}' ist durch Tests belegt.",
                    "priority": number * 10,
                    "depends_on": [f"P{number - 1}"] if number > 1 else [],
                    "relevant_files": [],
                    "size": "S",
                }
            )
        return PlanResult(
            {
                "summary": f"Mock-Plan mit {len(tasks)} Aufgabe(n) für {request.project_name}.",
                "tasks": tasks,
                "risks": [],
                "questions": [],
                "assumptions": ["Mock-Planer: jede Zeile ist eine Aufgabe."],
            },
            observed_model="mock",
        )
