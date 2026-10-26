"""Claude Code CLI adapters (verified against Claude Code 2.1.310 on Windows 11).

All calls run ``claude -p`` with the existing claude.ai (Pro) login; prompts
go through stdin; output is ``stream-json`` so the GUI can show the session
live. Flags used, all present in ``claude --help``:

* ``--tools`` limits the available tools to what the role needs (fewer tool
  definitions also mean fewer context tokens on every turn). On Windows the
  shell tool is ``PowerShell``; ``Bash`` exists on other platforms.
* ``--permission-prompts none`` denies everything that would ask; only the
  rules in ``--allowedTools`` (the approved test command) can run commands.
* ``--restricted`` (isolated projects, reviewer, planner): code-running tools
  only if named, file tools confined to the working directory, settings of
  the user/project not loaded, no writes to Git or tool configuration.
* ``--strict-mcp-config`` without ``--mcp-config``: no MCP servers.
* Worker: ``--input-format stream-json`` keeps stdin open, so user messages
  reach the *running* session (verified: a message sent mid-turn is taken
  into account in the same turn); ``--session-id``/``--resume`` keep the
  context for correction rounds.
* Reviewer/planner: ``--json-schema`` for a structured answer and
  ``--no-session-persistence``; a fresh session each time, so a review never
  sees the worker's conversation.
"""

from __future__ import annotations

import json
import shlex
import sys
import uuid
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from aido.agents.base import (
    AgentError,
    MessageChannel,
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
    context_statement,
    plan_prompt,
    requested_checks,
    review_prompt,
    worker_prompt,
)
from aido.agents.transcript import claude_rate_limits, claude_usage, json_lines
from aido.models import ErrorCategory, Finding, Verdict

FILE_TOOLS = ("Read", "Edit", "Write", "Glob", "Grep")
READ_TOOLS = ("Read", "Grep", "Glob")
DENIED_TOOLS = ("WebFetch", "WebSearch")
SHELL_TOOLS = ("PowerShell",) if sys.platform == "win32" else ("Bash",)

Runner = Callable[..., ProcessResult]


class _ClaudeBase:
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

    def _refuse_api_keys(self) -> None:
        if names := api_key_violations(self._env):
            raise AgentError(
                ErrorCategory.POLICY_BLOCK,
                "refusing real Claude runs while " + ", ".join(names) + " is set",
            )

    def check_login(self, cwd: Path) -> str:
        """Verify subscription login; return a short description (no secrets)."""
        self._refuse_api_keys()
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

    def _common(self, model: str | None, effort: str | None) -> list[str]:
        argv = [*self.command(), "-p", "--output-format", "stream-json", "--verbose"]
        if model:
            argv += ["--model", model]
        if effort:
            argv += ["--effort", effort]
        return argv

    def _structured_argv(self, model: str | None, effort: str | None, schema: dict) -> list[str]:
        return [
            *self._common(model, effort),
            "--restricted",
            "--tools",
            ",".join(READ_TOOLS),
            "--permission-prompts",
            "none",
            "--strict-mcp-config",
            "--no-session-persistence",
            "--disallowedTools",
            *DENIED_TOOLS,
            "--json-schema",
            json.dumps(schema, separators=(",", ":")),
        ]


class ClaudeCodeWorker(_ClaudeBase):
    live_messages = True

    def build_argv(self, request: WorkerRequest, session_id: str) -> list[str]:
        tools = list(FILE_TOOLS)
        allowed = list(FILE_TOOLS)
        if request.self_test:
            tools += SHELL_TOOLS
            command = shlex.join(request.self_test)
            for tool in SHELL_TOOLS:
                allowed.append(f"{tool}({command})")
                if request.isolation != "sandbox":
                    allowed.append(f"{tool}({command} *)")
        if request.isolation != "sandbox":
            if not request.self_test:
                tools += SHELL_TOOLS
            for tool in SHELL_TOOLS:
                allowed += [f"{tool}(git status*)", f"{tool}(git diff*)", f"{tool}(git log*)"]
        argv = [*self._common(request.model, request.effort), "--input-format", "stream-json"]
        argv += ["--permission-mode", "acceptEdits", "--permission-prompts", "none"]
        if request.isolation == "sandbox":
            argv.append("--restricted")
        else:
            argv += ["--setting-sources", "user"]
        argv.append("--strict-mcp-config")
        if request.resume_session_id:
            argv += ["--resume", request.resume_session_id]
        else:
            argv += ["--session-id", session_id]
        argv += ["--tools", ",".join(tools), "--disallowedTools", *DENIED_TOOLS]
        argv += ["--allowedTools", *allowed]
        return argv

    def implement(self, request: WorkerRequest) -> WorkerResult:
        self._refuse_api_keys()
        session_id = request.resume_session_id or request.session_id or str(uuid.uuid4())
        live = LiveMessages(worker_prompt(request), request.messages)
        try:
            result = self._runner(
                self.build_argv(request, session_id),
                cwd=request.worktree,
                timeout=request.timeout_seconds,
                env=sanitized_env(self._env, request.extra_env),
                cancel=request.cancel,
                log_path=request.log_path,
                stream_path=request.stream_path,
                live_input=live,
            )
        except LaunchError as exc:
            raise AgentError(ErrorCategory.TOOL_CRASH, str(exc)) from exc
        return parse_worker_output(result, session_id)


