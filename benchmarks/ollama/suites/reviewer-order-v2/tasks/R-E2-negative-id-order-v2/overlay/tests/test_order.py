from minitask.models import Status, Task
from minitask.scheduler import next_ready
from minitask.store import Store


def test_equal_priority_uses_the_id_and_skips_unfinished_dependencies() -> None:
    store = Store()
    store.add(Task("b", "B", priority=1))
    store.add(Task("a", "A", priority=1, depends_on=["c"]))
    store.add(Task("c", "C", priority=2))
    assert next_ready(store).id == "b"
    store.transition("b", Status.QUEUED, Status.RUNNING)
    assert next_ready(store).id == "c"
