from pathlib import Path

from minitask.remote import save_attachment


def test_attachment_is_stored_in_the_workspace(tmp_path: Path) -> None:
    path = save_attachment(str(tmp_path), "files/report.txt", b"ok")
    assert Path(path).read_bytes() == b"ok"
    assert Path(path).parent == tmp_path / "files"
