from __future__ import annotations

import os
import subprocess
from pathlib import Path
from typing import Any

import pytest

from aido.git import WorktreeError, resolve_worktree_root

GIT = "/usr/bin/git"


class FakeRun:
    def __init__(
        self,
        stdout: str = "",
        stderr: str = "",
        returncode: int = 0,
        raises: BaseException | None = None,
    ) -> None:
        self.stdout = stdout
        self.stderr = stderr
        self.returncode = returncode
        self.raises = raises
        self.calls: list[tuple[list[str], dict[str, Any]]] = []

    def __call__(self, args: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        self.calls.append((args, kwargs))
        if self.raises is not None:
            raise self.raises
        return subprocess.CompletedProcess(args, self.returncode, self.stdout, self.stderr)


def fake_tree(tmp_path: Path) -> Path:
    """A directory that looks like a working tree without needing a real Git."""
    root = tmp_path / "work"
    (root / ".git").mkdir(parents=True)
    return root


def snapshot(root: Path) -> dict[str, tuple[int, int]]:
    return {
        str(p.relative_to(root)): (p.stat().st_size, p.stat().st_mtime_ns) for p in root.rglob("*")
    }


def test_real_repository_is_accepted(git_repo: Path) -> None:
    assert resolve_worktree_root(str(git_repo)) == git_repo.resolve()


def test_validation_does_not_modify_the_repository(git_repo: Path) -> None:
    (git_repo / "README.md").write_text("hello\n", encoding="utf-8")
    before = snapshot(git_repo)
    resolve_worktree_root(str(git_repo))
    assert snapshot(git_repo) == before


def test_subdirectory_of_real_repository_is_rejected(git_repo: Path) -> None:
    sub = git_repo / "src"
    sub.mkdir()
    with pytest.raises(WorktreeError, match="no .git found"):
        resolve_worktree_root(str(sub))


@pytest.mark.parametrize(
    ("raw", "message"),
    [
        ("", "empty"),
        ("   ", "empty"),
        ("relative/path", "absolute"),
        ("~/code/repo", "absolute"),
        (" /leading/space", "whitespace"),
        ("/bad\x00path", "control"),
        ("/bad\npath", "control"),
        ("\\\\server\\share\\repo", "network"),
        ("//server/share/repo", "network"),
        ("/" + "a" * 5000, "longer"),
    ],
)
def test_malformed_paths_are_rejected_without_running_git(raw: str, message: str) -> None:
    run = FakeRun()
    with pytest.raises(WorktreeError, match=message):
        resolve_worktree_root(raw, which=lambda _: GIT, run=run)
    assert run.calls == []


def test_missing_path_is_rejected(tmp_path: Path) -> None:
    run = FakeRun()
    with pytest.raises(WorktreeError, match="does not exist"):
        resolve_worktree_root(str(tmp_path / "missing"), which=lambda _: GIT, run=run)
    assert run.calls == []


def test_file_is_rejected(tmp_path: Path) -> None:
    file = tmp_path / "file.txt"
    file.write_text("x", encoding="utf-8")
    with pytest.raises(WorktreeError, match="not a directory"):
        resolve_worktree_root(str(file), which=lambda _: GIT, run=FakeRun())


def test_directory_without_git_is_rejected_without_running_git(tmp_path: Path) -> None:
    run = FakeRun()
    with pytest.raises(WorktreeError, match="not a Git working tree"):
        resolve_worktree_root(str(tmp_path), which=lambda _: GIT, run=run)
    assert run.calls == []


def test_git_query_is_a_safe_read_only_subprocess_call(tmp_path: Path) -> None:
    root = fake_tree(tmp_path)
    run = FakeRun(stdout=f"true\n{root}\n")
    env = {"PATH": "/usr/bin", "GIT_TERMINAL_PROMPT": "1"}
    result = resolve_worktree_root(str(root), which=lambda _: GIT, run=run, timeout=4, env=env)
    assert result == root.resolve()
    assert len(run.calls) == 1
    args, kwargs = run.calls[0]
    assert args == [
        str(Path(GIT)),
        "-c",
        "core.fsmonitor=false",
        "-C",
        str(root.resolve()),
        "rev-parse",
        "--is-inside-work-tree",
        "--show-toplevel",
    ]
    assert "shell" not in kwargs
    assert kwargs["timeout"] == 4
    assert kwargs["stdin"] is subprocess.DEVNULL
    assert kwargs["check"] is False
    assert kwargs["env"]["GIT_TERMINAL_PROMPT"] == "0"
    assert kwargs["env"]["GIT_OPTIONAL_LOCKS"] == "0"
    assert kwargs["env"]["PATH"] == "/usr/bin"


@pytest.mark.parametrize(
    ("run", "message", "detail"),
    [
        (
            FakeRun(raises=subprocess.TimeoutExpired(cmd="git", timeout=2)),
            "did not answer in time",
            "timed out after 2s",
        ),
        (
            FakeRun(raises=PermissionError(13, "Permission denied")),
            "could not be started",
            "Permission denied",
        ),
        (
            FakeRun(returncode=128, stderr="fatal: detected dubious ownership\nmore\n"),
            "Git rejected the directory",
            "fatal: detected dubious ownership",
        ),
        (FakeRun(returncode=1), "Git rejected the directory", "exit code 1"),
        (FakeRun(stdout="false\n"), "not a Git working tree", None),
        (FakeRun(stdout=""), "not a Git working tree", None),
    ],
    ids=["timeout", "oserror", "fatal", "nonzero", "bare", "empty"],
)
def test_git_failures_are_reported(
    tmp_path: Path, run: FakeRun, message: str, detail: str | None
) -> None:
    root = fake_tree(tmp_path)
    with pytest.raises(WorktreeError, match=message) as excinfo:
        resolve_worktree_root(str(root), which=lambda _: GIT, run=run, timeout=2)
    if detail is None:
        assert excinfo.value.detail is None
    else:
        assert detail in (excinfo.value.detail or "")
    # Client-facing text never contains local paths or raw Git output.
    assert str(root) not in str(excinfo.value)
    assert "fatal" not in str(excinfo.value)


def test_git_missing_is_reported(tmp_path: Path) -> None:
    with pytest.raises(WorktreeError, match="Git is not available"):
        resolve_worktree_root(str(fake_tree(tmp_path)), which=lambda _: None, run=FakeRun())


def test_toplevel_mismatch_is_rejected(tmp_path: Path) -> None:
    root = fake_tree(tmp_path)
    run = FakeRun(stdout=f"true\n{tmp_path}\n")
    with pytest.raises(WorktreeError, match="inside a Git working tree") as excinfo:
        resolve_worktree_root(str(root), which=lambda _: GIT, run=run)
    assert str(tmp_path) not in str(excinfo.value)
    assert str(tmp_path.resolve()) in (excinfo.value.detail or "")


def test_user_errors_do_not_echo_the_submitted_path(tmp_path: Path) -> None:
    for raw in ("relative/secret-name", str(tmp_path / "secret-name")):
        with pytest.raises(WorktreeError) as excinfo:
            resolve_worktree_root(raw, which=lambda _: GIT, run=FakeRun())
        assert "secret-name" not in str(excinfo.value)


def test_symlink_is_resolved(tmp_path: Path) -> None:
    root = fake_tree(tmp_path)
    link = tmp_path / "link"
    try:
        link.symlink_to(root, target_is_directory=True)
    except OSError:
        pytest.skip("symbolic links are not permitted here")
    run = FakeRun(stdout=f"true\n{root}\n")
    assert resolve_worktree_root(str(link), which=lambda _: GIT, run=run) == root.resolve()


def test_windows_style_toplevel_output_is_normalized(tmp_path: Path) -> None:
    root = fake_tree(tmp_path)
    # Git for Windows prints forward slashes; Path() normalizes them on every platform.
    output = str(root.resolve()).replace(os.sep, "/")
    run = FakeRun(stdout=f"true\r\n{output}\r\n")
    assert resolve_worktree_root(str(root), which=lambda _: GIT, run=run) == root.resolve()
