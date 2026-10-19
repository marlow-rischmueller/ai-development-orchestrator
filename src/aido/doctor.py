"""Environment diagnostics for ``aido doctor``.

Only executable discovery (``shutil.which``) and ``<tool> --version`` are used.
No model/inference calls are made and ``shell=True`` is never used. On Windows,
``.cmd``/``.bat`` wrappers are still started via ``cmd.exe`` by the operating
system; the argument list is fixed and never contains user or agent input.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

MIN_PYTHON = (3, 13)
VERSION_TIMEOUT_SECONDS = 10.0
MAX_VERSION_LENGTH = 200

WhichFunc = Callable[[str], str | None]
RunFunc = Callable[..., subprocess.CompletedProcess[str]]


class Status(StrEnum):
    OK = "ok"
    WARNING = "warning"
    MISSING = "missing"
    ERROR = "error"


@dataclass(frozen=True)
class ToolSpec:
    name: str
    executable: str
    required: bool


@dataclass(frozen=True)
class CheckResult:
    name: str
    status: Status
    required: bool
    path: Path | None = None
    version: str | None = None
    detail: str | None = None


TOOLS: tuple[ToolSpec, ...] = (
    ToolSpec(name="Git", executable="git", required=True),
    ToolSpec(name="Claude Code CLI", executable="claude", required=False),
    ToolSpec(name="Codex CLI", executable="codex", required=False),
)


def check_python(
    version_info: Sequence[int] | None = None,
    executable: str | None = None,
) -> CheckResult:
    version_info = sys.version_info if version_info is None else version_info
    executable = sys.executable if executable is None else executable
    major, minor, micro = (int(part) for part in version_info[:3])
    version = f"{major}.{minor}.{micro}"
    path = Path(executable) if executable else None
    if (major, minor) >= MIN_PYTHON:
        return CheckResult("Python", Status.OK, required=True, path=path, version=version)
    required = ".".join(str(part) for part in MIN_PYTHON)
    return CheckResult(
        "Python",
        Status.ERROR,
        required=True,
        path=path,
        version=version,
        detail=f"Python {required} or newer is required",
    )


def check_tool(
    spec: ToolSpec,
    which: WhichFunc | None = None,
    run: RunFunc | None = None,
    timeout: float = VERSION_TIMEOUT_SECONDS,
) -> CheckResult:
    """Locate ``spec.executable`` on PATH and query its version.

    On Windows ``shutil.which`` honours PATHEXT, so npm-style ``.cmd`` wrappers
    are found. Windows runs such wrappers through ``cmd.exe`` even without
    ``shell=True``. Behaviour on native Windows 11 has not been tested yet.
    """
    which = shutil.which if which is None else which
    run = subprocess.run if run is None else run
    resolved = which(spec.executable)
    if resolved is None:
        return CheckResult(
            spec.name,
            Status.MISSING,
            required=spec.required,
            detail=f"'{spec.executable}' not found on PATH",
        )

    path = Path(resolved)
    try:
        completed = run(
            [str(path), "--version"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            stdin=subprocess.DEVNULL,
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return CheckResult(
            spec.name,
            Status.WARNING,
            required=spec.required,
            path=path,
            detail=f"version query timed out after {timeout:g}s",
        )
    except OSError as exc:
        return CheckResult(
            spec.name,
            Status.WARNING,
            required=spec.required,
            path=path,
            detail=f"version query failed: {exc.strerror or exc.__class__.__name__}",
        )

    version = sanitize_version(completed.stdout) or sanitize_version(completed.stderr)
    if completed.returncode != 0:
        return CheckResult(
            spec.name,
            Status.WARNING,
            required=spec.required,
            path=path,
            version=version,
            detail=f"version query exited with code {completed.returncode}",
        )
    if version is None:
        return CheckResult(
            spec.name,
            Status.WARNING,
            required=spec.required,
            path=path,
            detail="version output was empty",
        )
    return CheckResult(spec.name, Status.OK, required=spec.required, path=path, version=version)


def sanitize_version(output: str | None) -> str | None:
    """Reduce tool output to a single printable, length-limited line."""
    if not output:
        return None
    for line in output.splitlines():
        cleaned = "".join(ch for ch in line if ch.isprintable()).strip()
        if cleaned:
            if len(cleaned) > MAX_VERSION_LENGTH:
                cleaned = cleaned[: MAX_VERSION_LENGTH - 3] + "..."
            return cleaned
    return None


def run_checks(
    which: WhichFunc | None = None,
    run: RunFunc | None = None,
    timeout: float = VERSION_TIMEOUT_SECONDS,
) -> list[CheckResult]:
    results = [check_python()]
    results.extend(check_tool(spec, which=which, run=run, timeout=timeout) for spec in TOOLS)
    return results


def has_blocking_failure(results: Sequence[CheckResult]) -> bool:
    """Any required check that did not complete successfully makes ``doctor`` fail."""
    return any(r.required and r.status is not Status.OK for r in results)
