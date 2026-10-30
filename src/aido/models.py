"""Domain types shared by storage, engine, agents and web layer."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, field_validator, model_validator

# Model names and effort levels end up on agent command lines; keep them boring.
SAFE_TOKEN_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:\-\[\]]{0,63}")
COMMAND_ID_RE = re.compile(r"[a-z0-9][a-z0-9_\-]{0,39}")
CLAUDE_EFFORTS = ("low", "medium", "high", "xhigh", "max")
# Model/effort value that lets AIDO choose within the role's provider (aido.engine.routing).
AUTO = "auto"
# Union of what codex-cli 0.164 reports per model (the catalog narrows it per model).
CODEX_EFFORTS = ("minimal", "low", "medium", "high", "xhigh", "max", "ultra")


class TaskStatus(StrEnum):
    QUEUED = "queued"
    IMPLEMENTING = "implementing"
    TESTING = "testing"
    REVIEWING = "reviewing"
    CHANGES_REQUESTED = "changes_requested"
    CORRECTING = "correcting"
    APPROVED = "approved"
    INTEGRATING = "integrating"
    INTEGRATED = "integrated"
    COMPLETED = "completed"
    BLOCKED = "blocked"
    CANCELLED = "cancelled"


# Statuses in which a task is owned by a run and must be driven to an end state.
ACTIVE_TASK_STATUSES = frozenset(
    {
        TaskStatus.IMPLEMENTING,
        TaskStatus.TESTING,
        TaskStatus.REVIEWING,
        TaskStatus.CHANGES_REQUESTED,
        TaskStatus.CORRECTING,
        TaskStatus.APPROVED,
        TaskStatus.INTEGRATING,
        TaskStatus.INTEGRATED,
    }
)
# A dependency counts as satisfied only once its code is on the integration branch.
DONE_TASK_STATUSES = frozenset({TaskStatus.INTEGRATED, TaskStatus.COMPLETED})


class RunState(StrEnum):
    RUNNING = "running"
    PAUSED = "paused"
    WAITING_LIMIT = "waiting_limit"
    WAITING_WINDOW = "waiting_window"
    # A local model server (Ollama) is unreachable; checked again at resume_at.
    WAITING_PROVIDER = "waiting_provider"
    STOPPED = "stopped"
    NEEDS_USER = "needs_user"
    COMPLETED = "completed"
    CANCELLED = "cancelled"


class RunControl(StrEnum):
    NONE = "none"
    PAUSE = "pause"
    STOP_AFTER_CURRENT = "stop_after_current"
    STOP_NOW = "stop_now"


class ErrorCategory(StrEnum):
    RATE_LIMIT = "rate_limit"
    WEEKLY_LIMIT = "weekly_limit"
    AUTH_EXPIRED = "auth_expired"
    NETWORK_ERROR = "network_error"
    TOOL_CRASH = "tool_crash"
    TIMEOUT = "timeout"
    CANCELLED = "cancelled"
    POLICY_BLOCK = "policy_block"
    BAD_OUTPUT = "bad_output"
    UNKNOWN = "unknown"


LIMIT_CATEGORIES = frozenset({ErrorCategory.RATE_LIMIT, ErrorCategory.WEEKLY_LIMIT})
# Errors a human has to fix; retrying would only burn quota.
USER_ACTION_CATEGORIES = frozenset({ErrorCategory.AUTH_EXPIRED, ErrorCategory.POLICY_BLOCK})


class Verdict(StrEnum):
    APPROVED = "approved"
    CHANGES_REQUESTED = "changes_requested"
    REVIEW_FAILED = "review_failed"
    UNKNOWN = "unknown"


Severity = Literal["critical", "high", "medium", "low", "info"]
BLOCKING_SEVERITIES = frozenset({"critical", "high"})


class Finding(BaseModel):
    model_config = ConfigDict(extra="ignore", frozen=True)

    severity: Severity = "medium"
    file: str = ""
    line: int | None = None
    title: str = Field(default="", max_length=500)
    explanation: str = Field(default="", max_length=8000)

    def dedup_key(self) -> tuple[str, int | None, str]:
        return (self.file.strip().replace("\\", "/"), self.line, self.title.strip().lower())


AgentMode = Literal["mock", "real"]
ReviewProfile = Literal["single-review"]
Harness = Literal["claude-code", "codex-cli", "ollama"]
Isolation = Literal["sandbox", "none"]
MergeMode = Literal["integration", "target"]
# Ollama has no effort levels; its "effort" is a generation profile (config.yaml: ollama).
OLLAMA_EFFORTS = ("standard", "long", "reasoning")
HARNESS_EFFORTS: dict[str, tuple[str, ...]] = {
    "claude-code": CLAUDE_EFFORTS,
    "codex-cli": CODEX_EFFORTS,
    "ollama": OLLAMA_EFFORTS,
}
HARNESS_LABELS = {
    "claude-code": "Claude Code",
    "codex-cli": "Codex CLI",
    "ollama": "Ollama (lokal)",
}
# A local model and its exact version: "<tag>@<64-hex digest>".
OLLAMA_MODEL_VERSION_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:\-]{0,63}@[0-9a-f]{64}")
OLLAMA_MODEL_TAG_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/\-]{0,99}")
ROLES = ("worker", "reviewer", "planner")


class ProjectSettings(BaseModel):
    """Per-project settings, validated on every write; versioned for conflict detection."""

    model_config = ConfigDict(extra="forbid")

    base_branch: str = Field(default="", max_length=200)  # "" = branch checked out at run start
    agent_mode: AgentMode = "mock"
    test_command_id: str | None = None
    # Further allowlisted commands (e.g. lint, type check) that must pass on every commit.
    extra_check_ids: list[str] = Field(default_factory=list, max_length=4)
    # Allowlisted commands the reviewer may ask AIDO to run when it has a concrete doubt.
    review_check_ids: list[str] = Field(default_factory=list, max_length=4)
    # "sandbox": project code runs only in the verified OS sandbox. "none" additionally
    # needs the explicit confirmation that the code may run unisolated on this machine.
    isolation: Isolation = "sandbox"
    trusted_local_code: StrictBool = False
    review_profile: ReviewProfile = "single-review"
    max_correction_rounds: int = Field(default=2, ge=0, le=3)
    max_technical_retries: int = Field(default=2, ge=0, le=5)
    worker_harness: Harness = "claude-code"
    worker_model: str = "sonnet"
    worker_effort: str = "high"
    reviewer_harness: Harness = "codex-cli"
    reviewer_model: str = "gpt-6.1-sol"
    reviewer_effort: str = "high"
    planner_harness: Harness = "claude-code"
    planner_model: str = "sonnet"
    planner_effort: str = "high"
    # Bounds of the automatic choice ("auto" model/effort) within each role's provider:
    # allowed models (empty = every usable model of the provider) and the highest effort.
    worker_auto_models: list[str] = Field(default_factory=list, max_length=20)
    worker_auto_max_effort: str = ""
    reviewer_auto_models: list[str] = Field(default_factory=list, max_length=20)
    reviewer_auto_max_effort: str = ""
    planner_auto_models: list[str] = Field(default_factory=list, max_length=20)
    planner_auto_max_effort: str = ""
    # Learn from finished tasks which strength level a task class needs (aido.engine.learning).
    routing_learning: StrictBool = True
    # Corrections continue the worker's previous CLI session (keeps its context).
    resume_worker_session: StrictBool = True
    # The worker may run the approved tests itself (inside the sandbox when isolated).
    worker_self_test: StrictBool = True
    merge_mode: MergeMode = "integration"
    target_branch: str = Field(default="", max_length=200)
    # Separate, explicit permission for updating the project's base branch (e.g. main).
    allow_base_branch_update: StrictBool = False
    # Optional GitHub connection (no model calls; the user's own gh/Git login).
    github_remote: str = Field(default="origin", max_length=100)
    github_auto_push: StrictBool = False  # backup push of the integration branch per task
    github_auto_pr: StrictBool = False  # create/update the run's pull request at the end
    github_auto_merge: StrictBool = False  # also needs allow_base_branch_update
    worker_timeout_minutes: int = Field(default=45, ge=1, le=240)
    reviewer_timeout_minutes: int = Field(default=20, ge=1, le=120)
    planner_timeout_minutes: int = Field(default=20, ge=1, le=120)
    test_timeout_minutes: int = Field(default=15, ge=1, le=120)
    # Upper bound for the diffs one review may contain (all changes are mandatory; a larger
    # change is not reviewed but blocked with the request to split it).
    review_diff_budget_kb: int = Field(default=240, ge=50, le=800)
    # Precautionary pause: no new call of a provider once one of its subscription windows
    # reports at least this utilization (percent); 100 = only at the real limit.
    claude_pause_percent: int = Field(default=90, ge=50, le=100)
    codex_pause_percent: int = Field(default=90, ge=50, le=100)
    # Rules the user wrote and approved for this project's agents (not read from the repo).
    project_rules: str = Field(default="", max_length=8000)
    project_rules_roles: list[Literal["worker", "reviewer", "planner"]] = Field(
        default_factory=lambda: ["worker", "reviewer", "planner"], max_length=3
    )
    # Reviews by local Ollama models are advisory: their objections lead to corrections, but
    # an approval needs this explicit project switch AND the exact model version listed here
    # AND a current, complete suitability assessment for reviews (checked at the gate).
    ollama_binding_reviews: StrictBool = False
    ollama_binding_review_models: list[str] = Field(default_factory=list, max_length=10)
    # Advisory local reviews (aido.engine.advisory): further reviews of the same commit by
    # local models, each in its own fresh context, before the binding review. They never
    # approve anything and never change the gate. A model may be listed twice (separate
    # contexts), which is shown but never counted as independent confirmation.
    advisory_review_models: list[str] = Field(default_factory=list, max_length=4)
    advisory_review_effort: str = Field(default="standard", max_length=40)
    # Serious advisory findings on a commit the gate would pass: "off" only shows them, "ask"
    # pauses the run for the user's decision, a provider name is the user's standing
    # permission to have that provider check them in an extra (advisory) review.
    advisory_escalation: Literal["off", "ask", "claude-code", "codex-cli"] = "ask"

    @field_validator("advisory_review_models")
    @classmethod
    def _advisory_models(cls, value: list[str]) -> list[str]:
        for entry in value:
            if entry == AUTO or not OLLAMA_MODEL_TAG_RE.fullmatch(entry):
                raise ValueError(
                    "advisory reviewers must be local model tags (no automatic choice)"
                )
        return value

    @field_validator("advisory_review_effort")
    @classmethod
    def _advisory_effort(cls, value: str) -> str:
        if value == AUTO or not re.fullmatch(r"[a-z][a-z0-9_-]{0,39}", value):
            raise ValueError("advisory reviews need a named Ollama profile")
        return value

    @field_validator("ollama_binding_review_models")
    @classmethod
    def _model_versions(cls, value: list[str]) -> list[str]:
        for entry in value:
            if not OLLAMA_MODEL_VERSION_RE.fullmatch(entry):
                raise ValueError("binding local reviewers must be given as <tag>@<sha256 digest>")
        return value

    @model_validator(mode="after")
    def _ollama_needs_a_chosen_model(self) -> ProjectSettings:
        # No automatic model choice for local models: recommendations are shown, the user picks.
        for role in ROLES:
            if getattr(self, f"{role}_harness") == "ollama" and (
                getattr(self, f"{role}_model") == AUTO or getattr(self, f"{role}_effort") == AUTO
            ):
                raise ValueError(
                    f"{role}: for Ollama choose a local model and a profile (no automatic choice)"
                )
        return self

    @field_validator("worker_model", "reviewer_model", "planner_model")
    @classmethod
    def _safe_model(cls, value: str) -> str:
        if not SAFE_TOKEN_RE.fullmatch(value):
            raise ValueError("model name may only contain letters, digits and . _ : - [ ]")
        return value

    @field_validator("worker_auto_models", "reviewer_auto_models", "planner_auto_models")
    @classmethod
    def _safe_models(cls, value: list[str]) -> list[str]:
        for model in value:
            if not SAFE_TOKEN_RE.fullmatch(model) or model == AUTO:
                raise ValueError("model name may only contain letters, digits and . _ : - [ ]")
        return value

    @model_validator(mode="after")
    def _efforts_match_harness(self) -> ProjectSettings:
        for role in ROLES:
            harness = getattr(self, f"{role}_harness")
            effort = getattr(self, f"{role}_effort")
            allowed = HARNESS_EFFORTS[harness]
            ceiling = getattr(self, f"{role}_auto_max_effort")
            if ceiling and ceiling not in allowed:
                raise ValueError(
                    f"{role} highest automatic effort {ceiling!r} is not offered by "
                    f"{HARNESS_LABELS[harness]}"
                )
            if effort == AUTO:
                continue
            if effort not in allowed:
                raise ValueError(
                    f"{role} effort {effort!r} is not supported by {HARNESS_LABELS[harness]}; "
                    f"choose one of {', '.join(allowed)}"
                )
        return self

    @field_validator("base_branch", "target_branch")
    @classmethod
    def _branch(cls, value: str) -> str:
        if value and not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._/\-]{0,199}", value):
            raise ValueError("invalid branch name")
        if ".." in value or value.endswith((".lock", "/")):
            raise ValueError("invalid branch name")
        return value

    @field_validator("test_command_id")
    @classmethod
    def _command_id(cls, value: str | None) -> str | None:
        if value is not None and not COMMAND_ID_RE.fullmatch(value):
            raise ValueError("invalid test command id")
        return value

    @field_validator("github_remote")
    @classmethod
    def _remote_name(cls, value: str) -> str:
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._\-]{0,99}", value):
            raise ValueError("invalid remote name")
        return value

    @field_validator("extra_check_ids", "review_check_ids")
    @classmethod
    def _check_ids(cls, value: list[str]) -> list[str]:
        for item in value:
            if not COMMAND_ID_RE.fullmatch(item):
                raise ValueError("invalid check command id")
        if len(set(value)) != len(value):
            raise ValueError("check command ids must be unique")
        return value


class RunLimits(BaseModel):
    """Optional bounds for a run (night mode). Times are local to ``timezone``."""

    model_config = ConfigDict(extra="forbid")

    window_start: str | None = None  # "HH:MM"
    window_end: str | None = None
    timezone: str = "Europe/Berlin"
    max_duration_minutes: int | None = Field(default=None, ge=1, le=7 * 24 * 60)
    max_tasks: int | None = Field(default=None, ge=1, le=100)
    deadline: datetime | None = None

    @field_validator("window_start", "window_end")
    @classmethod
    def _hhmm(cls, value: str | None) -> str | None:
        if value is None or value == "":
            return None
        if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", value):
            raise ValueError("time must be HH:MM (24h)")
        return value

    @field_validator("timezone")
    @classmethod
    def _tz(cls, value: str) -> str:
        from zoneinfo import ZoneInfo

        try:
            ZoneInfo(value)
        except Exception as exc:  # ZoneInfoNotFoundError, ValueError
            raise ValueError("unknown time zone") from exc
        return value


@dataclass(frozen=True)
class Task:
    id: str
    project_id: str
    key: str
    title: str
    description: str
    acceptance: str
    priority: int
    position: int
    status: TaskStatus
    locked: bool
    attempt: int
    correction_rounds: int
    technical_retries: int
    run_id: str | None
    branch: str | None
    worktree_path: str | None
    base_sha: str | None
    head_sha: str | None
    integrated_sha: str | None
    feedback: list[Finding] | None
    status_reason: str | None
    created_at: datetime
    updated_at: datetime
    depends_on: tuple[str, ...] = ()


@dataclass(frozen=True)
class Run:
    id: str
    project_id: str
    state: RunState
    control: RunControl
    settings: ProjectSettings
    settings_version: int
    limits: RunLimits
    base_branch: str
    base_sha: str
    integration_branch: str
    integration_sha: str
    active_task_id: str | None
    resume_at: datetime | None
    state_reason: str | None
    tasks_completed: int
    started_at: datetime
    updated_at: datetime
    finished_at: datetime | None

    @property
    def is_open(self) -> bool:
        return self.finished_at is None


@dataclass(frozen=True)
class ReviewRecord:
    id: str
    task_id: str
    run_id: str
    attempt: int
    reviewer_role: str
    harness: str
    requested_model: str | None
    observed_model: str | None
    effort: str | None
    session_id: str | None
    reviewed_sha: str
    verdict: Verdict
    summary: str
    findings: list[Finding]
    profile: str
    settings_version: int
    created_at: datetime
    # "separate-provider" (different CLI/vendor) or "same-provider" (same CLI, fresh session).
    independence: str = "separate-provider"
    # Allowlisted check ids the reviewer asked AIDO to run on ``reviewed_sha``.
    requested_checks: tuple[str, ...] = ()
    # The reviewer's own statement whether it saw enough to judge (None: legacy record).
    context_complete: bool | None = None
    missing_context: tuple[str, ...] = ()
    # What AIDO presented (aido.engine.review_context.ReviewMaterial.coverage()).
    coverage: dict[str, Any] | None = None

    @property
    def fully_covered(self) -> bool:
        """True only with AIDO's complete coverage record and the reviewer's explicit "yes".

        Records without them (written before coverage existed, or an answer without the
        statement) are no proof that the reviewer saw the whole change.
        """
        return (
            self.context_complete is True
            and not self.missing_context
            and self.coverage is not None
            and self.coverage.get("complete") is True
        )


@dataclass(frozen=True)
class TestRecord:
    id: str
    task_id: str
    run_id: str
    sha: str
    command_id: str
    argv: list[str]
    status: str  # passed, failed, error, timeout
    exit_code: int | None
    log_path: str | None
    started_at: datetime
    finished_at: datetime
    origin: str = "tests"  # tests | check (mandatory extra check) | review (requested by reviewer)
    summary: str = ""  # short machine-made summary of the output (counts, failing tests)


@dataclass(frozen=True)
class Event:
    id: int
    project_id: str
    run_id: str | None
    task_id: str | None
    type: str
    message: str
    payload: dict[str, Any] = field(default_factory=dict)
    observed_at: datetime | None = None
