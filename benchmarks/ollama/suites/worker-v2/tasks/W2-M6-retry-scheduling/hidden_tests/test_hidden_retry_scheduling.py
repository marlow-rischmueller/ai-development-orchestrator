import pytest

from taskhub.models import InvalidTransition, Status, Task
from taskhub.scheduler import claim_next, fail, next_ready
from taskhub.store import Conflict, Store

NOW = 1_000_000.0


@pytest.fixture
def store(tmp_path):
    s = Store(tmp_path / "t.db")
    s.add(Task("a", "A", priority=1))
    s.add(Task("b", "B", priority=2))
    return s


def test_a_failed_task_is_retried_after_the_backoff(store):
    assert claim_next(store, now=NOW).id == "a"
    task = fail(store, "a", "boom", now=NOW, retry_limit=3)
    assert task.status is Status.QUEUED and task.last_error == "boom" and task.attempts == 1
    assert next_ready(store, now=NOW + 0.5).id == "b"  # a waits 1 s (first retry)
    assert next_ready(store, now=NOW + 1.0).id == "a"


def test_each_retry_waits_longer(store):
    claim_next(store, now=NOW)
    fail(store, "a", "1", now=NOW, retry_limit=3)
    assert claim_next(store, now=NOW + 1).id == "a"
    fail(store, "a", "2", now=NOW + 1, retry_limit=3)
    assert next_ready(store, now=NOW + 2.5).id == "b"  # second retry waits 2 s
    assert next_ready(store, now=NOW + 3.0).id == "a"


def test_no_retry_once_the_limit_is_used_up(store):
    claim_next(store, now=NOW)
    assert fail(store, "a", "x", now=NOW, retry_limit=0).status is Status.FAILED
    assert next_ready(store, now=NOW + 10_000).id == "b"


def test_the_limit_counts_retries_not_starts(store):
    for n in range(3):
        assert claim_next(store, now=NOW + 100 * n).id == "a"
        assert fail(store, "a", "x", now=NOW + 100 * n, retry_limit=2).status is Status.QUEUED \
            or n == 2
    assert store.get("a").status is Status.FAILED and store.get("a").attempts == 3


def test_only_running_tasks_can_fail(store):
    with pytest.raises(Exception):  # noqa: B017 - any error, but nothing may change
        fail(store, "a", "x", now=NOW, retry_limit=3)
    assert store.get("a").status is Status.QUEUED


def set_clock(monkeypatch, value):
    import time as time_module

    import taskhub.scheduler as scheduler

    monkeypatch.setattr(time_module, "time", lambda: value)
    if callable(getattr(scheduler, "time", None)):  # tolerated: from time import time
        monkeypatch.setattr(scheduler, "time", lambda: value)


def test_without_now_the_current_time_is_used(store, monkeypatch):
    claim_next(store, now=NOW)
    fail(store, "a", "x", now=NOW, retry_limit=3)
    set_clock(monkeypatch, NOW + 0.1)
    assert next_ready(store).id == "b"
    set_clock(monkeypatch, NOW + 5)
    assert next_ready(store).id == "a"


def test_the_delay_survives_reopening_and_is_logged(store):
    claim_next(store, now=NOW)
    fail(store, "a", "x", now=NOW, retry_limit=3)
    reopened = Store(store.path)
    assert next_ready(reopened, now=NOW + 0.5).id == "b"
    kinds = [e["kind"] for e in reopened.events("a")]
    assert kinds[-2:] == ["status:failed", "status:queued"]
