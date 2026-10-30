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
    import builtins
    import io

    path = tmp_path / "out.json"
    path.write_text("OLD CONTENT", "utf-8")
    original_open = io.open

    class DiskFull:
        """A writable file that accepts half of the first write, then fails."""

        def __init__(self, handle):
            self._handle = handle

        def write(self, data):
            self._handle.write(data[: max(1, len(data) // 2)])
            self._handle.flush()
            raise OSError("disk full")

        def writelines(self, lines):
            for line in lines:
                self.write(line)

        def __getattr__(self, name):
            return getattr(self._handle, name)

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            self._handle.close()
            return False

    def failing_open(file, mode="r", *args, **kwargs):
        handle = original_open(file, mode, *args, **kwargs)
        name = str(file)
        if any(m in mode for m in "wax+") and not name.endswith((".db", "-journal")):
            return DiskFull(handle)
        return handle

    monkeypatch.setattr(io, "open", failing_open)
    monkeypatch.setattr(builtins, "open", failing_open)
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
