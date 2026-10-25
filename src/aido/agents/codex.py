"""Codex CLI reviewer adapter (verified against codex-cli 0.164.0).

Runs ``codex exec`` with the existing ChatGPT (Plus) login in a detached,
read-only checkout of exactly the reviewed commit. Flags used, all present in
``codex exec --help``: ``--sandbox read-only``, ``-C``, ``--ephemeral``,
``--output-schema`` (structured verdict), ``-o`` (last message file),
``--json``, ``--color never``, ``-m``, ``-c model_reasoning_effort=...``;
the prompt is read from stdin (``-``). On Windows the npm ``codex.cmd`` shim
is bypassed and ``node codex.js`` is started directly. The review does not
need GitHub credentials, so the known sandbox HTTP 401 on GitHub publishing
cannot block it.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

from pydantic import ValidationError

from aido.agents.base import AgentError, ReviewRequest, ReviewResult
from aido.agents.limits import classify_failure, parse_reset_time
from aido.agents.process import (
    LaunchError,
    ProcessResult,
    api_key_violations,
    resolve_command,
    run_process,
    sanitized_env,
)
from aido.agents.prompts import REVIEW_SCHEMA, review_prompt
from aido.models import ErrorCategory, Finding, Verdict

Runner = Callable[..., ProcessResult]


class CodexReviewer:
    harness = "codex-cli"
    role = "reviewer"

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

    def check_login(self, cwd: Path) -> str:
        if names := api_key_violations(self._env):
            raise AgentError(
                ErrorCategory.POLICY_BLOCK,
                "refusing real Codex runs while " + ", ".join(names) + " is set",
            )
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

    def build_argv(self, request: ReviewRequest, schema: Path, output: Path) -> list[str]:
        argv = [
            *self.command(),
            "exec",
            "--sandbox",
            "read-only",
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
        ]
        if request.model:
            argv += ["-m", request.model]
        if request.effort:
            argv += ["-c", f"model_reasoning_effort={request.effort}"]
        argv.append("-")
        return argv

    def review(self, request: ReviewRequest) -> ReviewResult:
        if names := api_key_violations(self._env):
            raise AgentError(
                ErrorCategory.POLICY_BLOCK,
                "refusing real Codex runs while " + ", ".join(names) + " is set",
            )
        work = request.work_dir or request.checkout.parent / f"{request.checkout.name}-codex"
        work.mkdir(parents=True, exist_ok=True)
        schema = work / "review-schema.json"
        output = work / "review-result.json"
        schema.write_text(json.dumps(REVIEW_SCHEMA), encoding="utf-8")
        output.unlink(missing_ok=True)
        try:
            result = self._runner(
                self.build_argv(request, schema, output),
                cwd=request.checkout,
                timeout=request.timeout_seconds,
                stdin_text=review_prompt(request),
                env=sanitized_env(self._env),
                cancel=request.cancel,
                log_path=request.log_path,
            )
        except LaunchError as exc:
            raise AgentError(ErrorCategory.TOOL_CRASH, str(exc)) from exc
        last = output.read_text(encoding="utf-8") if output.is_file() else None
        return parse_review_output(result, last)


def parse_review_output(result: ProcessResult, last_message: str | None) -> ReviewResult:
    session_id = _thread_id(result.stdout)
    if result.cancelled:
        raise AgentError(ErrorCategory.CANCELLED, "review was stopped", session_id=session_id)
    if result.timed_out:
        raise AgentError(ErrorCategory.TIMEOUT, "review timed out", session_id=session_id)
    if result.exit_code != 0 or not last_message:
        errors = _error_messages(result.stdout)
        text = "\n".join([*errors, result.stderr])
        category = classify_failure(text)
        raise AgentError(
            category if category is not ErrorCategory.UNKNOWN else ErrorCategory.TOOL_CRASH,
            f"Codex exited with code {result.exit_code} without a review"
            + (f": {errors[-1][:300]}" if errors else ""),
            reset_at=parse_reset_time(text),
            detail=text[-2000:],
            session_id=session_id,
        )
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
        ) from exc
    if verdict not in (Verdict.APPROVED, Verdict.CHANGES_REQUESTED):
        raise AgentError(ErrorCategory.BAD_OUTPUT, f"unexpected verdict {verdict}")
    return ReviewResult(verdict, summary[:8000], findings, session_id=session_id)


def _events(stdout: str) -> list[dict[str, object]]:
    events = []
    for line in stdout.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            value = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict):
            events.append(value)
    return events


def _thread_id(stdout: str) -> str | None:
    for event in _events(stdout):
        if event.get("type") == "thread.started" and isinstance(event.get("thread_id"), str):
            return str(event["thread_id"])
    return None


def _error_messages(stdout: str) -> list[str]:
    messages = []
    for event in _events(stdout):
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
