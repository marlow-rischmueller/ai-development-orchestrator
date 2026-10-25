"""Claude Code CLI worker adapter (verified against Claude Code 2.1.310).

Runs ``claude -p`` non-interactively in the task worktree with the existing
claude.ai (Pro) login. Flags used, all present in ``claude --help``:
``--output-format json``, ``--model``, ``--effort``, ``--permission-mode
acceptEdits`` (file edits only inside the working directory),
``--permission-prompts none`` (anything that would ask is denied),
``--allowedTools`` (only the approved test command for Bash),
``--disallowedTools`` (no web access), ``--setting-sources user`` (repository
settings and hooks are not loaded), ``--strict-mcp-config`` (no MCP servers),
``--session-id``. The prompt is passed on stdin.
"""

from __future__ import annotations

import json
import shlex
import uuid
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

from aido.agents.base import AgentError, WorkerRequest, WorkerResult
from aido.agents.limits import classify_failure, parse_reset_time
from aido.agents.process import (
    LaunchError,
    ProcessResult,
    api_key_violations,
    resolve_command,
    run_process,
    sanitized_env,
)
from aido.agents.prompts import worker_prompt
from aido.models import ErrorCategory

READ_EDIT_TOOLS = ("Read", "Edit", "Write", "MultiEdit", "Glob", "Grep", "LS", "TodoWrite")
DENIED_TOOLS = ("WebFetch", "WebSearch")

Runner = Callable[..., ProcessResult]


class ClaudeCodeWorker:
    harness = "claude-code"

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
                self._command = resolve_command("claude")
            except LaunchError as exc:
                raise AgentError(ErrorCategory.TOOL_CRASH, str(exc)) from exc
        return self._command

    def check_login(self, cwd: Path) -> str:
        """Verify subscription login; return a short description (no secrets)."""
        if names := api_key_violations(self._env):
            raise AgentError(
                ErrorCategory.POLICY_BLOCK,
                "refusing real Claude runs while " + ", ".join(names) + " is set",
            )
        result = self._runner(
            [*self.command(), "auth", "status"],
            cwd=cwd,
            timeout=30,
            env=sanitized_env(self._env),
        )
        try:
            status = json.loads(result.stdout)
        except json.JSONDecodeError as exc:
            raise AgentError(
                ErrorCategory.AUTH_EXPIRED, "cannot read 'claude auth status' output"
            ) from exc
        if not status.get("loggedIn"):
            raise AgentError(ErrorCategory.AUTH_EXPIRED, "Claude Code is not logged in")
        method = status.get("authMethod")
        if method != "claude.ai":
            raise AgentError(
                ErrorCategory.POLICY_BLOCK,
                f"Claude Code uses auth method {method!r}, not the claude.ai subscription login",
            )
        return f"claude.ai login ({status.get('subscriptionType') or 'unknown plan'})"

    def build_argv(self, request: WorkerRequest, session_id: str) -> list[str]:
        allowed = list(READ_EDIT_TOOLS)
        if request.test_command:
            command = shlex.join(request.test_command)
            # On Windows Claude Code may use its PowerShell tool instead of Bash.
            for tool in ("Bash", "PowerShell"):
                allowed += [f"{tool}({command})", f"{tool}({command} *)"]
        for tool in ("Bash", "PowerShell"):
            allowed += [f"{tool}(git status*)", f"{tool}(git diff*)", f"{tool}(git log*)"]
        argv = [*self.command(), "-p", "--output-format", "json"]
        if request.model:
            argv += ["--model", request.model]
        if request.effort:
            argv += ["--effort", request.effort]
        argv += [
            "--permission-mode",
            "acceptEdits",
            "--permission-prompts",
            "none",
            "--setting-sources",
            "user",
            "--strict-mcp-config",
            "--session-id",
            session_id,
            "--disallowedTools",
            *DENIED_TOOLS,
            "--allowedTools",
            *allowed,
        ]
        return argv

    def implement(self, request: WorkerRequest) -> WorkerResult:
        if names := api_key_violations(self._env):
            raise AgentError(
                ErrorCategory.POLICY_BLOCK,
                "refusing real Claude runs while " + ", ".join(names) + " is set",
            )
        session_id = request.session_id or str(uuid.uuid4())
        try:
            result = self._runner(
                self.build_argv(request, session_id),
                cwd=request.worktree,
                timeout=request.timeout_seconds,
                stdin_text=worker_prompt(request),
                env=sanitized_env(self._env),
                cancel=request.cancel,
                log_path=request.log_path,
            )
        except LaunchError as exc:
            raise AgentError(ErrorCategory.TOOL_CRASH, str(exc)) from exc
        return parse_worker_output(result, session_id)


def parse_worker_output(result: ProcessResult, session_id: str) -> WorkerResult:
    if result.cancelled:
        raise AgentError(ErrorCategory.CANCELLED, "worker was stopped", session_id=session_id)
    if result.timed_out:
        raise AgentError(ErrorCategory.TIMEOUT, "worker timed out", session_id=session_id)
    payload = _last_json_object(result.stdout)
    text = f"{result.stdout}\n{result.stderr}"
    if payload is None:
        category = classify_failure(text)
        raise AgentError(
            category if category is not ErrorCategory.UNKNOWN else ErrorCategory.TOOL_CRASH,
            f"Claude Code exited with code {result.exit_code} without a result",
            reset_at=parse_reset_time(text),
            detail=text[-2000:],
            session_id=session_id,
        )
    observed = ",".join(sorted((payload.get("modelUsage") or {}).keys())) or None
    sid = payload.get("session_id") or session_id
    if payload.get("is_error") or payload.get("subtype") != "success" or result.exit_code != 0:
        message = str(payload.get("result") or payload.get("subtype") or "error")
        status = payload.get("api_error_status")
        category = classify_failure(f"{message} {status or ''} {result.stderr}")
        if category is ErrorCategory.UNKNOWN:
            category = ErrorCategory.TOOL_CRASH
        raise AgentError(
            category,
            f"Claude Code reported an error: {message[:300]}",
            reset_at=parse_reset_time(message),
            detail=text[-2000:],
            session_id=sid,
        )
    return WorkerResult(
        summary=str(payload.get("result") or "")[:8000], session_id=sid, observed_model=observed
    )


def _last_json_object(stdout: str) -> dict[str, Any] | None:
    stripped = stdout.strip()
    candidates = [stripped] + [line for line in reversed(stripped.splitlines())]
    for candidate in candidates:
        if not candidate.startswith("{"):
            continue
        try:
            value = json.loads(candidate)
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict) and value.get("type") == "result":
            return value
    return None