def user_message(text: str) -> str:
    message = {
        "type": "user",
        "message": {"role": "user", "content": [{"type": "text", "text": text}]},
    }
    return json.dumps(message, ensure_ascii=False) + "\n"


class LiveMessages:
    """stdin feeder for ``--input-format stream-json``.

    Sends the task prompt, forwards user messages while the session works and
    closes stdin once a turn has ended with nothing left to deliver, which
    lets Claude Code finish. Messages that arrive later stay undelivered and
    are passed to the next agent call of the task instead.
    """

    def __init__(self, prompt: str, channel: MessageChannel | None) -> None:
        self.prompt = prompt
        self.channel = channel
        self.turn_done = False

    def start(self, write: Callable[[str], None]) -> None:
        write(user_message(self.prompt))

    def tick(self, new_output: str, write: Callable[[str], None]) -> bool:
        if any(e.get("type") == "result" for e in json_lines(new_output)):
            self.turn_done = True
        pending = self.channel.pending() if self.channel is not None else []
        for message_id, text in pending:
            write(user_message(f"Message from the user (via AIDO): {text}"))
            self.channel.delivered(message_id)  # type: ignore[union-attr]
            self.turn_done = False
        return self.turn_done


def _result_events(stdout: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    events = json_lines(stdout)
    return events, [e for e in events if e.get("type") == "result"]


def _failure(
    result: ProcessResult, session_id: str | None, what: str, usage: dict[str, Any] | None
) -> AgentError:
    if result.cancelled:
        return AgentError(ErrorCategory.CANCELLED, f"{what} was stopped", session_id=session_id)
    if result.timed_out:
        return AgentError(ErrorCategory.TIMEOUT, f"{what} timed out", session_id=session_id)
    text = f"{result.stdout[-4000:]}\n{result.stderr}"
    category = classify_failure(text)
    return AgentError(
        category if category is not ErrorCategory.UNKNOWN else ErrorCategory.TOOL_CRASH,
        f"Claude Code exited with code {result.exit_code} without a result",
        reset_at=parse_reset_time(text),
        detail=text[-2000:],
        session_id=session_id,
        usage=usage,
    )


def _check_result(
    result: ProcessResult, final: dict[str, Any], session_id: str | None, usage: Any
) -> None:
    if final.get("is_error") or final.get("subtype") != "success" or result.exit_code != 0:
        message = str(final.get("result") or final.get("subtype") or "error")
        status = final.get("api_error_status")
        category = classify_failure(f"{message} {status or ''} {result.stderr}")
        if category is ErrorCategory.UNKNOWN:
            category = ErrorCategory.TOOL_CRASH
        raise AgentError(
            category,
            f"Claude Code reported an error: {message[:300]}",
            reset_at=parse_reset_time(message),
            detail=f"{result.stdout[-1500:]}\n{result.stderr[-500:]}",
            session_id=session_id,
            usage=usage,
        )


def _observed(results: list[dict[str, Any]]) -> str | None:
    models: set[str] = set()
    for event in results:
        models.update((event.get("modelUsage") or {}).keys())
    return ",".join(sorted(models)) or None


def parse_worker_output(result: ProcessResult, session_id: str) -> WorkerResult:
    events, results = _result_events(result.stdout)
    usage = claude_usage(events)
    if result.cancelled or result.timed_out or not results:
        raise _failure(result, session_id, "worker", usage)
    final = results[-1]
    sid = final.get("session_id") or session_id
    _check_result(result, final, sid, usage)
    # With live messages a session can have several turns; keep every turn's answer.
    summary = "\n\n".join(str(r.get("result") or "") for r in results if r.get("result"))
    question = None
    for line in summary.splitlines():
        if line.strip().startswith(QUESTION_MARKER):
            question = line.strip()[len(QUESTION_MARKER) :].strip() or None
            break
    return WorkerResult(
        summary=summary[:8000],
        session_id=sid,
        observed_model=_observed(results),
        usage=usage,
        rate_limits=claude_rate_limits(events),
        question=question,
    )


def _structured(final: dict[str, Any]) -> Any:
    data = final.get("structured_output")
    if data is None:
        try:
            data = json.loads(str(final.get("result") or ""))
        except json.JSONDecodeError:
            data = None
    return data


class ClaudeCodeReviewer(_ClaudeBase):
    """Read-only review: Read/Grep/Glob only, restricted mode, fresh session."""

    role = "reviewer"

    def build_argv(self, request: ReviewRequest) -> list[str]:
        return self._structured_argv(request.model, request.effort, REVIEW_SCHEMA)

    def review(self, request: ReviewRequest) -> ReviewResult:
        self._refuse_api_keys()
        try:
            result = self._runner(
                self.build_argv(request),
                cwd=request.checkout,
                timeout=request.timeout_seconds,
                stdin_text=review_prompt(request),
                env=sanitized_env(self._env),
                cancel=request.cancel,
                log_path=request.log_path,
                stream_path=request.stream_path,
            )
        except LaunchError as exc:
            raise AgentError(ErrorCategory.TOOL_CRASH, str(exc)) from exc
        events, results = _result_events(result.stdout)
        usage = claude_usage(events)
        if result.cancelled or result.timed_out or not results:
            raise _failure(result, None, "review", usage)
        final = results[-1]
        sid = final.get("session_id")
        _check_result(result, final, sid, usage)
        data = _structured(final)
        try:
            verdict = Verdict(data["verdict"])
            findings = tuple(Finding.model_validate(f) for f in data.get("findings") or [])
            summary = str(data.get("summary") or "")
            checks = requested_checks(data)
            complete, missing = context_statement(data)
        except (KeyError, ValueError, TypeError, ValidationError) as exc:
            raise AgentError(
                ErrorCategory.BAD_OUTPUT,
                "Claude review did not match the schema",
                detail=str(final.get("result"))[-2000:],
                session_id=sid,
                usage=usage,
            ) from exc
        if verdict not in (Verdict.APPROVED, Verdict.CHANGES_REQUESTED):
            raise AgentError(ErrorCategory.BAD_OUTPUT, f"unexpected verdict {verdict}")
        return ReviewResult(
            verdict,
            summary[:8000],
            findings,
            requested_checks=checks,
            context_complete=complete,
            missing_context=missing,
            session_id=sid,
            observed_model=_observed(results),
            usage=usage,
            rate_limits=claude_rate_limits(events),
        )


class ClaudeCodePlanner(_ClaudeBase):
    def build_argv(self, request: PlanRequest) -> list[str]:
        return self._structured_argv(request.model, request.effort, PLAN_SCHEMA)

    def plan(self, request: PlanRequest) -> PlanResult:
        self._refuse_api_keys()
        try:
            result = self._runner(
                self.build_argv(request),
                cwd=request.repo,
                timeout=request.timeout_seconds,
                stdin_text=plan_prompt(request),
                env=sanitized_env(self._env),
                cancel=request.cancel,
                log_path=request.log_path,
                stream_path=request.stream_path,
            )
        except LaunchError as exc:
            raise AgentError(ErrorCategory.TOOL_CRASH, str(exc)) from exc
        events, results = _result_events(result.stdout)
        usage = claude_usage(events)
        if result.cancelled or result.timed_out or not results:
            raise _failure(result, None, "planning", usage)
        final = results[-1]
        sid = final.get("session_id")
        _check_result(result, final, sid, usage)
        data = _structured(final)
        if not isinstance(data, dict) or not isinstance(data.get("tasks"), list):
            raise AgentError(
                ErrorCategory.BAD_OUTPUT,
                "Claude plan did not match the schema",
                detail=str(final.get("result"))[-2000:],
                usage=usage,
            )
        return PlanResult(
            data,
            session_id=sid,
            observed_model=_observed(results),
            usage=usage,
            rate_limits=claude_rate_limits(events),
        )
