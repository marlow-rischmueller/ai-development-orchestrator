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


def claim_next(store: Store, *, max_running: int | None = None) -> Task | None:
    """Start the next ready task and return it (None if nothing is ready or the cap is full).

    Safe for concurrent callers: no task is started twice and at most ``max_running`` tasks
    run at the same time.
    """
    if max_running is not None and max_running < 1:
        raise ValueError("max_running must be at least 1")
    return store.claim(ready, max_running)
