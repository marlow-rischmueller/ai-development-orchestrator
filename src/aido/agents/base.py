"""Agent adapter contract.

The scheduler builds requests only from persisted, validated task data; agent
output never decides what runs next. Workers edit files in their worktree and
do not commit (AIDO commits). Reviewers get a frozen, detached checkout of
exactly the commit they review and report a structured verdict. Planners read
the project and propose tasks; nothing they say is applied without the user.

Any harness (Claude Code, Codex CLI, mocks) can fill any role; the
orchestrator records which one did and how independent a review was.
"""

from __future__ import annotations

import threading
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Protocol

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
        usage: Mapping[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.category = category
        self.reset_at = reset_at
        self.detail = detail
        self.session_id = session_id
        self.usage = dict(usage) if usage else None


class MessageChannel(Protocol):
    """User messages for a running worker session (live delivery)."""

    def pending(self) -> list[tuple[str, str]]:
        """Undelivered messages as (id, text)."""
        ...

    def delivered(self, message_id: str) -> None: ...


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
    stream_path: Path | None = None
    session_id: str | None = None
    # Continue this earlier CLI session (corrections keep the worker's context).
    resume_session_id: str | None = None
    isolation: str = "none"  # "sandbox": project code may only run inside the sandbox
    # What the worker may run to check its work: the approved test argv (no isolation)
    # or AIDO's sandbox wrapper; None = the worker does not run tests itself.
    self_test: tuple[str, ...] | None = None
    extra_env: Mapping[str, str] = field(default_factory=dict)
    read_roots: tuple[Path, ...] = ()  # runtime directories for sandbox profiles
    user_notes: tuple[str, ...] = ()
    messages: MessageChannel | None = None
    # The agent works through a general shell (Codex) rather than file tools (Claude Code).
    shell_worker: bool = False
    # Rules the user approved for this project (see aido.agents.rules).
    project_rules: str = ""
    cancel: threading.Event = field(default_factory=threading.Event)


@dataclass(frozen=True)
class WorkerResult:
    summary: str
    session_id: str | None = None
    observed_model: str | None = None
    usage: dict[str, Any] | None = None
    rate_limits: dict[str, Any] | None = None
    question: str | None = None  # the worker needs a decision from the user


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
    # For re-reviews: the previously reviewed commit and the change since then.
    previous_sha: str | None = None
    incremental_diff: str | None = None
    incremental_truncated: bool = False
    test_output: str = ""
    # Full text of the changed files, for reviewers that cannot read files themselves.
    file_contents: tuple[tuple[str, str], ...] = ()
    model: str | None = None
    effort: str | None = None
    timeout_seconds: float = 1200.0
    log_path: Path | None = None
    stream_path: Path | None = None
    work_dir: Path | None = None  # private scratch directory for schema/output files
    isolation: str = "none"
    read_roots: tuple[Path, ...] = ()
    cancel: threading.Event = field(default_factory=threading.Event)
    # Allowlisted extra checks the reviewer may ask AIDO to run: (id, command line).
    available_checks: tuple[tuple[str, str], ...] = ()
    project_rules: str = ""
    # What the reviewer has in front of it (aido.engine.review_context), one line per file.
    coverage_manifest: str = ""
    # False for reviewers that cannot open files (isolated Codex without a shell).
    can_read_files: bool = True
    # Context the reviewer asked for in the previous call of this commit: (heading, text).
    reload_sections: tuple[tuple[str, str], ...] = ()
    reload_unresolved: tuple[str, ...] = ()
    # Extra (advisory) review only: unconfirmed findings of local reviewers to verify.
    advisory_findings: tuple[Finding, ...] = ()


@dataclass(frozen=True)
class ReviewResult:
    verdict: Verdict
    summary: str
    findings: tuple[Finding, ...] = ()
    requested_checks: tuple[str, ...] = ()
    session_id: str | None = None
    observed_model: str | None = None
    usage: dict[str, Any] | None = None
    rate_limits: dict[str, Any] | None = None
    context_complete: bool | None = None
    missing_context: tuple[str, ...] = ()


@dataclass(frozen=True)
class PlanRequest:
    project_name: str
    repo: Path  # read-only view of the project (a detached checkout)
    request_text: str
    context_text: str = ""
    existing_tasks: tuple[str, ...] = ()
    # File list and README excerpt, for planners that cannot read the project themselves.
    overview: str = ""
    model: str | None = None
    effort: str | None = None
    timeout_seconds: float = 1200.0
    log_path: Path | None = None
    stream_path: Path | None = None
    work_dir: Path | None = None
    isolation: str = "none"
    read_roots: tuple[Path, ...] = ()
    project_rules: str = ""
    cancel: threading.Event = field(default_factory=threading.Event)


@dataclass(frozen=True)
class PlanResult:
    plan: dict[str, Any]
    session_id: str | None = None
    observed_model: str | None = None
    usage: dict[str, Any] | None = None
    rate_limits: dict[str, Any] | None = None


class Worker(Protocol):
    harness: str
    live_messages: bool

    def implement(self, request: WorkerRequest) -> WorkerResult: ...


class Reviewer(Protocol):
    harness: str
    role: str

    def review(self, request: ReviewRequest) -> ReviewResult: ...


class Planner(Protocol):
    harness: str

    def plan(self, request: PlanRequest) -> PlanResult: ...
