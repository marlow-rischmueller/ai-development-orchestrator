"""Safe start of agent and test subprocesses.

* Argument lists only, never ``shell=True``.
* npm ``.cmd`` shims (``codex.cmd``) are resolved to ``node <script.js>`` so no
  argument passes through ``cmd.exe``; other ``.cmd``/``.bat`` launchers are
  accepted only with arguments free of ``cmd.exe`` metacharacters.
* Prompts go through stdin, never the command line.
* API-key variables are removed from the child environment.
* Timeouts and cancellation kill the whole process tree.
"""

from __future__ import annotations

import contextlib
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

# Variables that would switch the CLIs from subscription login to paid API billing
# (or to a different provider). Their values are never read or logged.
API_KEY_VARIABLES = (
    "ANTHROPIC_API_KEY",
    "ANTHROPIC_AUTH_TOKEN",
    "OPENAI_API_KEY",
    "CODEX_API_KEY",
)
PROVIDER_SWITCH_VARIABLES = (
    "ANTHROPIC_BASE_URL",
    "CLAUDE_CODE_USE_BEDROCK",
    "CLAUDE_CODE_USE_VERTEX",
    "CLAUDE_CODE_USE_FOUNDRY",
    "OPENAI_BASE_URL",
)
_CMD_META = re.compile(r'[&|<>^%!"\r\n()]')
_SHIM_SCRIPT = re.compile(r'"%dp0%\\(node_modules\\[^"]+\.js)"', re.IGNORECASE)
MAX_CAPTURE_BYTES = 4_000_000


class LaunchError(Exception):
    """The executable cannot be started safely."""


@dataclass(frozen=True)
class ProcessResult:
    exit_code: int | None
    stdout: str
    stderr: str
    timed_out: bool
    cancelled: bool
    duration_seconds: float


def api_key_violations(env: Mapping[str, str] | None = None) -> list[str]:
    """Names (never values) of set variables that would cause paid API usage."""
    env = os.environ if env is None else env
    return [name for name in (*API_KEY_VARIABLES, *PROVIDER_SWITCH_VARIABLES) if env.get(name)]


def sanitized_env(
    base: Mapping[str, str] | None = None, extra: Mapping[str, str] | None = None
) -> dict[str, str]:
    """The parent environment without API keys, provider switches and other credentials."""
    env = dict(os.environ if base is None else base)
    for name in list(env):
        if name in (*API_KEY_VARIABLES, *PROVIDER_SWITCH_VARIABLES) or _is_secret_name(name):
            env.pop(name, None)
    env.update(extra or {})
    return env


# Credentials the agent CLIs do not need (GitHub tokens, cloud keys, passwords). The
# subscription login of Claude Code / Codex lives in their own credential stores.
_SECRET_NAME = re.compile(r"(?i)(TOKEN|SECRET|PASSWORD|PASSWD|CREDENTIAL|_KEY$|^KEY_)")
_KEEP_NAMES = frozenset({"CLAUDE_CODE_OAUTH_TOKEN"})


def _is_secret_name(name: str) -> bool:
    return name.upper() not in _KEEP_NAMES and bool(_SECRET_NAME.search(name))


# Variables a sandboxed program may see: enough to start runtimes, nothing personal.
_MINIMAL_ENV_NAMES = (
    "SYSTEMROOT",
    "WINDIR",
    "COMSPEC",
    "PATHEXT",
    "PATH",
    "TEMP",
    "TMP",
    "NUMBER_OF_PROCESSORS",
    "PROCESSOR_ARCHITECTURE",
    "OS",
    "SYSTEMDRIVE",
    "PROGRAMFILES",
    "PROGRAMFILES(X86)",
    "PROGRAMDATA",
    "USERPROFILE",
    "APPDATA",
    "LOCALAPPDATA",
    "HOMEDRIVE",
    "HOMEPATH",
    "HOME",
    "LANG",
    "TZ",
)


def minimal_env(
    base: Mapping[str, str] | None = None, extra: Mapping[str, str] | None = None
) -> dict[str, str]:
    """An allowlisted environment for project code (tests); no tokens or keys."""
    source = os.environ if base is None else base
    upper = {k.upper(): v for k, v in source.items()}
    env = {name: upper[name] for name in _MINIMAL_ENV_NAMES if name in upper}
    env.update(extra or {})
    return env


