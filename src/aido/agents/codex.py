"""Codex CLI adapters (verified against codex-cli 0.164.0 on Windows 11).

All calls run ``codex exec`` with the existing ChatGPT (Plus) login; the
prompt is read from stdin (``-``); ``--json`` gives the event stream for the
live view and the token usage of every turn. On Windows the npm
``codex.cmd`` shim is bypassed and ``node codex.js`` is started directly.

Sandboxing of the commands Codex runs:

* isolated projects (``isolation="sandbox"``): AIDO's own permission profile
  (``-c default_permissions=...`` plus ``-c permissions.<name>...``, see
  ``aido.sandbox.backend``): the workspace readable (reviewer, planner) or
  writable (worker), the runtime directories readable, nothing else, no
  network. ``--sandbox`` is not passed because it would replace the profile.
* otherwise the legacy modes ``--sandbox read-only`` / ``workspace-write``.

Reviews and plans are ``--ephemeral`` (fresh context, nothing stored); worker
sessions are kept so a correction round can ``exec resume`` them.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from aido.agents.base import (
    AgentError,
    PlanRequest,
    PlanResult,
    ReviewRequest,
    ReviewResult,
    WorkerRequest,
    WorkerResult,
)
from aido.agents.limits import classify_failure, parse_reset_time
from aido.agents.process import (
    LaunchError,
    ProcessResult,
    api_key_violations,
    resolve_command,
    run_process,
    sanitized_env,
)
from aido.agents.prompts import (
    PLAN_SCHEMA,
    QUESTION_MARKER,
    REVIEW_SCHEMA,
    plan_prompt,
    review_prompt,
    worker_prompt,
)
from aido.agents.transcript import codex_usage, json_lines
from aido.models import ErrorCategory, Finding, Verdict
from aido.sandbox.backend import profile_overrides

Runner = Callable[..., ProcessResult]
PROFILE_READ = "aido_agent_read_v1"
PROFILE_WRITE = "aido_agent_write_v1"


class _CodexBase:
    harness = "codex-cli"

    def __init__(
        self,
        *,
        command: Sequence[str] | None = None,
        runner: Runner = run_process,
        env: Mapping[str, str] | None = None,
    ) -> None:
        self._command = list(command) if command else None
        self._runner = runner
        self._env = env

    def command(self) -> list[str]:
        if self._command is None:
            try:
                self._command = resolve_command("codex")
            except LaunchError as exc:
                raise AgentError(ErrorCategory.TOOL_CRASH, str(exc)) from exc
        return self._command

    def _refuse_api_keys(self) -> None:
        if names := api_key_violations(self._env):
            raise AgentError(
                ErrorCategory.POLICY_BLOCK,
                "refusing real Codex runs while " + ", ".join(names) + " is set",
            )

    def check_login(self, cwd: Path) -> str:
        self._refuse_api_keys()
        result = self._runner(
            [*self.command(), "login", "status"], cwd=cwd, timeout=30, env=sanitized_env(self._env)
        )
        text = f"{result.stdout}\n{result.stderr}"
        if "chatgpt" in text.lower() and result.exit_code == 0:
            return "ChatGPT login"
        if "api key" in text.lower():
            raise AgentError(
                ErrorCategory.POLICY_BLOCK, "Codex is logged in with an API key, not ChatGPT"
            )
        raise AgentError(ErrorCategory.AUTH_EXPIRED, "Codex CLI is not logged in with ChatGPT")

    @staticmethod
    def sandbox_args(
        isolation: str, access: str, workspace: Path, read_roots: Sequence[Path]
    ) -> list[str]:
        if isolation == "sandbox":
            name = PROFILE_WRITE if access == "write" else PROFILE_READ
            return [
                "-c",
                f'default_permissions="{name}"',
                *profile_overrides(name, access, read_roots, workspace),
                "-c",
                'approval_policy="never"',
            ]
        mode = "workspace-write" if access == "write" else "read-only"
        return ["--sandbox", mode, "-c", 'approval_policy="never"']

    @staticmethod
    def model_args(model: str | None, effort: str | None) -> list[str]:
        argv: list[str] = []
        if model:
            argv += ["-m", model]
        if effort:
            argv += ["-c", f"model_reasoning_effort={effort}"]
        return argv

    def _structured(
        self,
        *,
        cwd: Path,
        work_dir: Path,
        schema: dict[str, Any],
        prompt: str,
        model: str | None,
        effort: str | None,
        isolation: str,
        read_roots: Sequence[Path],
        timeout: float,
        log_path: Path | None,
        stream_path: Path | None,
        cancel: Any,
    ) -> tuple[ProcessResult, str | None]:
        work_dir.mkdir(parents=True, exist_ok=True)
        schema_file = work_dir / "schema.json"
        output = work_dir / "result.json"
        schema_file.write_text(json.dumps(schema), encoding="utf-8")
        output.unlink(missing_ok=True)
        argv = [
            *self.command(),
            "exec",
            *self.sandbox_args(isolation, "read", cwd, read_roots),
            "-C",
            str(cwd),
            "--ephemeral",
            "--output-schema",
            str(schema_file),
            "-o",
            str(output),
            "--json",
            "--color",
            "never",
            *self.model_args(model, effort),
            "-",
        ]
        try:
            result = self._runner(
                argv,
                cwd=cwd,
                timeout=timeout,
                stdin_text=prompt,
                env=sanitized_env(self._env),
                cancel=cancel,
                log_path=log_path,
                stream_path=stream_path,
            )
        except LaunchError as exc:
            raise AgentError(ErrorCategory.TOOL_CRASH, str(exc)) from exc
        last = output.read_text(encoding="utf-8") if output.is_file() else None
        return result, last


class CodexReviewer(_CodexBase):
    role = "reviewer"

    def build_argv(self, request: ReviewRequest, schema: Path, output: Path) -> list[str]:
        """The command line (kept for tests and documentation)."""
        return [
            *self.command(),
            "exec",
            *self.sandbox_args(request.isolation, "read", request.checkout, request.read_roots),
            "-C",
            str(request.checkout),
            "--ephemeral",
            "--output-schema",
            str(schema),
            "-o",
            str(output),
            "--json",
            "--color",
            "never",
            *self.model_args(request.model, request.effort),
            "-",
        ]

    def review(self, request: ReviewRequest) -> ReviewResult:
        self._refuse_api_keys()
        work = request.work_dir or request.checkout.parent / f"{request.checkout.name}-codex"
        result, last = self._structured(
            cwd=request.checkout,
            work_dir=work,
            schema=REVIEW_SCHEMA,
            prompt=review_prompt(request),
            model=request.model,
            effort=request.effort,
            isolation=request.isolation,
            read_roots=request.read_roots,
            timeout=request.timeout_seconds,
            log_path=request.log_path,
            stream_path=request.stream_path,
            cancel=request.cancel,
        )
        return parse_review_output(result, last)


def _failure(result: ProcessResult, what: str) -> AgentError:
    events = json_lines(result.stdout)
    session_id = _thread_id(events)
    usage = codex_usage(events)
    if result.cancelled:
        return AgentError(ErrorCategory.CANCELLED, f"{what} was stopped", session_id=session_id)
    if result.timed_out:
        return AgentError(ErrorCategory.TIMEOUT, f"{what} timed out", session_id=session_id)
    errors = _error_messages(events)
    text = "\n".join([*errors, result.stderr])
    category = classify_failure(text)
    return AgentError(
        category if category is not ErrorCategory.UNKNOWN else ErrorCategory.TOOL_CRASH,
        f"Codex exited with code {result.exit_code} without a {what}"
        + (f": {errors[-1][:300]}" if errors else ""),
        reset_at=parse_reset_time(text),
        detail=text[-2000:],
        session_id=session_id,
        usage=usage,
    )


def parse_review_output(result: ProcessResult, last_message: str | None) -> ReviewResult:
    events = json_lines(result.stdout)
    session_id = _thread_id(events)
    usage = codex_usage(events)
    if result.cancelled or result.timed_out or result.exit_code != 0 or not last_message:
        raise _failure(result, "review")
    try:
        data = json.loads(last_message)
        verdict = Verdict(data["verdict"])
        findings = tuple(Finding.model_validate(f) for f in data.get("findings") or [])
        summary = str(data.get("summary") or "")
    except (json.JSONDecodeError, KeyError, ValueError, TypeError, ValidationError) as exc:
        raise AgentError(
            ErrorCategory.BAD_OUTPUT,
            "Codex review did not match the schema",
            detail=last_message[-2000:],
            session_id=session_id,
            usage=usage,
        ) from exc
    if verdict not in (Verdict.APPROVED, Verdict.CHANGES_REQUESTED):
        raise AgentError(ErrorCategory.BAD_OUTPUT, f"unexpected verdict {verdict}")
    return ReviewResult(verdict, summary[:8000], findings, session_id=session_id, usage=usage)


class CodexWorker(_CodexBase):
    """Codex as implementing developer: writes only inside the task worktree."""

    live_messages = False

    def build_argv(self, request: WorkerRequest, output: Path) -> list[str]:
        sandbox = self.sandbox_args(
            request.isolation, "write", request.worktree, request.read_roots
        )
        common = ["--json", "--color", "never", "-o", str(output)]
        if request.resume_session_id:
            # `exec resume` keeps the session's working directory; -C/--sandbox do not apply.
            return [
                *self.command(),
                "exec",
                "resume",
                request.resume_session_id,
                *[a for a in sandbox if a not in ("--sandbox", "workspace-write")],
                *common,
                *self.model_args(request.model, request.effort),
                "-",
            ]
        return [
            *self.command(),
            "exec",
            *sandbox,
            "-C",
            str(request.worktree),
            *common,
            *self.model_args(request.model, request.effort),
            "-",
        ]

    def implement(self, request: WorkerRequest) -> WorkerResult:
        self._refuse_api_keys()
        work = (request.log_path.parent if request.log_path else request.worktree.parent) / (
            f"{request.task_key}-a{request.attempt}-codex-worker"
        )
        work.mkdir(parents=True, exist_ok=True)
        output = work / "last-message.txt"
        output.unlink(missing_ok=True)
        try:
            result = self._runner(
                self.build_argv(request, output),
                cwd=request.worktree,
                timeout=request.timeout_seconds,
                stdin_text=worker_prompt(request),
                env=sanitized_env(self._env, request.extra_env),
                cancel=request.cancel,
                log_path=request.log_path,
                stream_path=request.stream_path,
            )
        except LaunchError as exc:
            raise AgentError(ErrorCategory.TOOL_CRASH, str(exc)) from exc
        events = json_lines(result.stdout)
        if result.cancelled or result.timed_out or result.exit_code != 0:
            raise _failure(result, "result")
        summary = output.read_text(encoding="utf-8") if output.is_file() else ""
        if not summary:
            messages = [
                str(e["item"].get("text", ""))
                for e in events
                if e.get("type") == "item.completed"
                and isinstance(e.get("item"), dict)
                and e["item"].get("type") == "agent_message"
            ]
            summary = messages[-1] if messages else ""
        question = None
        for line in summary.splitlines():
            if line.strip().startswith(QUESTION_MARKER):
                question = line.strip()[len(QUESTION_MARKER) :].strip() or None
                break
        return WorkerResult(
            summary=summary[:8000],
            session_id=_thread_id(events) or request.resume_session_id,
            usage=codex_usage(events),
            question=question,
        )


class CodexPlanner(_CodexBase):
    def plan(self, request: PlanRequest) -> PlanResult:
        self._refuse_api_keys()
        work = request.work_dir or request.repo.parent / f"{request.repo.name}-plan"
        result, last = self._structured(
            cwd=request.repo,
            work_dir=work,
            schema=PLAN_SCHEMA,
            prompt=plan_prompt(request),
            model=request.model,
            effort=request.effort,
            isolation=request.isolation,
            read_roots=request.read_roots,
            timeout=request.timeout_seconds,
            log_path=request.log_path,
            stream_path=request.stream_path,
            cancel=request.cancel,
        )
        events = json_lines(result.stdout)
        if result.cancelled or result.timed_out or result.exit_code != 0 or not last:
            raise _failure(result, "plan")
        try:
            data = json.loads(last)
        except json.JSONDecodeError as exc:
            raise AgentError(ErrorCategory.BAD_OUTPUT, "Codex plan is not JSON") from exc
        if not isinstance(data, dict) or not isinstance(data.get("tasks"), list):
            raise AgentError(ErrorCategory.BAD_OUTPUT, "Codex plan did not match the schema")
        return PlanResult(data, session_id=_thread_id(events), usage=codex_usage(events))


def _thread_id(events: list[dict[str, Any]]) -> str | None:
    for event in events:
        if event.get("type") == "thread.started" and isinstance(event.get("thread_id"), str):
            return str(event["thread_id"])
    return None


def _error_messages(events: list[dict[str, Any]]) -> list[str]:
    messages = []
    for event in events:
        kind = event.get("type")
        if kind in ("error", "turn.failed"):
            error = event.get("error")
            message = event.get("message") or (
                error.get("message") if isinstance(error, dict) else None
            )
            if message:
                messages.append(str(message))
        item = event.get("item")
        if isinstance(item, dict) and item.get("type") == "error" and item.get("message"):
            text = str(item["message"])
            if "under-development features" not in text.lower():
                messages.append(text)
    return messages
