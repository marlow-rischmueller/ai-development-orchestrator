"""Which AIDO versions on the configured Git source count as released, and why.

A regular update is offered only for a tag that passes every rule:

* name ``v<major>.<minor>.<patch>`` and an **annotated** tag (lightweight tags are refs
  anyone with push access can move without a record),
* its commit is contained in the **release branch** of the source (default ``main``):
  only what the user merged there counts as approved,
* the tag message carries the **release-gate record** written by ``aido release-gates``
  for exactly that commit (environment A, environment B, lint, format all passed),
* the version in ``src/aido/__init__.py`` at that commit equals the tag,
* optionally (``update_require_signature``) ``git verify-tag`` succeeds with the
  user's configured keys,
* it is newer than the installed version (going back is a rollback, not an update).

Everything is read from a local bare mirror of the source (``<install root>/source.git``)
with Git's hooks disabled; nothing from the fetched repository is executed here.
"""

from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

TAG_RE = re.compile(r"^v(\d+)\.(\d+)\.(\d+)$")
GATE_LINE = "AIDO-Release-Gates: passed"
_VERSION_RE = re.compile(r'^__version__\s*=\s*"([^"]+)"', re.MULTILINE)
_SOURCE_RE = re.compile(
    r"^(https://[A-Za-z0-9.\-]+/[A-Za-z0-9._\-/]+?(\.git)?|[A-Za-z]:[\\/].+|/.+)$"
)
GIT_TIMEOUT = 300.0


class SourceError(Exception):
    """The update source cannot be used (message is German, for the GUI)."""


def parse_version(text: str) -> tuple[int, int, int] | None:
    match = TAG_RE.match(text if text.startswith("v") else f"v{text}")
    return (int(match[1]), int(match[2]), int(match[3])) if match else None


def check_source(source: str) -> str:
    """Only https URLs and local paths; no ssh/ext/file:: helpers that could run programs."""
    source = source.strip()
    if not source or not _SOURCE_RE.match(source) or "::" in source:
        raise SourceError(
            f"Update-Quelle {source!r} ist nicht erlaubt (nur https-Adressen oder lokale Pfade)."
        )
    return source


@dataclass
class Release:
    tag: str
    version: tuple[int, int, int]
    commit: str
    notes: str = ""
    problems: list[str] = field(default_factory=list)
    changes: list[str] = field(default_factory=list)

    @property
    def trusted(self) -> bool:
        return not self.problems

    def to_json(self) -> dict[str, object]:
        return {
            "tag": self.tag,
            "version": ".".join(map(str, self.version)),
            "commit": self.commit,
            "notes": self.notes,
            "trusted": self.trusted,
            "problems": self.problems,
            "changes": self.changes,
        }


class Mirror:
    """A bare mirror of the update source, operated with plain Git argument lists."""

    def __init__(self, path: Path, source: str, branch: str = "main", git: str = "git") -> None:
        self.path = path
        self.source = check_source(source)
        self.branch = branch
        self.git = git

    def run(self, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
        argv = [
            self.git,
            "-c",
            "core.hooksPath=" + str(self.path / "no-hooks"),
            "-c",
            "protocol.ext.allow=never",
            "--git-dir",
            str(self.path),
            *args,
        ]
        result = subprocess.run(  # noqa: S603 - fixed argument list, no shell
            argv,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=GIT_TIMEOUT,
            env={**_clean_env(), "GIT_TERMINAL_PROMPT": "0"},
        )
        if check and result.returncode != 0:
            raise SourceError(
                f"Git: {' '.join(args[:2])} fehlgeschlagen: {result.stderr.strip()[:300]}"
            )
        return result

    def fetch(self) -> None:
        if not (self.path / "HEAD").exists():
            self.path.mkdir(parents=True, exist_ok=True)
            subprocess.run(  # noqa: S603
                [self.git, "init", "--bare", "--quiet", str(self.path)],
                check=True,
                capture_output=True,
                timeout=60,
            )
        self.run(
            "fetch",
            "--quiet",
            "--prune",
            "--prune-tags",
            "--force",
            self.source,
            f"+refs/heads/{self.branch}:refs/remotes/source/{self.branch}",
            "+refs/tags/*:refs/tags/*",
        )

    def releases(self, installed: str | None, require_signature: bool = False) -> list[Release]:
        out = self.run(
            "for-each-ref",
            "--format=%(refname:short)%00%(objecttype)%00%(*objectname)%00%(objectname)",
            "refs/tags/v*",
        ).stdout
        current = parse_version(installed) if installed else None
        found: list[Release] = []
        for line in out.splitlines():
            tag, kind, peeled, obj = (line.split("\x00") + ["", "", ""])[:4]
            version = parse_version(tag)
            if version is None:
                continue
            commit = peeled or obj
            release = Release(tag, version, commit)
            if kind != "tag":
                release.problems.append("kein annotiertes Tag")
            message = self.run("tag", "-l", "--format=%(contents)", tag).stdout
            release.notes = _notes(message)
            if not self._on_branch(commit):
                release.problems.append(f"Commit ist nicht im Freigabe-Branch {self.branch}")
            if not _gates_ok(message, commit):
                release.problems.append("kein bestandener Release-Gate-Nachweis für diesen Commit")
            code_version = self.version_at(commit)
            if code_version != ".".join(map(str, version)):
                release.problems.append(f"Versionsnummer im Code ist {code_version!r}")
            if require_signature and self.run("verify-tag", tag, check=False).returncode != 0:
                release.problems.append("Signatur nicht bestätigt")
            if current is not None and version <= current:
                release.problems.append("nicht neuer als die installierte Version")
            found.append(release)
        found.sort(key=lambda r: r.version, reverse=True)
        return found

    def _on_branch(self, commit: str) -> bool:
        ref = f"refs/remotes/source/{self.branch}"
        return self.run("merge-base", "--is-ancestor", commit, ref, check=False).returncode == 0

    def version_at(self, commit: str) -> str | None:
        shown = self.run("show", f"{commit}:src/aido/__init__.py", check=False)
        match = _VERSION_RE.search(shown.stdout) if shown.returncode == 0 else None
        return match.group(1) if match else None

    def changes(self, old_commit: str | None, new_commit: str, limit: int = 30) -> list[str]:
        spec = f"{old_commit}..{new_commit}" if old_commit else new_commit
        result = self.run("log", "--format=%h %s", f"-{limit}", spec, check=False)
        return result.stdout.splitlines() if result.returncode == 0 else []


def _notes(message: str) -> str:
    lines = [line for line in message.splitlines() if not line.startswith(GATE_LINE)]
    return "\n".join(lines).strip()[:4000]


REQUIRED_GATES = ("A", "B", "lint", "format")


def _gates_ok(message: str, commit: str) -> bool:
    """The gate record names exactly this commit and every required gate as ``ok``."""
    for line in message.splitlines():
        if not line.startswith(GATE_LINE + " "):
            continue
        fields = dict(part.split("=", 1) for part in line[len(GATE_LINE) :].split() if "=" in part)
        if fields.get("commit") == commit and all(fields.get(g) == "ok" for g in REQUIRED_GATES):
            return True
    return False


def _clean_env() -> dict[str, str]:
    import os

    env = dict(os.environ)
    for name in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE"):
        env.pop(name, None)
    return env
