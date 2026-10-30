import pytest

from taskhub.api import create_task, update_dependencies
from taskhub.models import Status
from taskhub.scheduler import next_ready
from taskhub.store import Store


@pytest.fixture
def store(tmp_path):
    s = Store(tmp_path / "t.db")
    for name in "abcd":
        create_task(s, {"id": name, "title": name.upper(), "priority": ord(name)})
    return s


def deps(store, task_id):
    return store.get(task_id).depends_on


def test_dependencies_can_be_replaced(store):
    code, body = update_dependencies(store, "a", ["b", "c"])
    assert code == 200 and body["depends_on"] == ["b", "c"]
    assert deps(store, "a") == ["b", "c"]
    assert next_ready(store).id == "b"  # a now waits
    assert update_dependencies(store, "a", [])[0] == 200 and deps(store, "a") == []


def test_direct_and_longer_cycles_are_refused_without_change(store):
    assert update_dependencies(store, "a", ["b"])[0] == 200
    code, body = update_dependencies(store, "b", ["a"])
    assert code == 409 and "cycle" in body["error"]
    assert update_dependencies(store, "b", ["c"])[0] == 200
    code, body = update_dependencies(store, "c", ["a"])  # c -> a -> b -> c
    assert code == 409 and "cycle" in body["error"]
    assert deps(store, "c") == []


def test_a_diamond_is_no_cycle(store):
    assert update_dependencies(store, "b", ["d"])[0] == 200
    assert update_dependencies(store, "c", ["d"])[0] == 200
    assert update_dependencies(store, "a", ["b", "c"])[0] == 200


def test_unknown_self_and_duplicate_dependencies(store):
    assert update_dependencies(store, "zz", ["a"])[0] == 404
    assert update_dependencies(store, "a", ["nope"])[0] == 400
    assert update_dependencies(store, "a", ["a"])[0] == 400
    assert update_dependencies(store, "a", ["b", "b"])[0] == 400
    assert update_dependencies(store, "a", "b")[0] == 400
    assert deps(store, "a") == []


def test_only_queued_tasks_can_change(store):
    store.transition("a", Status.QUEUED, Status.RUNNING)
    code, body = update_dependencies(store, "a", ["b"])
    assert code == 409 and body["error"]
    assert deps(store, "a") == []


def test_the_change_survives_reopening(tmp_path, store):
    update_dependencies(store, "a", ["b"])
    assert Store(store.path).get("a").depends_on == ["b"]
