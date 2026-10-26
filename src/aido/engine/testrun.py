"""Execution of the user-approved test command in a frozen checkout of commit H."""

from __future__ import annotations

import re
import shutil
import tempfile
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
            # The sandbox's own temp folder is not writable; tests that use temp files get one
            # inside the (discarded) checkout - the only place they may write anyway. A fresh
            # unique name cannot collide with the project's own files.
            temp = Path(tempfile.mkdtemp(prefix=".aido-tmp-", dir=cwd))
            env = minimal_env(
                extra={
                    "PYTHONDONTWRITEBYTECODE": "1",
                    "CI": "1",
                    "TMP": str(temp),
                    "TEMP": str(temp),
                    "TMPDIR": str(temp),
                    # A home inside the checkout: tools such as Git need one, the real
                    # profile stays out of reach.
                    "HOME": str(temp),
                    # Git's system config lives outside the readable roots; tests do not need it.
                    "GIT_CONFIG_NOSYSTEM": "1",
                }
            )
            result = run_process(
                wrapped, cwd=cwd, timeout=timeout, env=env, cancel=cancel, log_path=log_path
            )
        except (LaunchError, SandboxError, OSError) as exc:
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


_PYTEST_TOTALS = re.compile(
    r"(\d+) (passed|failed|errors?|skipped|xfailed|xpassed|deselected)(?=[,\s])"
)
_PYTEST_FAILED = re.compile(r"^(?:FAILED|ERROR) (\S+)", re.MULTILINE)
_UNITTEST_RAN = re.compile(r"^Ran (\d+) tests? in", re.MULTILINE)
_UNITTEST_RESULT = re.compile(r"^(OK|FAILED)\b(?: \(([^)]*)\))?", re.MULTILINE)
_UNITTEST_FAILED = re.compile(r"^(?:FAIL|ERROR): (\S+) \(([^)]+)\)", re.MULTILINE)
_JEST_TOTALS = re.compile(r"^Tests:\s+(.+total)", re.MULTILINE)


def summarize_output(text: str, max_names: int = 8) -> str:
    """A short, machine-made summary of test output: totals and failing tests.

    Recognises pytest, unittest and Jest-style output; other tools get an empty
    summary (the log tail is still shown). Nothing is hidden: the summary only
    adds to the full log, it never replaces it.
    """
    if not text:
        return ""
    parts: list[str] = []
    names: list[str] = []
    totals_line = next(
        (
            line
            for line in reversed(text.splitlines())
            if re.search(r"\b(passed|failed|errors?)\b.* in [\d.]+s", line)
        ),
        None,
    )
    if totals_line:
        totals = _PYTEST_TOTALS.findall(totals_line + " ")
        if totals:
            parts.append(", ".join(f"{n} {kind}" for n, kind in totals))
        names = _PYTEST_FAILED.findall(text)
    elif ran := _UNITTEST_RAN.findall(text):
        result = _UNITTEST_RESULT.findall(text)
        state = result[-1] if result else ("", "")
        detail = f" ({state[1]})" if state[1] else ""
        parts.append(f"{ran[-1]} tests, {state[0] or 'no result'}{detail}")
        names = [
            module if module.endswith(f".{name}") else f"{module}.{name}"
            for name, module in _UNITTEST_FAILED.findall(text)
        ]
    elif jest := _JEST_TOTALS.findall(text):
        parts.append(jest[-1].strip())
    unique = list(dict.fromkeys(names))
    if unique:
        shown = ", ".join(unique[:max_names])
        more = f" (+{len(unique) - max_names} more)" if len(unique) > max_names else ""
        parts.append(f"failing: {shown}{more}")
    return "; ".join(parts)
