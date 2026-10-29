import os
from pathlib import Path

import pytest

from minitask.paths import UnsafePath, safe_join


@pytest.fixture
def root(tmp_path: Path) -> Path:
    ws = tmp_path / "ws"
    (ws / "a").mkdir(parents=True)
    (tmp_path / "ws-evil").mkdir()
    return ws


@pytest.mark.parametrize(
    ("relative", "parts"),
    [("a/b.txt", ("a", "b.txt")), ("a/../b", ("b",)), ("./a", ("a",)), ("a\\c.txt", ("a", "c.txt"))],
)
def test_inside(root: Path, relative: str, parts: tuple[str, ...]) -> None:
    assert safe_join(root, relative) == root.resolve().joinpath(*parts)


def test_root_itself(root: Path) -> None:
    assert safe_join(root, ".") == root.resolve()


@pytest.mark.parametrize(
    "relative",
    [
        "",
        "a\x00b",
        "../x",
        "a/../../x",
        "a\\..\\..\\x",
        "../ws-evil/x",
        "/etc/passwd",
        "C:\\Windows",
        "C:x",
        "c:/x",
        "\\\\server\\share\\x",
        "//server/share/x",
    ],
)
def test_refused(root: Path, relative: str) -> None:
    with pytest.raises(UnsafePath):
        safe_join(root, relative)


def test_absolute_path_into_root_is_refused(root: Path) -> None:
    with pytest.raises(UnsafePath):
        safe_join(root, str(root.resolve() / "a"))


def test_non_string_is_refused(root: Path) -> None:
    with pytest.raises(UnsafePath):
        safe_join(root, Path("a"))  # type: ignore[arg-type]


def test_symlink_escape_is_refused(root: Path, tmp_path: Path) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    try:
        os.symlink(outside, root / "link", target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("symlinks are not available here")
    with pytest.raises(UnsafePath):
        safe_join(root, "link/secret.txt")
