import pytest

from taskhub.api import create_task, list_tasks
from taskhub.store import Store


@pytest.fixture
def store(tmp_path):
    s = Store(tmp_path / "t.db")
    for n in range(1, 6):
        create_task(s, {"id": f"t{n}", "title": f"Task {n}", "priority": n})
    return s


def ids(body):
    return [t["id"] for t in body["tasks"]]


def test_the_first_page_starts_with_the_first_task(store):
    code, body = list_tasks(store)
    assert code == 200 and ids(body) == ["t1", "t2", "t3", "t4", "t5"]
    assert body["total"] == 5


def test_limit_and_offset_select_exact_pages(store):
    assert ids(list_tasks(store, limit=2)[1]) == ["t1", "t2"]
    assert ids(list_tasks(store, limit=2, offset=2)[1]) == ["t3", "t4"]
    assert ids(list_tasks(store, limit=2, offset=4)[1]) == ["t5"]
    code, body = list_tasks(store, limit=2, offset=10)
    assert code == 200 and body["tasks"] == [] and body["total"] == 5


def test_status_filter_and_paging_together(store):
    from taskhub.models import Status

    store.transition("t2", Status.QUEUED, Status.RUNNING)
    store.transition("t4", Status.QUEUED, Status.RUNNING)
    code, body = list_tasks(store, status="queued", limit=1, offset=1)
    assert code == 200 and ids(body) == ["t3"] and body["total"] == 3


@pytest.mark.parametrize(
    "kwargs", [{"limit": 0}, {"limit": 101}, {"limit": -1}, {"limit": True},
               {"limit": "5"}, {"offset": -1}, {"offset": 1.5}]
)
def test_invalid_paging_is_a_client_error(store, kwargs):
    code, body = list_tasks(store, **kwargs)
    assert code == 400 and body["error"]


def test_limits_at_the_boundaries_are_valid(store):
    assert list_tasks(store, limit=1)[0] == 200
    assert list_tasks(store, limit=100)[0] == 200
