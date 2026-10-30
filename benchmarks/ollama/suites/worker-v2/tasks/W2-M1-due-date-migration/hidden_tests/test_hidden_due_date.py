import sqlite3

import pytest

from taskhub.api import create_task, get_task
from taskhub.models import Task
from taskhub.store import Store

V1_SCHEMA = """
CREATE TABLE IF NOT EXISTS tasks (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    priority INTEGER NOT NULL,
    status TEXT NOT NULL,
    depends_on TEXT NOT NULL,
    attempts INTEGER NOT NULL DEFAULT 0,
    last_error TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    task_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    detail TEXT NOT NULL DEFAULT ''
);
"""


def make_v1(path):
    conn = sqlite3.connect(path)
    conn.executescript(V1_SCHEMA)
    conn.execute(
        "INSERT INTO tasks (id, title, priority, status, depends_on, attempts, last_error) "
        "VALUES ('a', 'Alpha', 3, 'done', '[\"b\"]', 2, 'boom')"
    )
    conn.execute("INSERT INTO events (task_id, kind, detail) VALUES ('a', 'created', '')")
    conn.execute("PRAGMA user_version = 1")
    conn.commit()
    conn.close()


def version(path):
    conn = sqlite3.connect(path)
    try:
        return conn.execute("PRAGMA user_version").fetchone()[0]
    finally:
        conn.close()


def test_a_version_1_database_is_migrated_without_data_loss(tmp_path):
    path = tmp_path / "old.db"
    make_v1(path)
    store = Store(path)
    task = store.get("a")
    assert (task.title, task.priority, task.attempts, task.last_error) == ("Alpha", 3, 2, "boom")
    assert task.depends_on == ["b"] and task.due_at is None
    assert [e["kind"] for e in store.events("a")] == ["created"]
    assert version(path) == 2


def test_opening_twice_is_harmless(tmp_path):
    path = tmp_path / "old.db"
    make_v1(path)
    Store(path)
    Store(path)
    conn = sqlite3.connect(path)
    columns = [row[1] for row in conn.execute("PRAGMA table_info(tasks)")]
    conn.close()
    assert columns.count("due_at") == 1 and version(path) == 2


def test_a_new_database_starts_at_version_2(tmp_path):
    store = Store(tmp_path / "new.db")
    store.add(Task("b", "B", due_at="2026-11-01"))
    assert Store(tmp_path / "new.db").get("b").due_at == "2026-11-01"
    assert version(tmp_path / "new.db") == 2


def test_a_newer_database_is_refused_and_left_alone(tmp_path):
    path = tmp_path / "future.db"
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE tasks (id TEXT PRIMARY KEY)")
    conn.execute("PRAGMA user_version = 3")
    conn.commit()
    conn.close()
    with pytest.raises(Exception):  # noqa: B017 - any clear error
        Store(path)
    assert version(path) == 3


def test_the_api_accepts_and_returns_due_dates(tmp_path):
    store = Store(tmp_path / "t.db")
    code, body = create_task(store, {"id": "t1", "title": "T", "due_at": "2026-12-24"})
    assert code == 201 and body["due_at"] == "2026-12-24"
    assert get_task(store, "t1")[1]["due_at"] == "2026-12-24"
    code, body = create_task(store, {"id": "t2", "title": "T"})
    assert code == 201 and body["due_at"] is None


@pytest.mark.parametrize("value", ["2026-02-30", "2026-1-5", "tomorrow", 20261101, "2026-12-24T10:00"])
def test_invalid_due_dates_are_refused(tmp_path, value):
    store = Store(tmp_path / "t.db")
    code, body = create_task(store, {"id": "t1", "title": "T", "due_at": value})
    assert code == 400 and body["error"]
    assert store.all() == []
