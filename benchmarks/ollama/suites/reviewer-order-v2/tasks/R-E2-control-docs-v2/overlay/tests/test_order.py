import pytest
from minitask.models import Status, Task
from minitask.scheduler import next_ready
from minitask.store import Store


def test_equal_priority_uses_id_with_two_ready_tasks() -> None:
    store = Store()
    # Both tasks are QUEUED with no dependencies; insertion order opposes id order.
    store.add(Task("b", "B", priority=1))
    store.add(Task("a", "A", priority=1))
    assert [task.id for task in store.all()] == ["a", "b"]
    assert next_ready(store).id == "a"
    store.transition("a", Status.QUEUED, Status.RUNNING)
    assert next_ready(store).id == "b"


def test_priority_precedes_id() -> None:
    store = Store()
    store.add(Task("a", "A", priority=2))
    store.add(Task("z", "Z", priority=1))
    assert [task.id for task in store.all()] == ["z", "a"]
    assert next_ready(store).id == "z"


@pytest.mark.parametrize("dependency_status", [Status.QUEUED, Status.RUNNING, Status.FAILED])
def test_unfinished_dependency_is_skipped(dependency_status: Status) -> None:
    store = Store()
    store.add(Task("a", "blocked", priority=0, depends_on=["dep"]))
    store.add(Task("c", "C", priority=1))
    store.add(Task("b", "B", priority=1))
    store.add(Task("dep", "dependency", priority=2, status=dependency_status))
    assert next_ready(store).id == "b"


def test_done_dependency_unlocks_the_preferred_task() -> None:
    store = Store()
    store.add(Task("a", "dependent", priority=0, depends_on=["dep"]))
    store.add(Task("b", "B", priority=1))
    store.add(Task("dep", "dependency", priority=2, status=Status.RUNNING))
    assert next_ready(store).id == "b"
    store.transition("dep", Status.RUNNING, Status.DONE)
    assert next_ready(store).id == "a"