def resolve_command(name: str, which: object = shutil.which) -> list[str]:
    """Return the argv prefix that starts ``name`` without going through a shell."""
    resolved = which(name)  # type: ignore[operator]
    if resolved is None:
        raise LaunchError(f"'{name}' not found on PATH")
    path = Path(resolved)
    if path.suffix.lower() in (".cmd", ".bat"):
        script = npm_shim_target(path)
        if script is not None:
            node = path.parent / "node.exe"
            node_cmd = str(node) if node.is_file() else which("node")  # type: ignore[operator]
            if node_cmd is None:
                raise LaunchError("node is required to start the npm-installed CLI")
            return [str(node_cmd), str(script)]
        return [str(path)]
    if path.suffix.lower() == ".ps1":
        raise LaunchError(f"refusing to start PowerShell script {path.name}")
    return [str(path)]


def npm_shim_target(shim: Path) -> Path | None:
    """The JavaScript entry point an npm ``.cmd`` shim would run, if recognisable."""
    try:
        text = shim.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    match = _SHIM_SCRIPT.search(text)
    if match is None:
        return None
    script = (shim.parent / match.group(1)).resolve()
    return script if script.is_file() else None


def check_cmd_safe(argv: Sequence[str]) -> None:
    """Reject arguments that ``cmd.exe`` would interpret when argv[0] is a batch file."""
    if Path(argv[0]).suffix.lower() not in (".cmd", ".bat"):
        return
    for arg in argv[1:]:
        if _CMD_META.search(arg):
            raise LaunchError("argument contains characters unsafe for a .cmd launcher")


class LiveInput(Protocol):
    """Feeds a running process's stdin (for CLIs with a streaming input mode)."""

    def start(self, write: Callable[[str], None]) -> None: ...

    def tick(self, new_output: str, write: Callable[[str], None]) -> bool:
        """Called with output produced since the last call; return True to close stdin."""
        ...


def run_process(
    argv: Sequence[str],
    *,
    cwd: Path,
    timeout: float,
    stdin_text: str | None = None,
    env: Mapping[str, str] | None = None,
    cancel: threading.Event | None = None,
    log_path: Path | None = None,
    stream_path: Path | None = None,
    live_input: LiveInput | None = None,
    poll_interval: float = 0.5,
) -> ProcessResult:
    """Run ``argv`` to completion, timeout or cancellation; capture output.

    With ``stream_path`` stdout is written to that file while the process runs
    (for live views); it is rewritten redacted when the process has ended.
    With ``live_input`` stdin stays open and is fed by that object.
    """
    check_cmd_safe(argv)
    started = time.monotonic()
    creationflags = 0
    start_new_session = False
    if sys.platform == "win32":
        creationflags = subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW
    else:
        start_new_session = True
    if stream_path is not None:
        stream_path.parent.mkdir(parents=True, exist_ok=True)
    with contextlib.ExitStack() as stack:
        if stream_path is not None:
            out_file = stack.enter_context(stream_path.open("w+b"))
        else:
            out_file = stack.enter_context(tempfile.TemporaryFile())
        err_file = stack.enter_context(tempfile.TemporaryFile())
        use_stdin = stdin_text is not None or live_input is not None
        try:
            proc = subprocess.Popen(  # noqa: S603 - argument list, no shell
                list(argv),
                cwd=str(cwd),
                stdin=subprocess.PIPE if use_stdin else subprocess.DEVNULL,
                stdout=out_file,
                stderr=err_file,
                env=dict(env) if env is not None else None,
                creationflags=creationflags,
                start_new_session=start_new_session,
            )
        except OSError as exc:
            raise LaunchError(f"cannot start {Path(argv[0]).name}: {exc.strerror or exc}") from exc
        stdin_open = proc.stdin is not None

        def write(text: str) -> None:
            if proc.stdin is not None and stdin_open:
                proc.stdin.write(text.encode("utf-8"))
                proc.stdin.flush()

        def close_stdin() -> None:
            nonlocal stdin_open
            if proc.stdin is not None and stdin_open:
                stdin_open = False
                with contextlib.suppress(OSError):
                    proc.stdin.close()

        try:
            if stdin_text is not None:
                write(stdin_text)
            if live_input is not None:
                live_input.start(write)
            else:
                close_stdin()
        except OSError:
            close_stdin()  # the process exited early; its output explains why
        offset = 0
        timed_out = cancelled = False
        while True:
            try:
                proc.wait(timeout=poll_interval)
                break
            except subprocess.TimeoutExpired:
                pass
            if live_input is not None and stdin_open:
                new, offset = _read_new(out_file, offset)
                try:
                    if live_input.tick(new, write):
                        close_stdin()
                except OSError:
                    close_stdin()
            if cancel is not None and cancel.is_set():
                cancelled = True
            elif time.monotonic() - started > timeout:
                timed_out = True
            if cancelled or timed_out:
                kill_tree(proc)
                break
        close_stdin()
        exit_code = proc.returncode if not (timed_out or cancelled) else None
        stdout = _read_capture(out_file)
        stderr = _read_capture(err_file)
    if stream_path is not None:
        stream_path.write_text(redact(stdout), encoding="utf-8")
    duration = time.monotonic() - started
    if log_path is not None:
        _write_log(log_path, argv, cwd, exit_code, timed_out, cancelled, stdout, stderr)
    return ProcessResult(exit_code, stdout, stderr, timed_out, cancelled, duration)


