import pytest

from minitask.models import Status, Task
from minitask.scheduler import next_ready
from minitask.store import ConflictError, Store


def test_a_queued_task_can_be_cancelled_and_never_runs() -> None:
    store = Store()
    store.add(Task("a", "A"))
    store.cancel("a")
    assert store.get("a").status is Status.CANCELLED
    assert next_ready(store) is None


def test_a_done_task_cannot_be_cancelled() -> None:
    store = Store()
    store.add(Task("a", "A", status=Status.DONE))
    with pytest.raises(ConflictError):
        store.cancel("a")
