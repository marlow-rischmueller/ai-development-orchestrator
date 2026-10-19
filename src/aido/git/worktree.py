"""Validation of local Git working-tree paths for project registration.

The checks are read-only: the directory is inspected with ``Path`` methods and
a single ``git rev-parse`` query. Nothing inside the repository is changed,
``shell=True`` is never used and the Git call has a timeout.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from collections.abc import Callable, Mapping
from pathlib import Path

from aido.doctor import sanitize_version

GIT_TIMEOUT_SECONDS = 10.0
MAX_PATH_LENGTH = 4096

WhichFunc = Callable[[str], str | None]
RunFunc = Callable[..., subprocess.CompletedProcess[str]]


class WorktreeError(ValueError):
    """Raised when a path is not an acceptable Git working-tree root.

    ``str(error)`` is a short hint that is safe to show to API clients (no
    paths, no Git output); ``detail`` holds technical information for the log.
    """

    def __init__(self, message: str, detail: str | None = None) -> None:
        super().__init__(message)
        self.detail = detail


def resolve_worktree_root(
    raw_path: str,
    which: WhichFunc | None = None,
    run: RunFunc | None = None,
    timeout: float = GIT_TIMEOUT_SECONDS,
    env: Mapping[str, str] | None = None,
) -> Path:
    """Return the resolved top-level directory of the Git working tree at ``raw_path``.

    The path must be absolute, exist, be a local directory and be the top level
    of a non-bare Git working tree (``.git`` directory or file present).
    """
    path = _parse_local_path(raw_path)
    try:
        resolved = path.resolve(strict=True)
    except FileNotFoundError:
        raise WorktreeError("path does not exist") from None
    except (OSError, RuntimeError) as exc:
        raise WorktreeError("path cannot be accessed", detail=f"{path}: {_reason(exc)}") from None
    try:
        if not resolved.is_dir():
            raise WorktreeError("path is not a directory")
        has_git_entry = (resolved / ".git").exists()
    except OSError as exc:
        raise WorktreeError(
            "path cannot be accessed", detail=f"{resolved}: {_reason(exc)}"
        ) from None
    if not has_git_entry:
        raise WorktreeError(
            "not a Git working tree (no .git found); "
            "register the top-level directory of an existing repository"
        )

    toplevel = _query_toplevel(resolved, which=which, run=run, timeout=timeout, env=env)
    if os.path.normcase(toplevel) != os.path.normcase(resolved):
        raise WorktreeError(
            "path is inside a Git working tree; register its top-level directory",
            detail=f"{resolved} belongs to {toplevel}",
        )
    return resolved


def _parse_local_path(raw_path: str) -> Path:
    if not raw_path or not raw_path.strip():
        raise WorktreeError("path must not be empty")
    if len(raw_path) > MAX_PATH_LENGTH:
        raise WorktreeError(f"path is longer than {MAX_PATH_LENGTH} characters")
    if raw_path != raw_path.strip():
        raise WorktreeError("path must not start or end with whitespace")
    if any(not ch.isprintable() for ch in raw_path):
        raise WorktreeError("path contains control characters")
    # UNC/network paths could make the OS contact a remote host; only local paths are allowed.
    if raw_path.startswith(("\\\\", "//")):
        raise WorktreeError("network paths are not supported; use a local absolute path")
    path = Path(raw_path)
    if not path.is_absolute():
        raise WorktreeError("path must be absolute")
    return path


def _query_toplevel(
    directory: Path,
    which: WhichFunc | None,
    run: RunFunc | None,
    timeout: float,
    env: Mapping[str, str] | None,
) -> Path:
    which = shutil.which if which is None else which
    run = subprocess.run if run is None else run
    git = which("git")
    if git is None:
        raise WorktreeError("Git is not available; the repository cannot be validated")

    base_env = os.environ if env is None else env
    git_env = {
        **base_env,
        "GIT_TERMINAL_PROMPT": "0",  # never wait for credentials
        "GIT_OPTIONAL_LOCKS": "0",  # do not touch the index or other lock files
    }
    args = [
        str(Path(git)),
        "-c",
        "core.fsmonitor=false",
        "-C",
        str(directory),
        "rev-parse",
        "--is-inside-work-tree",
        "--show-toplevel",
    ]
    try:
        completed = run(
            args,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            stdin=subprocess.DEVNULL,
            timeout=timeout,
            check=False,
            env=git_env,
        )
    except subprocess.TimeoutExpired:
        raise WorktreeError(
            "Git did not answer in time", detail=f"git rev-parse timed out after {timeout:g}s"
        ) from None
    except OSError as exc:
        raise WorktreeError("Git could not be started", detail=_reason(exc)) from None

    if completed.returncode != 0:
        reason = sanitize_version(completed.stderr) or f"exit code {completed.returncode}"
        raise WorktreeError(
            "Git rejected the directory; see the AIDO server log for details",
            detail=f"{directory}: {reason}",
        )
    lines = [line.strip() for line in completed.stdout.splitlines() if line.strip()]
    if len(lines) != 2 or lines[0] != "true":
        raise WorktreeError("not a Git working tree")
    try:
        return Path(lines[1]).resolve(strict=True)
    except (OSError, RuntimeError) as exc:
        raise WorktreeError(
            "the Git top-level directory cannot be resolved", detail=_reason(exc)
        ) from None


def _reason(exc: BaseException) -> str:
    if isinstance(exc, OSError) and exc.strerror:
        return exc.strerror
    return exc.__class__.__name__
