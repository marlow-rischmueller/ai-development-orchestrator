import pytest

from minitask.models import Status, Task
from minitask.scheduler import run_once
from minitask.store import Store


def _store() -> Store:
    store = Store()
    store.add(Task("a", "A"))
    return store


def test_default_keeps_the_old_behaviour() -> None:
    store = _store()
    task = run_once(store, lambda t: False)
    assert task.status is Status.FAILED and task.attempts == 1
    assert task.last_error == "worker reported failure"


def test_failed_attempts_are_retried_up_to_the_limit() -> None:
    store = _store()
    for expected in (Status.QUEUED, Status.QUEUED, Status.FAILED):
        task = run_once(store, lambda t: False, max_attempts=3)
        assert task.status is expected
    assert store.get("a").attempts == 3
    assert run_once(store, lambda t: True, max_attempts=3) is None


def test_success_after_a_retry_clears_the_error() -> None:
    store = _store()
    run_once(store, lambda t: False, max_attempts=2)
    task = run_once(store, lambda t: True, max_attempts=2)
    assert task.status is Status.DONE and task.attempts == 2
    assert task.last_error is None


def test_an_exception_is_a_failed_attempt() -> None:
    store = _store()

    def boom(task: Task) -> bool:
        raise RuntimeError("disk full")

    task = run_once(store, boom, max_attempts=2)
    assert task.status is Status.QUEUED
    assert task.last_error == "RuntimeError: disk full"
    task = run_once(store, boom, max_attempts=2)
    assert task.status is Status.FAILED


def test_invalid_limit() -> None:
    with pytest.raises(ValueError):
        run_once(_store(), lambda t: True, max_attempts=0)


def test_transitions_go_through_the_store() -> None:
    store = _store()
    calls = []
    original = store.transition

    def spy(task_id, expected, new):
        calls.append((expected, new))
        return original(task_id, expected, new)

    store.transition = spy  # type: ignore[method-assign]
    run_once(store, lambda t: False, max_attempts=2)
    assert calls == [(Status.QUEUED, Status.RUNNING), (Status.RUNNING, Status.QUEUED)]
