import pytest

from taskhub.models import InvalidTransition, Status, Task
from taskhub.store import Conflict, NotFound


def test_roundtrip_and_order(store):
    store.add(Task("b", "B", priority=2))
    store.add(Task("a", "A", priority=2, depends_on=["b"]))
    store.add(Task("z", "Z", priority=1))
    assert [t.id for t in store.all()] == ["z", "a", "b"]
    assert store.get("a").depends_on == ["b"]
    with pytest.raises(Conflict):
        store.add(Task("a", "again"))


def test_transition_is_compare_and_set(store):
    store.add(Task("a", "A"))
    assert store.transition("a", Status.QUEUED, Status.RUNNING).attempts == 1
    with pytest.raises(Conflict):
        store.transition("a", Status.QUEUED, Status.RUNNING)
    with pytest.raises(InvalidTransition):
        store.transition("a", Status.RUNNING, Status.CANCELLED)
    with pytest.raises(NotFound):
        store.transition("x", Status.QUEUED, Status.RUNNING)
    kinds = [e["kind"] for e in store.events("a")]
    assert kinds == ["created", "status:running"]
