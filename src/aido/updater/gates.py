"""Release gates: what must pass before a commit may become a released AIDO version.

``aido release-gates`` runs, in the clean checkout of the commit to release:

* environment A - every test that can run in AIDO's sandbox
  (``-m "not loopback and not git_transport"``),
* environment B - the loopback/Git-transport tests (``-m "loopback or git_transport"``);
  they execute the checked-out code without isolation, so every AIDO instance must be
  stopped (a free port 8000 is checked; other ports are no protection),
* ``ruff check .`` and ``ruff format --check src tests``.

Only if all pass, it prints (and with ``--tag`` writes into an annotated tag
``v<version>``) the line ``AIDO-Release-Gates: passed commit=<sha> ...`` that the updater
requires. The tag is created locally; pushing it (and merging into the release branch)
stays the user's decision.
"""

from __future__ import annotations

import re
import shutil
import socket
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

from aido.updater.releases import GATE_LINE

GATE_TIMEOUT = 3600.0


@dataclass
class GateResult:
    name: str
    command: list[str]
    passed: bool
    summary: str
    seconds: float


def gate_commands(python: str = sys.executable) -> list[tuple[str, list[str]]]:
    pytest = [python, "-m", "pytest", "-q", "-p", "no:cacheprovider"]
    return [
        ("A", [*pytest, "--basetemp=.pytest-tmp", "-m", "not loopback and not git_transport"]),
        ("B", [*pytest, "-m", "loopback or git_transport"]),
        ("lint", [python, "-m", "ruff", "check", "."]),
        ("format", [python, "-m", "ruff", "format", "--check", "src", "tests"]),
    ]


def port_in_use(port: int = 8000) -> bool:
    with socket.socket() as sock:
        sock.settimeout(0.5)
        return sock.connect_ex(("127.0.0.1", port)) == 0


def _git_exe() -> str:
    found = shutil.which("git")
    if found is None:
        raise RuntimeError("git is not installed")
    return found


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(  # noqa: S603 - fixed argument list
        [_git_exe(), "-C", str(repo), *args], capture_output=True, text=True, check=True, timeout=60
    ).stdout.strip()


def code_version(repo: Path) -> str:
    text = (repo / "src" / "aido" / "__init__.py").read_text(encoding="utf-8")
    match = re.search(r'^__version__\s*=\s*"([^"]+)"', text, re.MULTILINE)
    if not match:
        raise RuntimeError("no __version__ in src/aido/__init__.py")
    return match.group(1)


def run_gates(repo: Path, echo=print) -> tuple[str, list[GateResult]]:  # noqa: ANN001
    if _git(repo, "status", "--porcelain"):
        raise RuntimeError("the checkout has uncommitted changes; gates need a clean commit")
    if port_in_use(8000):
        raise RuntimeError(
            "port 8000 answers: stop every running AIDO instance before environment B "
            "(it runs the checked-out code without isolation)"
        )
    sha = _git(repo, "rev-parse", "HEAD")
    results = []
    for name, command in gate_commands():
        echo(f"[{name}] {' '.join(command[2:])}")
        started = time.monotonic()
        done = subprocess.run(  # noqa: S603 - fixed argument lists
            command, cwd=repo, capture_output=True, text=True, timeout=GATE_TIMEOUT
        )
        tail = [line for line in (done.stdout + done.stderr).splitlines() if line.strip()]
        summary = tail[-1][:160] if tail else f"exit {done.returncode}"
        results.append(
            GateResult(name, command, done.returncode == 0, summary, time.monotonic() - started)
        )
        echo(f"    {'passed' if done.returncode == 0 else 'FAILED'}: {summary}")
    return sha, results


def gate_line(sha: str, results: list[GateResult]) -> str:
    parts = " ".join(f"{r.name}=ok" for r in results)
    return f"{GATE_LINE} commit={sha} {parts} at={time.strftime('%Y-%m-%dT%H:%M:%S%z')}"


def create_tag(repo: Path, version: str, sha: str, results: list[GateResult], notes: str) -> str:
    tag = f"v{version}"
    details = "\n".join(f"- {r.name}: {r.summary} ({r.seconds:.0f} s)" for r in results)
    message = (
        f"AIDO {version}\n\n{notes.strip()}\n\nRelease gates:\n{details}\n\n"
        f"{gate_line(sha, results)}\n"
    )
    subprocess.run(  # noqa: S603
        [_git_exe(), "-C", str(repo), "tag", "-a", tag, sha, "-F", "-"],
        input=message,
        text=True,
        check=True,
        timeout=60,
    )
    return tag
