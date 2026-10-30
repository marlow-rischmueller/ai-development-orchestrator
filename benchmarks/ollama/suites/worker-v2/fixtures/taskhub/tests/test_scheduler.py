from taskhub.models import Status, Task
from taskhub.scheduler import claim_next, next_ready


def test_dependencies_and_priority(store):
    store.add(Task("dep", "dependency", priority=5))
    store.add(Task("a", "A", priority=1, depends_on=["dep"]))
    store.add(Task("b", "B", priority=3))
    assert next_ready(store).id == "b"
    assert claim_next(store).status is Status.RUNNING
    assert claim_next(store).id == "dep"
    store.transition("dep", Status.RUNNING, Status.DONE)
    assert claim_next(store).id == "a"
    assert claim_next(store) is None
