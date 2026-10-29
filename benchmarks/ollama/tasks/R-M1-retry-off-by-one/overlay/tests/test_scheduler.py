from minitask.models import Status, Task
from minitask.scheduler import next_ready, run_once
from minitask.store import Store


def test_dependencies_must_be_done_first() -> None:
    store = Store()
    store.add(Task("a", "A", priority=2))
    store.add(Task("b", "B", priority=1, depends_on=["a"]))
    assert next_ready(store).id == "a"
    run_once(store, lambda task: True)
    assert store.get("a").status is Status.DONE
    assert next_ready(store).id == "b"


def test_failed_task_is_recorded() -> None:
    store = Store()
    store.add(Task("a", "A"))
    run_once(store, lambda task: False)
    task = run_once(store, lambda task: False)
    assert task is not None
    assert task.status is Status.FAILED and task.attempts == 2
    assert run_once(store, lambda task: True) is None


def test_failed_attempts_are_retried() -> None:
    store = Store()
    store.add(Task("a", "A"))
    for _ in range(3):
        run_once(store, lambda task: False, max_attempts=3)
    assert store.get("a").status is Status.QUEUED
    task = run_once(store, lambda task: False, max_attempts=3)
    assert task.status is Status.FAILED and task.attempts == 4
