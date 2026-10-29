"""Where the tests of a scored workspace run.

Worker answers are model-written code. They are executed only through AIDO's own verified
sandbox (``SandboxedTestRunner``: no network, no personal files, writes only to the
workspace, minimal environment) - the same boundary AIDO uses for agent-written code.
``TrustedHostRunner`` exists for code that is *not* model-written (the suite's fixtures and
reference solutions, e.g. in the self-tests); it still uses a minimal environment.
"""

from __future__ import annotations

import sys
import threading
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path

from aido.agents.process import LaunchError, minimal_env, run_process
from aido.engine.testrun import SandboxedTestRunner, TestOutcome, TestRunner
from aido.sandbox.backend import CodexSandbox
from aido.sandbox.verify import verify_sandbox


class SandboxUnavailable(RuntimeError):
    """AIDO's sandbox is missing or not proven on this machine: model code is not run."""


class TrustedHostRunner:
    """Runs on the host - only for code that no model wrote."""

    isolated = False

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
        env = minimal_env(extra={"PYTHONDONTWRITEBYTECODE": "1"})
        try:
            result = run_process(
                list(argv), cwd=cwd, timeout=timeout, env=env, cancel=cancel, log_path=log_path
            )
        except (LaunchError, OSError) as exc:
            return TestOutcome(
                "error", None, tuple(argv), log_path, started, datetime.now(UTC), str(exc)
            )
        status = (
            "timeout" if result.timed_out else ("passed" if result.exit_code == 0 else "failed")
        )
        tail = (result.stdout + "\n" + result.stderr)[-4000:]
        return TestOutcome(
            status, result.exit_code, tuple(argv), log_path, started, datetime.now(UTC), tail
        )


def sandbox_runner(work_dir: Path) -> TestRunner:
    """AIDO's sandboxed runner, after proving the boundary with AIDO's own probes."""
    sandbox = CodexSandbox()
    try:
        verification = verify_sandbox(sandbox, work_dir, python=sys.executable)
    except Exception as exc:  # noqa: BLE001 - any failure means: not proven
        raise SandboxUnavailable(f"sandbox check failed: {exc}") from exc
    if not verification.ok:
        raise SandboxUnavailable(f"sandbox not proven: {verification.summary}")
    return SandboxedTestRunner(sandbox)