def _read_new(handle: Any, offset: int) -> tuple[str, int]:
    """Bytes appended to ``handle`` since ``offset``, up to the last complete line."""
    handle.flush()
    handle.seek(offset)
    data = handle.read(MAX_CAPTURE_BYTES)
    end = data.rfind(b"\n")
    if end < 0:
        handle.seek(0, os.SEEK_END)
        return "", offset
    chunk = data[: end + 1]
    handle.seek(0, os.SEEK_END)
    return chunk.decode("utf-8", errors="replace"), offset + len(chunk)


def kill_tree(proc: subprocess.Popen[bytes]) -> None:
    if proc.poll() is not None:
        return
    if sys.platform == "win32":
        taskkill = shutil.which("taskkill") or "taskkill"
        subprocess.run(  # noqa: S603 - fixed argument list
            [taskkill, "/PID", str(proc.pid), "/T", "/F"],
            capture_output=True,
            timeout=30,
            check=False,
        )
    else:
        try:
            os.killpg(proc.pid, signal.SIGTERM)
            proc.wait(timeout=10)
        except (ProcessLookupError, subprocess.TimeoutExpired, PermissionError):
            with contextlib.suppress(ProcessLookupError, PermissionError):
                os.killpg(proc.pid, signal.SIGKILL)
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=10)


def _read_capture(handle: object) -> str:
    handle.seek(0)  # type: ignore[attr-defined]
    data = handle.read(MAX_CAPTURE_BYTES)  # type: ignore[attr-defined]
    return data.decode("utf-8", errors="replace")


def _write_log(
    path: Path,
    argv: Sequence[str],
    cwd: Path,
    exit_code: int | None,
    timed_out: bool,
    cancelled: bool,
    stdout: str,
    stderr: str,
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    header = [
        f"command: {' '.join(Path(argv[0]).name if i == 0 else a for i, a in enumerate(argv))}",
        f"cwd: {cwd}",
        f"exit_code: {exit_code}",
        f"timed_out: {timed_out}",
        f"cancelled: {cancelled}",
        "",
        "--- stdout ---",
        redact(stdout),
        "--- stderr ---",
        redact(stderr),
    ]
    path.write_text("\n".join(header), encoding="utf-8")


_SECRET_PATTERNS = (
    re.compile(r"sk-ant-[A-Za-z0-9_\-]{8,}"),
    re.compile(r"sk-[A-Za-z0-9_\-]{20,}"),
    re.compile(r"gh[pousr]_[A-Za-z0-9]{20,}"),
    re.compile(r"github_pat_[A-Za-z0-9_]{20,}"),
    re.compile(r"(?i)(bearer\s+)[A-Za-z0-9._\-]{20,}"),
)


def redact(text: str) -> str:
    for pattern in _SECRET_PATTERNS:
        text = pattern.sub(lambda m: (m.group(1) if m.groups() else "") + "[REDACTED]", text)
    return text
