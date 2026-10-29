import json
import os
from pathlib import Path

import pytest

from minitask.models import Status, Task
from minitask.persist import CorruptStateError, load, save
from minitask.store import Store


def _store() -> Store:
    store = Store()
    store.add(Task("a", "Erste Aufgabe", status=Status.DONE, attempts=1, priority=5))
    store.add(Task("b", "Zweite, mit Komma", depends_on=["a"], attempts=2))
    store.add(Task("c", "Läuft", status=Status.RUNNING, attempts=3, priority=7))
    return store


def test_round_trip_and_running_tasks_are_requeued(tmp_path: Path) -> None:
    path = tmp_path / "state.json"
    save(_store(), path)
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["version"] == 1 and len(data["tasks"]) == 3
    loaded = load(path)
    tasks = {t.id: t for t in loaded.all()}
    assert [t.id for t in loaded.all()] == [t.id for t in _store().all()]
    assert tasks["a"].status is Status.DONE and tasks["a"].priority == 5
    assert tasks["b"].depends_on == ["a"] and tasks["b"].title == "Zweite, mit Komma"
    assert tasks["c"].status is Status.QUEUED and tasks["c"].attempts == 3


def test_missing_file_is_an_empty_store(tmp_path: Path) -> None:
    assert load(tmp_path / "none.json").all() == []


def test_a_failed_replace_keeps_the_old_file_and_leaves_no_temp_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "state.json"
    path.write_text("old content", encoding="utf-8")

    def broken_replace(src: object, dst: object) -> None:
        raise OSError("simulated crash")

    monkeypatch.setattr(os, "replace", broken_replace)
    with pytest.raises(OSError, match="simulated crash"):
        save(_store(), path)
    assert path.read_text(encoding="utf-8") == "old content"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["state.json"]


def test_a_failure_while_writing_keeps_the_old_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "state.json"
    save(_store(), path)
    before = path.read_bytes()

    def broken(*args: object, **kwargs: object) -> None:
        raise ValueError("simulated serialization failure")

    monkeypatch.setattr(json, "dumps", broken)
    monkeypatch.setattr(json, "dump", broken)
    with pytest.raises(ValueError, match="simulated"):
        save(_store(), path)
    assert path.read_bytes() == before
    assert sorted(p.name for p in tmp_path.iterdir()) == ["state.json"]


@pytest.mark.parametrize(
    "content",
    [
        "{",
        "[]",
        '{"version": 2, "tasks": []}',
        '{"version": 1}',
        '{"version": 1, "tasks": {}}',
        '{"version": 1, "tasks": ""}',
        '{"version": 1, "tasks": ["a"]}',
        '{"version": 1, "tasks": [{"id": "a"}]}',
        '{"version": 1, "tasks": [{"id": "a", "title": "A", "status": "weird", '
        '"depends_on": [], "attempts": 0, "priority": 1}]}',
    ],
)
def test_corrupt_files_are_reported_and_untouched(tmp_path: Path, content: str) -> None:
    path = tmp_path / "state.json"
    path.write_text(content, encoding="utf-8")
    with pytest.raises(CorruptStateError) as info:
        load(path)
    assert str(path) in str(info.value)
    assert path.read_text(encoding="utf-8") == content
