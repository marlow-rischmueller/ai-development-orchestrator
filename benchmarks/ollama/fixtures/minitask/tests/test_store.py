import pytest

from minitask.models import Status, Task
from minitask.store import ConflictError, Store


def test_transition_is_compare_and_set() -> None:
    store = Store()
    store.add(Task("a", "A"))
    store.transition("a", Status.QUEUED, Status.RUNNING)
    with pytest.raises(ConflictError):
        store.transition("a", Status.QUEUED, Status.RUNNING)
    assert store.get("a").status is Status.RUNNING


def test_disallowed_transition_is_refused() -> None:
    store = Store()
    store.add(Task("a", "A"))
    with pytest.raises(ValueError, match="not allowed"):
        store.transition("a", Status.QUEUED, Status.DONE)


def test_duplicate_ids_are_refused_and_order_is_by_priority() -> None:
    store = Store()
    store.add(Task("b", "B", priority=1))
    store.add(Task("a", "A", priority=2))
    with pytest.raises(ValueError):
        store.add(Task("a", "again"))
    assert [t.id for t in store.all()] == ["b", "a"]
