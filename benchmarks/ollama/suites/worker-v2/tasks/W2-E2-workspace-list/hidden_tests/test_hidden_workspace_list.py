import pytest

from taskhub.paths import UnsafePath
from taskhub.workspace import Workspace


def make(tmp_path, *names):
    ws = Workspace(tmp_path / "ws")
    for name in names:
        ws.write_text(name, "x")
    return ws


def test_lists_all_files_recursively_and_sorted(tmp_path):
    ws = make(tmp_path, "b.txt", "a/z.txt", "a/b/c.txt")
    (tmp_path / "ws" / "empty-folder").mkdir()
    assert ws.list_files() == ["a/b/c.txt", "a/z.txt", "b.txt"]


def test_prefix_selects_a_folder(tmp_path):
    ws = make(tmp_path, "b.txt", "a/z.txt", "a/b/c.txt")
    assert ws.list_files("a") == ["a/b/c.txt", "a/z.txt"]
    assert ws.list_files("a/") == ["a/b/c.txt", "a/z.txt"]
    assert ws.list_files("a/b") == ["a/b/c.txt"]


def test_prefix_is_a_folder_not_the_start_of_a_name(tmp_path):
    ws = make(tmp_path, "a/x.txt", "ab/y.txt", "a.txt")
    assert ws.list_files("a") == ["a/x.txt"]


def test_missing_folders_give_an_empty_list(tmp_path):
    assert Workspace(tmp_path / "none").list_files() == []
    assert make(tmp_path, "a/x.txt").list_files("missing") == []


def test_results_use_forward_slashes(tmp_path):
    ws = make(tmp_path, "deep/er/file.txt")
    assert all("\\" not in p for p in ws.list_files())


def test_prefix_cannot_leave_the_workspace(tmp_path):
    ws = make(tmp_path, "a/x.txt")
    with pytest.raises(UnsafePath):
        ws.list_files("../")
