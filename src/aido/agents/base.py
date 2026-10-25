"""Agent adapter contract.

The scheduler builds requests only from persisted, validated task data; agent
output never decides what runs next. Workers edit files in their worktree and
do not commit (AIDO commits). Reviewers get a frozen, detached checkout of
exactly the commit they review and report a structured verdict.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Protocol

from aido.models import ErrorCategory, Finding, Verdict


class AgentError(Exception):
    """An agent call did not produce a usable result."""

    def __init__(
        self,
        category: ErrorCategory,
        message: str,
        *,
        reset_at: datetime | None = None,
        detail: str | None = None,
        session_id: str | None = None,
    ) -> None:
        super().__init__(message)
        self.category = category
        self.reset_at = reset_at
        self.detail = detail
        self.session_id = session_id


@dataclass(frozen=True)
class WorkerRequest:
    task_key: str
    title: str
    description: str
    acceptance: str
    worktree: Path
    branch: str
    attempt: int
    kind: str  # "implement" or "correct"
    feedback: tuple[Finding, ...] = ()
    test_command: tuple[str, ...] | None = None
    model: str | None = None
    effort: str | None = None
    timeout_seconds: float = 2700.0
    log_path: Path | None = None
    session_id: str | None = None
    cancel: threading.Event = field(default_factory=threading.Event)


@dataclass(frozen=True)
class WorkerResult:
    summary: str
    session_id: str | None = None
    observed_model: str | None = None


@dataclass(frozen=True)
class ReviewRequest:
    task_key: str
    title: str
    description: str
    acceptance: str
    checkout: Path  # detached worktree at ``sha``
    base_sha: str
    sha: str
    diff: str
    diff_truncated: bool
    attempt: int
    test_summary: str
    previous_findings: tuple[Finding, ...] = ()
    model: str | None = None
    effort: str | None = None
    timeout_seconds: float = 1200.0
    log_path: Path | None = None
    work_dir: Path | None = None  # private scratch directory for schema/output files
    cancel: threading.Event = field(default_factory=threading.Event)


@dataclass(frozen=True)
class ReviewResult:
    verdict: Verdict
    summary: str
    findings: tuple[Finding, ...] = ()
    session_id: str | None = None
    observed_model: str | None = None


class Worker(Protocol):
    harness: str

    def implement(self, request: WorkerRequest) -> WorkerResult: ...


class Reviewer(Protocol):
    harness: str
    role: str

    def review(self, request: ReviewRequest) -> ReviewResult: ...
