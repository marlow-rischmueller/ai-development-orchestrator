import os

import pytest

from taskhub.paths import UnsafePath
from taskhub.workspace import Workspace


@pytest.fixture
def ws(tmp_path):
    root = tmp_path / "ws"
    root.mkdir()
    return Workspace(root)


def outside_files(tmp_path):
    return sorted(p.name for p in tmp_path.iterdir() if p.is_file())


def test_normal_paths_work(ws):
    ws.write_text("notes/a.txt", "hi")
    assert ws.read_text("notes/a.txt") == "hi"
    ws.write_text("dir\\b.txt", "x")  # backslash as separator
    assert (ws.root / "dir" / "b.txt").read_text() == "x"
    for name in ("console.txt", "com10.txt", "nullable.txt", ".hidden", "a.b.c"):
        ws.write_text(name, "ok")
    ws.delete("notes/a.txt")
    assert not (ws.root / "notes" / "a.txt").exists()


@pytest.mark.parametrize(
    "relative",
    ["../x.txt", "a/../../x.txt", "a\\..\\..\\x.txt", "/etc/x", "C:/x.txt", "C:x.txt",
     "//server/share/x.txt", "\\\\server\\share\\x.txt", "CON", "con.txt", "NUL.log",
     "aux/x.txt", "com1", "LPT9.txt", "file.txt:stream", "name.", "name ", "dir./x.txt",
     "", ".", "a\x00b"],
)
def test_unsafe_paths_are_refused_everywhere(ws, tmp_path, relative):
    for call in (lambda: ws.write_text(relative, "bad"), lambda: ws.read_text(relative),
                 lambda: ws.delete(relative)):
        with pytest.raises(UnsafePath):
            call()
    assert outside_files(tmp_path) == []


def test_links_out_of_the_workspace_are_refused(ws, tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    try:
        os.symlink(outside, ws.root / "link", target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("creating symlinks is not permitted here")
    with pytest.raises(UnsafePath):
        ws.write_text("link/x.txt", "bad")
    with pytest.raises(UnsafePath):
        ws.read_text("link/x.txt")
    assert list(outside.iterdir()) == []
