import pytest

from taskhub.api import create_task, get_task
from taskhub.store import Store


@pytest.fixture
def store(tmp_path):
    s = Store(tmp_path / "t.db")
    assert create_task(s, {"id": "base", "title": "Base"})[0] == 201
    return s


def test_get_existing_task(store):
    code, body = get_task(store, "base")
    assert code == 200 and body["id"] == "base"


def test_unknown_task_is_404(store):
    code, body = get_task(store, "missing")
    assert code == 404 and body["error"]


@pytest.mark.parametrize("task_id", ["Bad Id", "", "../x", "a" * 41, None, 5])
def test_malformed_ids_are_400(store, task_id):
    code, body = get_task(store, task_id)
    assert code == 400 and body["error"]


@pytest.mark.parametrize("payload", [None, [], "id=x", 5])
def test_payload_must_be_an_object(store, payload):
    code, body = create_task(store, payload)
    assert code == 400 and body["error"]


def test_title_length_is_limited(store):
    assert create_task(store, {"id": "long", "title": "x" * 201})[0] == 400
    assert create_task(store, {"id": "max", "title": "x" * 200})[0] == 201
    assert create_task(store, {"id": "spaces", "title": "  " + "x" * 200 + "  "})[0] == 201


def test_duplicate_and_self_dependencies_are_refused(store):
    assert create_task(store, {"id": "d", "title": "D", "depends_on": ["base", "base"]})[0] == 400
    assert create_task(store, {"id": "s", "title": "S", "depends_on": ["s"]})[0] == 400
    assert create_task(store, {"id": "ok", "title": "OK", "depends_on": ["base"]})[0] == 201


def test_nothing_is_stored_after_an_error(store):
    create_task(store, {"id": "x", "title": "x" * 300})
    assert get_task(store, "x")[0] == 404
