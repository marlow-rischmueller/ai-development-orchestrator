"""Execution of the user-approved test command in a frozen checkout of commit H."""

from __future__ import annotations

import shutil
import threading
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Protocol

from aido.agents.process import (
    LaunchError,
    ProcessResult,
    minimal_env,
    resolve_command,
    run_process,
    sanitized_env,
)
from aido.sandbox.backend import CodexSandbox, SandboxError, SandboxSpec

LOG_TAIL_CHARS = 4000


@dataclass(frozen=True)
class TestOutcome:
    status: str  # passed, failed, timeout, error, cancelled
    exit_code: int | None
    argv: tuple[str, ...]
    log_path: Path | None
    started_at: datetime
    finished_at: datetime
    output_tail: str


class TestRunner(Protocol):
    def run(
        self,
        argv: Sequence[str],
        *,
        cwd: Path,
        timeout: float,
        log_path: Path | None,
        cancel: threading.Event,
    ) -> TestOutcome: ...


class SubprocessTestRunner:
    """Runs an allowlisted argv (from the user's config) without a shell."""

    def run(
        self,
        argv: Sequence[str],
        *,
        cwd: Path,
        timeout: float,
        log_path: Path | None,
        cancel: threading.Event,
    ) -> TestOutcome:
        started = datetime.now(UTC)
        try:
            # Resolve the program in AIDO's PATH, never relative to the (untrusted) checkout.
            program = argv[0]
            prefix = [program] if Path(program).is_absolute() else resolve_command(program)
            if shutil.which(prefix[0]) is None and not Path(prefix[0]).is_file():
                raise LaunchError(f"'{program}' not found")
            env = sanitized_env(extra={"PYTHONDONTWRITEBYTECODE": "1", "CI": "1"})
            result = run_process(
                [*prefix, *argv[1:]],
                cwd=cwd,
                timeout=timeout,
                env=env,
                cancel=cancel,
                log_path=log_path,
            )
        except LaunchError as exc:
            finished = datetime.now(UTC)
            if log_path is not None:
                log_path.parent.mkdir(parents=True, exist_ok=True)
                log_path.write_text(f"cannot start test command: {exc}\n", encoding="utf-8")
            return TestOutcome("error", None, tuple(argv), log_path, started, finished, str(exc))
        return _outcome(result, argv, log_path, started)


class SandboxedTestRunner:
    """Runs the allowlisted argv inside the verified sandbox with a minimal environment.

    The checkout is the only writable location; network, personal files and
    credentials are out of reach (see ``aido.sandbox``).
    """

    isolated = True

    def __init__(self, sandbox: CodexSandbox) -> None:
        self.sandbox = sandbox

    def run(
        self,
        argv: Sequence[str],
        *,
        cwd: Path,
        timeout: float,
        log_path: Path | None,
        cancel: threading.Event,
    ) -> TestOutcome:
        started = datetime.now(UTC)
        try:
            wrapped = self.sandbox.wrap(argv, SandboxSpec(workspace=cwd, workspace_access="write"))
            env = minimal_env(extra={"PYTHONDONTWRITEBYTECODE": "1", "CI": "1"})
            result = run_process(
                wrapped, cwd=cwd, timeout=timeout, env=env, cancel=cancel, log_path=log_path
            )
        except (LaunchError, SandboxError) as exc:
            finished = datetime.now(UTC)
            if log_path is not None:
                log_path.parent.mkdir(parents=True, exist_ok=True)
                log_path.write_text(f"cannot start sandboxed tests: {exc}\n", encoding="utf-8")
            return TestOutcome("error", None, tuple(argv), log_path, started, finished, str(exc))
        return _outcome(result, argv, log_path, started)


def _outcome(
    result: ProcessResult, argv: Sequence[str], log_path: Path | None, started: datetime
) -> TestOutcome:
    finished = datetime.now(UTC)
    if result.cancelled:
        status = "cancelled"
    elif result.timed_out:
        status = "timeout"
    else:
        status = "passed" if result.exit_code == 0 else "failed"
    tail = (result.stdout + "\n" + result.stderr)[-LOG_TAIL_CHARS:]
    return TestOutcome(status, result.exit_code, tuple(argv), log_path, started, finished, tail)
