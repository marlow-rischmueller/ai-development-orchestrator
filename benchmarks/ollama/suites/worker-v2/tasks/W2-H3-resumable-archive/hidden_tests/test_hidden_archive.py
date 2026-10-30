import json

import pytest

from taskhub.archive import archive_done, read_archive
from taskhub.models import Status, Task
from taskhub.store import Store


@pytest.fixture
def store(tmp_path):
    s = Store(tmp_path / "t.db")
    for name in ("a", "b", "c"):
        s.add(Task(name, name.upper(), status=Status.DONE))
    s.add(Task("open", "still queued"))
    return s


def ids(path):
    return sorted(str(r["id"]) for r in read_archive(path))


def test_done_tasks_are_moved_once(tmp_path, store):
    path = tmp_path / "archive.jsonl"
    assert archive_done(store, path) == 3
    assert ids(path) == ["a", "b", "c"]
    assert [t.id for t in store.all()] == ["open"]
    record = read_archive(path)[0]
    assert record["status"] == "done" and record["title"] == "A"


def test_a_second_run_changes_nothing(tmp_path, store):
    path = tmp_path / "archive.jsonl"
    archive_done(store, path)
    before = path.read_bytes()
    assert archive_done(store, path) == 0
    assert path.read_bytes() == before


def test_an_interrupted_deletion_is_finished_without_duplicates(tmp_path, store, monkeypatch):
    path = tmp_path / "archive.jsonl"
    original = Store.delete
    calls = {"n": 0}

    def flaky(self, task_id):
        calls["n"] += 1
        if calls["n"] == 2:
            raise RuntimeError("crash")
        return original(self, task_id)

    monkeypatch.setattr(Store, "delete", flaky)
    with pytest.raises(RuntimeError):
        archive_done(store, path)
    monkeypatch.setattr(Store, "delete", original)
    archive_done(store, path)
    assert ids(path) == ["a", "b", "c"]
    assert [t.id for t in store.all()] == ["open"]


def test_a_task_archived_but_not_deleted_is_not_archived_again(tmp_path, store):
    path = tmp_path / "archive.jsonl"
    path.write_text(json.dumps({"id": "a", "title": "A", "status": "done"}) + "\n", "utf-8")
    archive_done(store, path)
    assert ids(path) == ["a", "b", "c"]


def test_a_cut_off_last_line_is_ignored_and_repaired(tmp_path, store):
    path = tmp_path / "archive.jsonl"
    path.write_text(json.dumps({"id": "old", "status": "done"}) + "\n" + '{"id": "a", "tit', "utf-8")
    assert ids(path) == ["old"]
    archive_done(store, path)
    lines = path.read_text("utf-8").splitlines()
    assert all(json.loads(line) for line in lines)
    assert ids(path) == ["a", "b", "c", "old"]


def test_missing_archive_reads_as_empty(tmp_path):
    assert read_archive(tmp_path / "none.jsonl") == []
