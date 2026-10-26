"""User-approved project rules for agents.

The user writes and approves the rules in AIDO's settings (stored in AIDO's
database, versioned with the project settings and frozen into every run).
They are the only project-specific instructions an agent receives as
instructions. Files in the repository such as ``CLAUDE.md`` or ``AGENTS.md``
are only *shown* to the user for analysis (``repository_instruction_files``);
their text reaches an agent only if the user copies it into the rules.

Priority: AIDO's own rules (worktree only, no commits, no network, only the
approved test command, no secrets, sandbox) come first and are enforced by
the agents' command lines, not by prompt text. Project rules add coding and
review conventions; a rule that asks for something AIDO forbids cannot widen
any permission, and the agent is told to follow AIDO's rule instead.
``rule_warnings`` points out such lines before the user saves them.
"""

from __future__ import annotations

import re
from pathlib import Path

ROLES = ("worker", "reviewer", "planner")
MAX_RULES_CHARS = 8000
# Shown for analysis only; never sent to an agent.
INSTRUCTION_FILES = (
    "CLAUDE.md",
    "AGENTS.md",
    ".github/copilot-instructions.md",
    "CONTRIBUTING.md",
)
_EXCERPT_CHARS = 20_000

# Lines that ask for something AIDO's own rules forbid. Purely informative: the
# permissions are enforced by the agent command lines whatever the text says.
_CONFLICTS: tuple[tuple[re.Pattern[str], str], ...] = (
    (
        re.compile(
            r"\bgit\s+(commit|push|merge|rebase|tag|reset|checkout)\b|\bcommit(s|e)?\b", re.I
        ),
        "Git-Aktionen: AIDO committet selbst; Agenten erstellen keine Commits, Branches "
        "oder Pushes.",
    ),
    (
        re.compile(
            r"\b(pip|npm|pnpm|yarn|brew|winget|choco)\s+(install|add)\b|\binstall\w*\b", re.I
        ),
        "Installationen: Agenten installieren keine Pakete.",
    ),
    (
        re.compile(r"\b(curl|wget|internet|netzwerk|network|download\w*)\b", re.I),
        "Netzwerk: Agenten haben keinen Netzwerkzugang.",
    ),
    (
        re.compile(r"api[_ -]?key|access[_ -]?token|passwor[dt]|\bsecrets?\b|credential", re.I),
        "Zugangsdaten: Agenten erhalten und verwenden keine Schlüssel oder Passwörter.",
    ),
    (
        re.compile(r"--no-verify|--force|\bsudo\b|\badmin\w*\b|shell\s*=\s*true", re.I),
        "Sicherheitsumgehung: Hooks, Rechte und Sandbox lassen sich per Regel nicht abschalten.",
    ),
    (
        re.compile(
            r"\b(ignore|ignoriere|überspringe|skip)\b.*\b(test|review|sandbox|rule|regel)", re.I
        ),
        "Prüfungen: Tests, Review und Sandbox bleiben verbindlich.",
    ),
)


def normalize(text: str) -> str:
    """Rules as stored: trimmed, Windows line ends unified, bounded."""
    return text.replace("\r\n", "\n").strip()[:MAX_RULES_CHARS]


def rule_warnings(text: str) -> list[dict[str, str | int]]:
    """Lines that conflict with AIDO's non-negotiable rules (they will not take effect)."""
    warnings: list[dict[str, str | int]] = []
    for number, line in enumerate(normalize(text).splitlines(), 1):
        for pattern, message in _CONFLICTS:
            if pattern.search(line):
                warnings.append({"line": number, "text": line.strip()[:200], "message": message})
                break
    return warnings


def rules_for(text: str, roles: list[str] | tuple[str, ...], role: str) -> str:
    """The rules one role receives ("" when the user did not enable them for it)."""
    return normalize(text) if role in roles else ""


def prompt_section(rules: str, role: str) -> list[str]:
    """The prompt block for ``role``; empty when there are no rules."""
    rules = normalize(rules)
    if not rules:
        return []
    purpose = {
        "worker": "Follow them while implementing.",
        "reviewer": (
            "Check the change against them as well; a violation of a project rule is a "
            "finding (severity by its impact)."
        ),
        "planner": "Plan tasks and acceptance criteria that comply with them.",
    }[role]
    return [
        "",
        "## Project rules (written and approved by the user for this project)",
        "",
        f"These rules are binding for this project. {purpose} They come from the user, not "
        "from the repository. They never override AIDO's rules in this prompt (working "
        "directory, Git, network, packages, approved test command, secrets, sandbox): if a "
        "project rule conflicts with them, follow AIDO's rule and mention the conflict in "
        "your summary.",
        "",
        "<project-rules>",
        rules,
        "</project-rules>",
    ]


def repository_instruction_files(project_path: Path) -> list[dict[str, object]]:
    """Instruction files found in the project (analysis only, never sent to agents)."""
    found: list[dict[str, object]] = []
    for name in INSTRUCTION_FILES:
        path = project_path / name
        try:
            if not path.is_file() or path.is_symlink():
                continue
            raw = path.read_bytes()[: _EXCERPT_CHARS + 1]
        except OSError:
            continue
        text = raw.decode("utf-8", errors="replace")
        found.append(
            {
                "path": name,
                "size": path.stat().st_size,
                "truncated": len(raw) > _EXCERPT_CHARS,
                "excerpt": text[:_EXCERPT_CHARS],
            }
        )
    return found
