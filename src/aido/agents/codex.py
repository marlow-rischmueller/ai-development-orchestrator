"""Codex CLI adapters (verified against codex-cli 0.164.0 on Windows 11).

All calls run ``codex exec`` with the existing ChatGPT (Plus) login; the
prompt is read from stdin (``-``); ``--json`` gives the event stream for the
live view and the token usage of every turn. On Windows the npm
``codex.cmd`` shim is bypassed and ``node codex.js`` is started directly.

Sandboxing of the commands Codex runs (tested live, 2026-10-25):

* Codex's own sandbox modes ``--sandbox read-only`` / ``workspace-write``
  block writes outside the workspace and the network, but not *reading*
  personal files. Custom permission profiles with restricted reads, which
  ``codex sandbox`` enforces, fail in ``codex exec`` on Windows (0.164: the
  internal file helper starts without ``SYSTEMROOT``; the elevated backend
  requires ``:root`` read access).
* Isolated projects (``isolation="sandbox"``) therefore run the reviewer and
  planner *without the shell tool* (``--disable shell_tool``): Codex cannot
  execute anything, AIDO puts the changed files (review) or a project
  overview (plan) into the prompt. Codex as *worker* is refused for isolated
  projects, because it has to run commands.
* Browser, computer-use, app and plugin tools are always disabled: AIDO's
  agents do not need them (less attack surface, fewer context tokens).

Reviews and plans are ``--ephemeral`` (fresh context, nothing stored); worker
sessions are kept so a correction round can ``exec resume`` them.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping, Sequence
from dataclasses import replace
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
    context_statement,
    plan_prompt,
    requested_checks,
    review_prompt,
    worker_prompt,
)
from aido.agents.transcript import codex_usage, json_lines
from aido.models import ErrorCategory, Finding, Verdict

Runner = Callable[..., ProcessResult]
EXTRA_TOOLS = ("browser_use", "computer_use", "in_app_browser", "apps", "plugins")
_FEATURES: dict[tuple[str, ...], frozenset[str]] = {}
NOT_ISOLATABLE = (
    "Codex als Worker lässt sich auf diesem System nicht vollständig isolieren (Codex-CLI "
    "0.164 kann das Lesen persönlicher Dateien in 'exec' nicht sperren). Bitte Claude Code "
    "als Worker wählen oder für ein vertrauenswürdiges Projekt 'Ohne Isolation'."
)


class _CodexBase:
    harness = "codex-cli"

    def __init__(
        self,
        *,
        command: Sequence[str] | None = None,
        runner: Runner = run_process,
        env: Mapping[str, str] | None = None,
        features: Sequence[str] | None = None,
    ) -> None:
        self._command = list(command) if command else None
        self._runner = runner
        self._env = env
        self._features = frozenset(features) if features is not None else None

    def command(self) -> list[str]:
        if self._command is None:
            try:
                self._command = resolve_command("codex")
            except LaunchError as exc:
                raise AgentError(ErrorCategory.TOOL_CRASH, str(exc)) from exc
        return self._command

    def features(self) -> frozenset[str]:
        """Feature flags this Codex version knows (``codex features list``, cached)."""
        if self._features is None:
            key = tuple(self.command())
            if key not in _FEATURES:
                try:
                    result = self._runner(
                        [*self.command(), "features", "list"],
                        cwd=Path.cwd(),
                        timeout=60,
                        env=sanitized_env(self._env),
                    )
                    names = {line.split()[0] for line in result.stdout.splitlines() if line.strip()}
                except (LaunchError, OSError):
                    names = set()
                _FEATURES[key] = frozenset(names)
            self._features = _FEATURES[key]
        return self._features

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

    def sandbox_args(self, isolation: str, access: str) -> list[str]:
        mode = "workspace-write" if access == "write" else "read-only"
        # project_doc_max_bytes=0: Codex must not read AGENTS.md (or fallback files) from the
        # repository as instructions; only the user's approved project rules count (verified
        # live with a canary AGENTS.md, codex-cli 0.164).
        argv = ["--sandbox", mode, "-c", 'approval_policy="never"', "-c", "project_doc_max_bytes=0"]
        known = self.features()
        for name in EXTRA_TOOLS:
            if name in known:
                argv += ["--disable", name]
        if isolation == "sandbox":
            if access == "write":
                raise AgentError(ErrorCategory.POLICY_BLOCK, NOT_ISOLATABLE)
            if "shell_tool" not in known:
                raise AgentError(
                    ErrorCategory.POLICY_BLOCK,
                    "Diese Codex-Version kann nicht ohne Shell laufen; isolierte Reviews und "
                    "Planungen mit Codex sind daher nicht möglich.",
                )
            argv += ["--disable", "shell_tool"]
        return argv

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
            *self.sandbox_args(isolation, "read"),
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
            *self.sandbox_args(request.isolation, "read"),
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
        checks = requested_checks(data)
        complete, missing = context_statement(data)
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
    return ReviewResult(
        verdict,
        summary[:8000],
        findings,
        requested_checks=checks,
        context_complete=complete,
        missing_context=missing,
        session_id=session_id,
        usage=usage,
    )


class CodexWorker(_CodexBase):
    """Codex as implementing developer: writes only inside the task worktree."""

    live_messages = False

    def build_argv(self, request: WorkerRequest, output: Path) -> list[str]:
        sandbox = self.sandbox_args(request.isolation, "write")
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
                stdin_text=worker_prompt(replace(request, shell_worker=True)),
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
