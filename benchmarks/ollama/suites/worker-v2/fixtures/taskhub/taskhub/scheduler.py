"""Which task runs next."""

from __future__ import annotations

from taskhub.models import Status, Task
from taskhub.store import Store


def ready(tasks: list[Task]) -> list[Task]:
    """Queued tasks whose dependencies are all done, by priority, then id."""
    status = {t.id: t.status for t in tasks}
    found = [
        t
        for t in tasks
        if t.status is Status.QUEUED and all(status.get(d) is Status.DONE for d in t.depends_on)
    ]
    return sorted(found, key=lambda t: (t.priority, t.id))


def next_ready(store: Store) -> Task | None:
    candidates = ready(store.all())
    return candidates[0] if candidates else None


def claim_next(store: Store) -> Task | None:
    """Start the next ready task and return it (None if nothing is ready)."""
    task = next_ready(store)
    if task is None:
        return None
    return store.transition(task.id, Status.QUEUED, Status.RUNNING)
