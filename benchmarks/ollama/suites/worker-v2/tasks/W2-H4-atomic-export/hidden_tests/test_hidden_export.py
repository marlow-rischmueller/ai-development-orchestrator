import json

import pytest

from taskhub import export as export_module
from taskhub.export import ExportError, export_json, import_json
from taskhub.models import Status, Task
from taskhub.store import Store


@pytest.fixture
def store(tmp_path):
    s = Store(tmp_path / "src.db")
    s.add(Task("a", "Alpha", priority=1))
    s.add(Task("b", "Beta", priority=2, depends_on=["a"]))
    s.transition("a", Status.QUEUED, Status.RUNNING)
    return s


def test_roundtrip_keeps_every_field(tmp_path, store):
    path = tmp_path / "out.json"
    assert export_json(store, path) == 2
    data = json.loads(path.read_text("utf-8"))
    assert data["format"] == "taskhub-export" and len(data["sha256"]) == 64
    target = Store(tmp_path / "dst.db")
    assert import_json(target, path) == 2
    a, b = target.get("a"), target.get("b")
    assert (a.status, a.attempts, b.depends_on, b.priority) == (Status.RUNNING, 1, ["a"], 2)


def test_a_failed_export_leaves_the_old_file_untouched(tmp_path, store, monkeypatch):
    path = tmp_path / "out.json"
    path.write_text("OLD CONTENT", "utf-8")

    def broken_dump(obj, fp, *args, **kwargs):
        fp.write('{"format": "taskhub-export", "tasks": [')
        raise OSError("disk full")

    def broken_dumps(*args, **kwargs):
        raise OSError("disk full")

    monkeypatch.setattr(export_module.json, "dump", broken_dump)
    monkeypatch.setattr(export_module.json, "dumps", broken_dumps)
    with pytest.raises(OSError):
        export_json(store, path)
    monkeypatch.undo()
    assert path.read_text("utf-8") == "OLD CONTENT"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["out.json", "src.db"]


def test_damaged_files_are_refused(tmp_path, store):
    path = tmp_path / "out.json"
    export_json(store, path)
    good = path.read_text("utf-8")
    target = Store(tmp_path / "dst.db")
    for damaged in (
        good[: len(good) // 2],
        good.replace("Alpha", "Alpho"),
        good.replace("taskhub-export", "other-format"),
        "not json at all",
        json.dumps({"format": "taskhub-export", "version": 2, "tasks": [], "sha256": ""}),
    ):
        path.write_text(damaged, "utf-8")
        with pytest.raises(ExportError):
            import_json(target, path)
    assert target.all() == []


def test_import_is_all_or_nothing(tmp_path, store):
    path = tmp_path / "out.json"
    export_json(store, path)
    target = Store(tmp_path / "dst.db")
    target.add(Task("b", "already there"))
    with pytest.raises(ExportError):
        import_json(target, path)
    assert [t.id for t in target.all()] == ["b"]
    assert target.get("b").title == "already there"
