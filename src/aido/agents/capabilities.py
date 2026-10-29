"""What each agent harness can do, as far as AIDO's safety rules depend on it.

The orchestrator, the planner and the overview ask these questions instead of comparing
harness names, so a further provider is described here once and every rule that depends on
it follows. The adapters still enforce their own limits (defense in depth): for example
``CodexWorker`` refuses an isolated project itself, whatever this table says.

A harness that is not listed gets the most restrictive answers.
"""

from __future__ import annotations

from dataclasses import dataclass

CODEX_NOT_ISOLATABLE = (
    "Codex als Worker lässt sich auf diesem System nicht vollständig isolieren (Codex-CLI "
    "0.164 kann das Lesen persönlicher Dateien in 'exec' nicht sperren). Bitte Claude Code "
    "als Worker wählen oder für ein vertrauenswürdiges Projekt 'Ohne Isolation'."
)
UNKNOWN_NOT_ISOLATABLE = (
    "Für diesen Agenten ist keine Isolierung als Worker nachgewiesen. Bitte einen anderen "
    "Worker wählen oder für ein vertrauenswürdiges Projekt 'Ohne Isolation'."
)


@dataclass(frozen=True)
class Capabilities:
    # May be the worker of a project with isolation "sandbox": its file and command access can
    # be confined to the worktree and AIDO's sandbox (Claude Code: --restricted, file tools).
    isolated_worker: bool
    # Reads the repository with its own tools in an isolated project. Otherwise AIDO puts the
    # review material (changed files, excerpts) or a project overview into the prompt.
    reads_files_when_isolated: bool
    # Runs every shell command inside its own OS sandbox, so the worker's self-test needs no
    # AIDO sandbox wrapper.
    sandboxes_own_commands: bool
    # Shown when ``isolated_worker`` is False and an isolated run is refused.
    isolation_refusal: str = UNKNOWN_NOT_ISOLATABLE
    # Can open files at all. False (a plain language model): AIDO always puts the review
    # material or the project overview into the prompt, whatever the isolation.
    reads_files: bool = True
    # Talks to a configured network endpoint instead of a local CLI login.
    network_endpoint: bool = False


_MOCK = Capabilities(
    isolated_worker=True, reads_files_when_isolated=True, sandboxes_own_commands=False
)
HARNESSES: dict[str, Capabilities] = {
    "claude-code": Capabilities(
        isolated_worker=True, reads_files_when_isolated=True, sandboxes_own_commands=False
    ),
    # Codex 0.164+ cannot restrict reads in `exec`; isolated reviews/plans run without its
    # shell tool, so it cannot open files there either.
    "codex-cli": Capabilities(
        isolated_worker=False,
        reads_files_when_isolated=False,
        sandboxes_own_commands=True,
        isolation_refusal=CODEX_NOT_ISOLATABLE,
    ),
    # A local language model reads and runs nothing: AIDO puts the material into the prompt,
    # applies its structured edits inside the worktree itself (agents/ollama/edits.py) and
    # runs the tests in its own sandbox. The worker therefore may serve isolated projects.
    "ollama": Capabilities(
        isolated_worker=True,
        reads_files_when_isolated=False,
        sandboxes_own_commands=False,
        reads_files=False,
        network_endpoint=True,
    ),
    "mock-worker": _MOCK,
    "mock-reviewer": _MOCK,
    "mock-planner": _MOCK,
}
_UNKNOWN = Capabilities(
    isolated_worker=False,
    reads_files_when_isolated=False,
    sandboxes_own_commands=False,
    reads_files=False,
)


def capabilities(harness: str) -> Capabilities:
    return HARNESSES.get(harness, _UNKNOWN)


def worker_isolation_problem(harness: str, isolation: str) -> str | None:
    """Why ``harness`` cannot be the worker of a project with ``isolation``; None if it can."""
    caps = capabilities(harness)
    if isolation == "sandbox" and not caps.isolated_worker:
        return caps.isolation_refusal
    return None


def needs_inline_material(harness: str, isolation: str) -> bool:
    """True if AIDO must put the files into the prompt (the agent cannot open them)."""
    caps = capabilities(harness)
    if not caps.reads_files:
        return True
    return isolation == "sandbox" and not caps.reads_files_when_isolated
