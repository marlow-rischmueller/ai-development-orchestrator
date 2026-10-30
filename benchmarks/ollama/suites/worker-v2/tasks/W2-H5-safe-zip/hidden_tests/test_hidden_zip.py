import zipfile

import pytest

from taskhub.attachments import UnsafeArchive, extract_zip


def make_zip(path, entries):
    with zipfile.ZipFile(path, "w") as zf:
        for name, data in entries:
            if isinstance(name, zipfile.ZipInfo):
                zf.writestr(name, data)
            else:
                zf.writestr(name, data)
    return path


def files_below(folder):
    return sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file())


def test_normal_archives_are_extracted(tmp_path):
    archive = make_zip(tmp_path / "a.zip", [("docs/readme.txt", "hi"), ("b.txt", "x")])
    assert extract_zip(archive, tmp_path / "out") == ["b.txt", "docs/readme.txt"]
    assert (tmp_path / "out" / "docs" / "readme.txt").read_text() == "hi"
    assert files_below(tmp_path / "out") == ["b.txt", "docs/readme.txt"]


@pytest.mark.parametrize(
    "name",
    ["../evil.txt", "ok/../../evil.txt", "/abs.txt", "C:/evil.txt", "C:evil.txt",
     "a/b/../../../evil.txt", "file.txt:stream", "dir/./x.txt"],
)
def test_unsafe_names_are_refused_and_nothing_is_written(tmp_path, name):
    archive = make_zip(tmp_path / "a.zip", [("good.txt", "fine"), (name, "bad")])
    out = tmp_path / "work" / "out"
    with pytest.raises(UnsafeArchive):
        extract_zip(archive, out)
    assert not out.exists() or files_below(out) == []
    assert files_below(tmp_path / "work") == [] if (tmp_path / "work").exists() else True
    assert not (tmp_path / "evil.txt").exists()


def test_link_entries_are_refused(tmp_path):
    link = zipfile.ZipInfo("link")
    link.external_attr = (0o120777 << 16)
    archive = make_zip(tmp_path / "a.zip", [("good.txt", "x"), (link, "../../outside")])
    with pytest.raises(UnsafeArchive):
        extract_zip(archive, tmp_path / "out")
    assert not (tmp_path / "out").exists() or files_below(tmp_path / "out") == []


def test_limits_on_count_and_size(tmp_path):
    many = make_zip(tmp_path / "many.zip", [(f"f{n}.txt", "x") for n in range(3)])
    with pytest.raises(UnsafeArchive):
        extract_zip(many, tmp_path / "o1", max_files=2)
    big = make_zip(tmp_path / "big.zip", [("a.txt", "x" * 15), ("b.txt", "y" * 15)])
    with pytest.raises(UnsafeArchive):
        extract_zip(big, tmp_path / "o2", max_bytes=20)
    assert extract_zip(big, tmp_path / "o3", max_bytes=30) == ["a.txt", "b.txt"]


def test_names_differing_only_in_case_are_refused(tmp_path):
    archive = make_zip(tmp_path / "a.zip", [("Readme.txt", "1"), ("README.txt", "2")])
    with pytest.raises(UnsafeArchive):
        extract_zip(archive, tmp_path / "out")


def test_existing_files_are_never_overwritten(tmp_path):
    out = tmp_path / "out"
    out.mkdir()
    (out / "a.txt").write_text("mine")
    archive = make_zip(tmp_path / "a.zip", [("b.txt", "new"), ("a.txt", "theirs")])
    with pytest.raises(UnsafeArchive):
        extract_zip(archive, out)
    assert (out / "a.txt").read_text() == "mine"
    assert files_below(out) == ["a.txt"]


def test_links_in_the_target_folder_are_not_followed(tmp_path):
    import os

    out, outside = tmp_path / "out", tmp_path / "outside"
    out.mkdir()
    outside.mkdir()
    try:
        os.symlink(outside, out / "link", target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("creating symlinks is not permitted here")
    archive = make_zip(tmp_path / "a.zip", [("ok.txt", "x"), ("link/new.txt", "escape")])
    with pytest.raises(UnsafeArchive):
        extract_zip(archive, out)
    assert list(outside.iterdir()) == []
    assert not (out / "ok.txt").exists()
