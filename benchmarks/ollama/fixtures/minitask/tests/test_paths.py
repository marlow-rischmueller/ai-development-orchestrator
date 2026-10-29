from pathlib import Path

import pytest

from minitask.paths import UnsafePath, safe_join


def test_inside_paths_are_joined(tmp_path: Path) -> None:
    assert safe_join(tmp_path, "a/b.txt") == (tmp_path / "a" / "b.txt").resolve()


def test_parent_escape_is_refused(tmp_path: Path) -> None:
    with pytest.raises(UnsafePath):
        safe_join(tmp_path, "../outside.txt")
