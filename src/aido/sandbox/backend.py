"""OS-level isolation through the Codex CLI's Windows sandbox.

Tested options on Windows 11 (2026-10-25): Windows Sandbox, Docker and WSL
are not installed and would need administrator rights to enable, so AIDO does
not use them. The installed Codex CLI ships a sandbox launcher
(``codex sandbox -P <profile> -C <dir> -- <command>``) that, with its
``elevated``/MXC backend, enforces a *permission profile* for the started
process tree: filesystem read/write/deny rules and disabled network
(including loopback, so sandboxed code cannot reach AIDO's own API).

AIDO passes its own profile on the command line (``-c permissions.<name>...``)
and never edits the user's Codex configuration. The profile grants:

* ``:minimal`` read (Windows system runtime paths),
* the workspace (the frozen checkout or task worktree) as read or write,
* read access to the directories of the language runtime that runs the
  command (for example the Python installation), nothing else,
* no network.

Whether this really holds on the current machine is not assumed: every
backend is checked by ``aido.sandbox.verify`` with probes (canary files,
personal folders, credentials, network, child processes) before a run may
use it, and the result is shown to the user.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from aido.agents.process import LaunchError, resolve_command

PROFILE_NAME = "aido_isolated_v1"
_UNSAFE_PATH = re.compile(r"['\x00-\x1f]")


class SandboxError(Exception):
    """The sandbox cannot be used; the message is safe to show to the user."""


@dataclass(frozen=True)
class SandboxSpec:
    workspace: Path
    workspace_access: str = "write"  # "write" or "read"
    read_roots: tuple[Path, ...] = field(default_factory=tuple)


def _literal(value: str) -> str:
    """A TOML literal string; paths with quotes or control characters are refused."""
    if _UNSAFE_PATH.search(value):
        raise SandboxError(f"path cannot be used in a sandbox profile: {value!r}")
    return f"'{value}'"


def profile_overrides(
    name: str, workspace_access: str, read_roots: Iterable[Path], workspace: Path | None = None
) -> list[str]:
    """``-c`` arguments that define permission profile ``name`` for Codex.

    ``workspace`` is added as an explicit path entry in addition to
    ``:workspace_roots`` so the rule also holds when Codex resolves the
    workspace differently (for example through a junction).
    """
    if workspace_access not in ("read", "write"):
        raise ValueError("workspace_access must be 'read' or 'write'")
    entries = {":minimal": "read", ":workspace_roots": workspace_access}
    for root in read_roots:
        entries[str(root)] = "read"
    if workspace is not None:
        entries[str(workspace)] = workspace_access
    table = ", ".join(f"{_literal(k)} = {_literal(v)}" for k, v in entries.items())
    return [
        "-c",
        f"permissions.{name}.filesystem={{{table}}}",
        "-c",
        f"permissions.{name}.network.enabled=false",
    ]


def runtime_read_roots(program: Path) -> tuple[Path, ...]:
    """Directories a runtime needs to start: its own folder and, for a venv, the base install."""
    roots: list[Path] = []
    folder = program.parent
    roots.append(folder)
    for candidate in (folder / "pyvenv.cfg", folder.parent / "pyvenv.cfg"):
        if candidate.is_file():
            roots.append(candidate.parent)
            for line in candidate.read_text(encoding="utf-8", errors="replace").splitlines():
                key, _, value = line.partition("=")
                if key.strip().lower() == "home" and value.strip():
                    roots.append(Path(value.strip()))
    if folder.name.lower() in ("scripts", "bin") and (folder.parent / "Lib").is_dir():
        roots.append(folder.parent)
    unique: list[Path] = []
    for root in roots:
        if root not in unique:
            unique.append(root)
    return tuple(unique)


class CodexSandbox:
    """Wraps a command so that it runs inside the Codex CLI's Windows sandbox."""

    name = "codex-windows-sandbox"
    label = "Codex-CLI Windows-Sandbox (Berechtigungsprofil von AIDO)"

    def __init__(
        self, command: Sequence[str] | None = None, extra_read_roots: Sequence[Path] = ()
    ) -> None:
        self._command = list(command) if command else None
        self.extra_read_roots = tuple(extra_read_roots)

    def command(self) -> list[str]:
        if self._command is None:
            try:
                self._command = resolve_command("codex")
            except LaunchError as exc:
                raise SandboxError(f"Codex CLI not available for the sandbox: {exc}") from exc
        return self._command

    def resolve_program(self, argv: Sequence[str]) -> list[str]:
        """Absolute argv: the program is looked up in AIDO's PATH, never in the checkout."""
        program = argv[0]
        try:
            prefix = [program] if Path(program).is_absolute() else resolve_command(program)
        except LaunchError as exc:
            raise SandboxError(str(exc)) from exc
        return [*prefix, *argv[1:]]

    def wrap(self, argv: Sequence[str], spec: SandboxSpec) -> list[str]:
        resolved = self.resolve_program(argv)
        roots: list[Path] = []
        for part in resolved[:2]:
            path = Path(part)
            if path.is_absolute() and path.exists():
                roots.extend(runtime_read_roots(path))
        roots.extend(spec.read_roots)
        roots.extend(self.extra_read_roots)
        return [
            *self.command(),
            "sandbox",
            *profile_overrides(PROFILE_NAME, spec.workspace_access, roots, spec.workspace),
            "-P",
            PROFILE_NAME,
            "-C",
            str(spec.workspace),
            "--",
            *resolved,
        ]
