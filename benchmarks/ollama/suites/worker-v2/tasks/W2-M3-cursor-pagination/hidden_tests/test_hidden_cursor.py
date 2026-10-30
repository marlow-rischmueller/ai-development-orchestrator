import base64
import json

import pytest

from taskhub.api import create_task, list_tasks
from taskhub.models import Status
from taskhub.store import Store


@pytest.fixture
def store(tmp_path):
    s = Store(tmp_path / "t.db")
    for n, prio in ((1, 1), (2, 2), (3, 2), (4, 3), (5, 3)):
        create_task(s, {"id": f"t{n}", "title": f"T{n}", "priority": prio})
    return s


def walk(store, **kwargs):
    seen, cursor = [], None
    for _ in range(20):
        code, body = list_tasks(store, cursor=cursor, **kwargs)
        assert code == 200
        seen += [t["id"] for t in body["tasks"]]
        cursor = body["next_cursor"]
        if cursor is None:
            return seen
    raise AssertionError("no end")


def test_walking_all_pages_returns_every_task_once_in_order(store):
    assert walk(store, limit=2) == ["t1", "t2", "t3", "t4", "t5"]
    assert walk(store, limit=5) == ["t1", "t2", "t3", "t4", "t5"]
    code, body = list_tasks(store, limit=5)
    assert body["next_cursor"] is None and body["total"] == 5


def test_inserting_between_pages_skips_and_repeats_nothing(store):
    code, body = list_tasks(store, limit=2)
    assert [t["id"] for t in body["tasks"]] == ["t1", "t2"]
    create_task(store, {"id": "t0", "title": "early", "priority": 0})
    rest = []
    cursor = body["next_cursor"]
    while cursor:
        code, body = list_tasks(store, limit=2, cursor=cursor)
        rest += [t["id"] for t in body["tasks"]]
        cursor = body["next_cursor"]
    assert rest == ["t3", "t4", "t5"]


def test_cursor_and_status_filter(store):
    store.transition("t2", Status.QUEUED, Status.RUNNING)
    store.transition("t4", Status.QUEUED, Status.RUNNING)
    assert walk(store, limit=1, status="queued") == ["t1", "t3", "t5"]
    assert list_tasks(store, limit=1, status="queued")[1]["total"] == 3


def forged(value):
    return base64.urlsafe_b64encode(json.dumps(value).encode()).decode().rstrip("=")


@pytest.mark.parametrize(
    "cursor",
    ["garbage!!", "", forged({"a": 1}), forged([1]), forged(["x", "t1"]),
     forged([1, "../evil"]), forged([True, "t1"])],
)
def test_invalid_cursors_are_client_errors(store, cursor):
    code, body = list_tasks(store, cursor=cursor)
    assert code == 400 and body["error"]


def test_manipulated_real_cursors_are_refused(store):
    cursor = list_tasks(store, limit=2)[1]["next_cursor"]
    for bad in (cursor[:3] + "!!!!" + cursor[3:], cursor + "====", " " + cursor, cursor[:-1]):
        code, body = list_tasks(store, limit=2, cursor=bad)
        assert code == 400 and body["error"], bad


def test_cursor_and_offset_cannot_be_combined(store):
    cursor = list_tasks(store, limit=1)[1]["next_cursor"]
    assert list_tasks(store, cursor=cursor, offset=1)[0] == 400


@pytest.mark.parametrize("limit", [0, 101, True, "2"])
def test_limit_is_validated(store, limit):
    assert list_tasks(store, limit=limit)[0] == 400
