"""Deterministic mock agents: exercise the whole engine without any model usage.

``MockWorker`` writes ``aido-mock/<task key>.md`` in the worktree (a new line
per attempt). ``MockReviewer`` approves unless the task description contains
``[mock-review:changes=N]``; then the first N attempts get one concrete
finding each. The verdict depends only on persisted data (attempt number), so
it is reproducible across restarts.
"""

from __future__ import annotations

import re

from aido.agents.base import ReviewRequest, ReviewResult, WorkerRequest, WorkerResult
from aido.models import Finding, Verdict

_CHANGES = re.compile(r"\[mock-review:changes=(\d)\]")


class MockWorker:
    harness = "mock-worker"

    def implement(self, request: WorkerRequest) -> WorkerResult:
        target = request.worktree / "aido-mock" / f"{request.task_key}.md"
        target.parent.mkdir(parents=True, exist_ok=True)
        lines = [] if not target.exists() else target.read_text(encoding="utf-8").splitlines()
        if not lines:
            lines = [f"# {request.task_key}: {request.title}", ""]
        lines.append(f"- attempt {request.attempt} ({request.kind})")
        for finding in request.feedback:
            lines.append(f"  - addressed: {finding.title}")
        target.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return WorkerResult(
            summary=f"mock {request.kind} attempt {request.attempt}", observed_model="mock"
        )


class MockReviewer:
    harness = "mock-reviewer"
    role = "reviewer"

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
            )
        return ReviewResult(
            Verdict.APPROVED, f"mock review of {request.sha[:12]}: approved", observed_model="mock"
        )
