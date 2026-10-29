import pytest

from minitask.models import Status, Task
from minitask.scheduler import run_once
from minitask.store import Store


def test_a_worker_exception_marks_the_task_failed_and_is_passed_on() -> None:
    store = Store()
    store.add(Task("a", "A"))

    def boom(task: Task) -> bool:
        raise RuntimeError("disk full")

    with pytest.raises(RuntimeError, match="disk full"):
        run_once(store, boom)
    task = store.get("a")
    assert task.status is Status.FAILED and task.attempts == 1


def test_keyboard_interrupt_does_not_leave_the_task_running() -> None:
    store = Store()
    store.add(Task("a", "A"))

    def interrupted(task: Task) -> bool:
        raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        run_once(store, interrupted)
    assert store.get("a").status is Status.FAILED
