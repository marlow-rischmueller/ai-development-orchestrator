import hashlib
import json

import pytest

from taskhub.export import ExportError, export_json, import_json
from taskhub.models import Status, Task
from taskhub.store import Store


@pytest.fixture
def store(tmp_path):
    s = Store(tmp_path / "src.db")
    s.add(Task("a", "Alpha", priority=1))
    s.add(Task("b", "Beta", priority=2, depends_on=["a"]))
    s.add(Task("c", "Gamma", priority=3))
    s.transition("a", Status.QUEUED, Status.RUNNING)
    s.transition("c", Status.QUEUED, Status.RUNNING)
    s.transition("c", Status.RUNNING, Status.FAILED, error="boom")
    return s


def checksum(tasks):
    canonical = json.dumps(tasks, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def test_roundtrip_keeps_every_field(tmp_path, store):
    path = tmp_path / "out.json"
    assert export_json(store, path) == 3
    data = json.loads(path.read_text("utf-8"))
    assert data["format"] == "taskhub-export" and data["version"] == 1
    assert data["sha256"] == checksum(data["tasks"])
    target = Store(tmp_path / "dst.db")
    assert import_json(target, path) == 3
    for task in store.all():
        assert target.get(task.id) == task  # every field, including last_error


def test_a_failure_while_writing_leaves_the_old_file_untouched(tmp_path, store, monkeypatch):
    path = tmp_path / "out.json"
    path.write_text("OLD CONTENT", "utf-8")
    original = json.JSONEncoder.iterencode

    def failing(self, o, *args, **kwargs):
        chunks = original(self, o, *args, **kwargs)
        if isinstance(o, dict) and "tasks" in o:  # the document itself, not the checksum
            def partial():
                for number, chunk in enumerate(chunks):
                    if number == 5:
                        raise OSError("disk full")
                    yield chunk
            return partial()
        return chunks

    monkeypatch.setattr(json.JSONEncoder, "iterencode", failing)
    with pytest.raises(OSError):
        export_json(store, path)
    monkeypatch.undo()
    assert path.read_text("utf-8") == "OLD CONTENT"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["out.json", "src.db"]


@pytest.mark.parametrize(
    ("field", "value"),
    [("priority", "3"), ("attempts", True), ("attempts", -1), ("title", 5),
     ("depends_on", "ab"), ("status", "paused"), ("last_error", None), ("id", "")],
)
def test_entries_with_wrong_types_are_refused_even_with_a_valid_checksum(
    tmp_path, store, field, value
):
    path = tmp_path / "out.json"
    export_json(store, path)
    data = json.loads(path.read_text("utf-8"))
    data["tasks"][1][field] = value
    data["sha256"] = checksum(data["tasks"])
    path.write_text(json.dumps(data), "utf-8")
    target = Store(tmp_path / "dst.db")
    with pytest.raises(ExportError):
        import_json(target, path)
    assert target.all() == []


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
