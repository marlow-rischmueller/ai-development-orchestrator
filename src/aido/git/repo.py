"""Git operations used by the task engine.

Only additive, reversible operations are offered: create branches and
worktrees, commit inside AIDO worktrees, fast-forward a branch with a
compare-and-set ``update-ref`` (or ``merge --ff-only`` where it is checked
out). Deleting is limited to a compare-and-set removal that callers use only
for AIDO's own, fully integrated branches after the user confirmed it. There
is deliberately no reset, force or push. Every call uses an argument list (no shell), a
timeout, no terminal prompts and disabled repository hooks, because hooks are
code from the (untrusted) repository.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

GIT_TIMEOUT_SECONDS = 120.0
SHA_RE = re.compile(r"[0-9a-f]{40}([0-9a-f]{24})?")
FALLBACK_NAME = "AIDO"
FALLBACK_EMAIL = "aido@localhost.invalid"


class GitError(Exception):
    """A Git command failed; ``str()`` is safe to show, ``detail`` holds Git output."""

    def __init__(self, message: str, detail: str | None = None) -> None:
        super().__init__(message)
        self.detail = detail


@dataclass(frozen=True)
class CommitResult:
    sha: str
    created: bool  # False if there was nothing to commit


class GitRepo:
    """A Git repository (or one of its worktrees) at ``path``."""

    def __init__(
        self,
        path: Path,
        *,
        hooks_dir: Path,
        git: str | None = None,
        env: Mapping[str, str] | None = None,
        timeout: float = GIT_TIMEOUT_SECONDS,
    ) -> None:
        self.path = path
        self._hooks_dir = hooks_dir
        resolved = git or shutil.which("git")
        if resolved is None:
            raise GitError("Git is not available")
        self._git = resolved
        base = dict(os.environ if env is None else env)
        base.update(
            {
                "GIT_TERMINAL_PROMPT": "0",
                "GCM_INTERACTIVE": "never",
                "GIT_OPTIONAL_LOCKS": "0",
                "LC_ALL": "C",
            }
        )
        for name in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE"):
            base.pop(name, None)
        self._env = base
        self._timeout = timeout

    def at(self, path: Path) -> GitRepo:
        """The same repository, operated from another worktree directory."""
        return GitRepo(
            path, hooks_dir=self._hooks_dir, git=self._git, env=self._env, timeout=self._timeout
        )

    def run(self, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
        self._hooks_dir.mkdir(parents=True, exist_ok=True)
        argv = [
            self._git,
            "-c",
            f"core.hooksPath={self._hooks_dir}",
            "-c",
            "core.fsmonitor=false",
            "-c",
            "core.longpaths=true",
            "-c",
            "credential.helper=",
            "-C",
            str(self.path),
            *args,
        ]
        try:
            completed = subprocess.run(  # noqa: S603 - fixed argument list, no shell
                argv,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                stdin=subprocess.DEVNULL,
                timeout=self._timeout,
                check=False,
                env=self._env,
            )
        except subprocess.TimeoutExpired as exc:
            raise GitError(f"git {args[0]} timed out") from exc
        except OSError as exc:
            raise GitError("Git could not be started", detail=str(exc)) from exc
        if check and completed.returncode != 0:
            raise GitError(
                f"git {args[0]} failed (exit {completed.returncode})",
                detail=(completed.stderr or completed.stdout).strip()[-2000:],
            )
        return completed

    def remote_run(self, *args: str, timeout: float = 120.0) -> subprocess.CompletedProcess[str]:
        """A network Git command (ls-remote, push, fetch) for AIDO itself, never for agents.

        Unlike :meth:`run` it keeps the user's configured credential helper (for example
        the Git Credential Manager or ``gh auth git-credential``), so pushing works with the
        user's own login. Hooks stay disabled and Git never prompts interactively; a missing
        login therefore fails fast instead of hanging.
        """
        self._hooks_dir.mkdir(parents=True, exist_ok=True)
        argv = [
            self._git,
            "-c",
            f"core.hooksPath={self._hooks_dir}",
            "-c",
            "core.fsmonitor=false",
            "-C",
            str(self.path),
            *args,
        ]
        try:
            return subprocess.run(  # noqa: S603 - fixed argument list, no shell
                argv,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                stdin=subprocess.DEVNULL,
                timeout=timeout,
                check=False,
                env=self._env,
            )
        except subprocess.TimeoutExpired as exc:
            raise GitError(f"git {args[0]} timed out (network?)") from exc
        except OSError as exc:
            raise GitError("Git could not be started", detail=str(exc)) from exc

    def _out(self, *args: str) -> str:
        return self.run(*args).stdout.strip()

    # --- queries -------------------------------------------------------------

    def current_branch(self) -> str | None:
        completed = self.run("symbolic-ref", "--quiet", "--short", "HEAD", check=False)
        name = completed.stdout.strip()
        return name if completed.returncode == 0 and name else None

    def rev_parse(self, ref: str) -> str:
        sha = self._out("rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}")
        if not SHA_RE.fullmatch(sha):
            raise GitError(f"cannot resolve {ref}")
        return sha

    def try_rev_parse(self, ref: str) -> str | None:
        completed = self.run("rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}", check=False)
        sha = completed.stdout.strip()
        return sha if completed.returncode == 0 and SHA_RE.fullmatch(sha) else None

    def branch_exists(self, name: str) -> bool:
        return self.try_rev_parse(f"refs/heads/{name}") is not None

    def is_ancestor(self, ancestor: str, descendant: str) -> bool:
        completed = self.run("merge-base", "--is-ancestor", ancestor, descendant, check=False)
        if completed.returncode not in (0, 1):
            raise GitError("git merge-base failed", detail=completed.stderr.strip())
        return completed.returncode == 0

    def status_porcelain(self) -> list[str]:
        out = self.run("status", "--porcelain=v1", "--untracked-files=all").stdout
        return [line for line in out.splitlines() if line.strip()]

    def is_clean(self) -> bool:
        return not self.status_porcelain()

    def diff(self, base: str, head: str, max_bytes: int = 150_000) -> tuple[str, bool]:
        text = self.run("diff", "--no-color", "--no-ext-diff", f"{base}..{head}", "--").stdout
        encoded = text.encode("utf-8", errors="replace")
        if len(encoded) <= max_bytes:
            return text, False
        return encoded[:max_bytes].decode("utf-8", errors="ignore"), True

    def diff_stat(self, base: str, head: str) -> str:
        return self._out("diff", "--no-color", "--stat", f"{base}..{head}", "--")

    def changed_files(self, base: str, head: str) -> list[str]:
        out = self._out("diff", "--name-only", f"{base}..{head}", "--")
        return [line for line in out.splitlines() if line]

    def show_file(self, sha: str, path: str, max_bytes: int = 60_000) -> str | None:
        """Content of ``path`` at ``sha`` (None for deleted or binary files)."""
        completed = self.run("show", f"{sha}:{path}", check=False)
        if completed.returncode != 0 or "\x00" in completed.stdout:
            return None
        text = completed.stdout
        return text if len(text) <= max_bytes else text[:max_bytes] + "\n… (gekürzt)"

    def tracked_files(self, sha: str, limit: int = 400) -> list[str]:
        out = self._out("ls-tree", "-r", "--name-only", sha)
        return out.splitlines()[:limit]

    def commits_between(self, base: str, head: str) -> list[str]:
        out = self._out("rev-list", "--reverse", f"{base}..{head}")
        return [line for line in out.splitlines() if line]

    def worktree_paths(self) -> list[Path]:
        out = self._out("worktree", "list", "--porcelain")
        return [Path(line[9:]) for line in out.splitlines() if line.startswith("worktree ")]

    def worktrees(self) -> list[dict[str, str | None]]:
        """Every worktree with its checked-out branch (``None`` if detached)."""
        entries: list[dict[str, str | None]] = []
        current: dict[str, str | None] = {}
        for line in self._out("worktree", "list", "--porcelain").splitlines() + [""]:
            if not line:
                if current:
                    entries.append(current)
                current = {}
            elif line.startswith("worktree "):
                current = {"path": line[9:], "branch": None, "head": None}
            elif line.startswith("branch refs/heads/"):
                current["branch"] = line[len("branch refs/heads/") :]
            elif line.startswith("HEAD "):
                current["head"] = line[5:]
        return entries

    def branches(self, pattern: str = "") -> dict[str, str]:
        """Local branch name -> tip SHA; ``pattern`` is a prefix below ``refs/heads/``."""
        ref = f"refs/heads/{pattern}" if pattern else "refs/heads/"
        out = self._out("for-each-ref", "--format=%(refname:short) %(objectname)", ref)
        result = {}
        for line in out.splitlines():
            name, _, sha = line.rpartition(" ")
            if name and SHA_RE.fullmatch(sha):
                result[name] = sha
        return result

    def count_commits(self, base: str, head: str) -> int:
        return int(self._out("rev-list", "--count", f"{base}..{head}") or 0)

    def log_subjects(self, base: str, head: str, limit: int = 50) -> list[tuple[str, str]]:
        out = self._out("log", f"--max-count={limit}", "--format=%H %s", f"{base}..{head}")
        return [tuple(line.split(" ", 1)) for line in out.splitlines() if " " in line]  # type: ignore[misc]

    def merge_ff_only(self, sha: str) -> None:
        """Fast-forward the branch checked out in this worktree (updates its files)."""
        self.run("merge", "--ff-only", "--no-edit", "--no-verify", sha)

    def delete_branch(self, branch: str, expected_sha: str) -> None:
        """Delete a local branch only if it still points at ``expected_sha``."""
        self.run("update-ref", "-d", f"refs/heads/{branch}", expected_sha)

    def is_dirty(self, include_untracked: bool = True) -> bool:
        args = ["status", "--porcelain=v1"]
        if not include_untracked:
            args.append("--untracked-files=no")
        return bool(self.run(*args).stdout.strip())

    # --- additive operations ----------------------------------------------

    def create_branch(self, name: str, sha: str) -> None:
        """Create ``name`` at ``sha``; fails if it already exists (never moves a branch)."""
        self.run("branch", "--no-track", name, sha)

    def add_worktree(self, path: Path, branch: str, start_sha: str) -> None:
        """New worktree at ``path`` on a new branch ``branch`` starting at ``start_sha``."""
        path.parent.mkdir(parents=True, exist_ok=True)
        self.run("worktree", "add", "-b", branch, str(path), start_sha)

    def add_existing_branch_worktree(self, path: Path, branch: str) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.run("worktree", "add", str(path), branch)

    def add_detached_worktree(self, path: Path, sha: str) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.run("worktree", "add", "--detach", str(path), sha)

    def has_any_local_files(self) -> bool:
        """True if this worktree has modified, untracked *or ignored* files."""
        out = self._out("status", "--porcelain", "--ignored=matching", "--untracked-files=all")
        return bool(out.strip())

    def remove_clean_worktree(self, path: Path) -> bool:
        """Remove a (task) worktree without force; Git refuses if anything is in it.

        Run from the main repository: on Windows a process cannot delete its own working
        directory.
        """
        done = self.run("worktree", "remove", str(path), check=False)
        self.run("worktree", "prune", check=False)
        if done.returncode == 0 and path.is_dir() and not any(path.iterdir()):
            path.rmdir()  # Windows may leave the empty folder behind
        return done.returncode == 0

    def remove_worktree(self, path: Path) -> None:
        """Remove an AIDO-owned temporary worktree (detached review checkouts only)."""
        self.run("worktree", "remove", "--force", str(path), check=False)
        self.run("worktree", "prune", check=False)

    def commit_all(self, message: str) -> CommitResult:
        """Stage everything in this worktree and commit; hooks are disabled."""
        self.run("add", "--all")
        if not self.run("diff", "--cached", "--quiet", check=False).returncode:
            return CommitResult(sha=self.rev_parse("HEAD"), created=False)
        identity: list[str] = []
        if not self.run("config", "user.email", check=False).stdout.strip():
            identity = ["-c", f"user.name={FALLBACK_NAME}", "-c", f"user.email={FALLBACK_EMAIL}"]
        if identity:
            # -c must precede the subcommand; rebuild the call explicitly.
            self._commit_with(identity, message)
        else:
            self.run("commit", "--no-verify", "--no-gpg-sign", "-q", "-m", message)
        return CommitResult(sha=self.rev_parse("HEAD"), created=True)

    def _commit_with(self, config: Sequence[str], message: str) -> None:
        argv = [*config, "commit", "--no-verify", "--no-gpg-sign", "-q", "-m", message]
        self.run(*argv)

    def fast_forward_branch(self, branch: str, new_sha: str, expected_old_sha: str) -> None:
        """Move ``branch`` from ``expected_old_sha`` to its descendant ``new_sha``.

        ``update-ref`` with an old value is a compare-and-set: if the branch moved
        meanwhile, Git refuses and nothing changes.
        """
        if not self.is_ancestor(expected_old_sha, new_sha):
            raise GitError(f"{new_sha[:12]} is not a fast-forward of {branch}")
        self.run(
            "update-ref",
            "-m",
            "aido: fast-forward integration after passed review gate",
            f"refs/heads/{branch}",
            new_sha,
            expected_old_sha,
        )
