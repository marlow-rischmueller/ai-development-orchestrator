import pytest

from taskhub.api import create_task, get_task, list_tasks
from taskhub.models import Task
from taskhub.store import Store


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path / "t.db")


def test_tags_are_normalized_stored_and_returned(store):
    code, body = create_task(store, {"id": "t1", "title": "T", "tags": [" Bug", "bug", "UI"]})
    assert code == 201 and body["tags"] == ["bug", "ui"]
    assert get_task(store, "t1")[1]["tags"] == ["bug", "ui"]
    assert create_task(store, {"id": "t2", "title": "T"})[1]["tags"] == []


def test_tags_survive_reopening_the_database(tmp_path):
    first = Store(tmp_path / "t.db")
    create_task(first, {"id": "t1", "title": "T", "tags": ["db"]})
    assert Store(tmp_path / "t.db").get("t1").tags == ["db"]


@pytest.mark.parametrize(
    "tags",
    [["two words"], ["x" * 21], [""], ["  "], [5], "bug", [f"t{n}" for n in range(11)],
     ["ok", "Ümlaut"]],
)
def test_invalid_tags_are_refused_and_nothing_is_stored(store, tags):
    code, body = create_task(store, {"id": "t1", "title": "T", "tags": tags})
    assert code == 400 and body["error"]
    assert store.all() == []


def test_ten_tags_are_allowed(store):
    tags = [f"t{n}" for n in range(10)]
    assert create_task(store, {"id": "t1", "title": "T", "tags": tags})[0] == 201


def test_listing_filters_by_tag(store):
    create_task(store, {"id": "a", "title": "A", "tags": ["bug"]})
    create_task(store, {"id": "b", "title": "B", "tags": ["ui"]})
    create_task(store, {"id": "c", "title": "C", "tags": ["bug", "ui"]})
    code, body = list_tasks(store, tag="bug")
    assert code == 200 and [t["id"] for t in body["tasks"]] == ["a", "c"]
    assert body["total"] == 2
    assert list_tasks(store, tag="none")[1]["tasks"] == []


def test_deleting_a_task_removes_its_tags(store):
    create_task(store, {"id": "a", "title": "A", "tags": ["bug"]})
    store.delete("a")
    store.add(Task("a", "again"))
    assert store.get("a").tags == []
