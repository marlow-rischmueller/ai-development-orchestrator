"""Which task runs next, and what happens when a task fails."""

from __future__ import annotations

import time
from collections.abc import Callable

from taskhub.models import Status, Task
from taskhub.retry import backoff
from taskhub.store import Store


def ready(tasks: list[Task], blocked_until: dict[str, float] | None = None, now: float = 0.0) -> list[Task]:
    """Queued tasks whose dependencies are all done and whose retry delay has passed."""
    status = {t.id: t.status for t in tasks}
    waiting = blocked_until or {}
    found = [
        t
        for t in tasks
        if t.status is Status.QUEUED
        and all(status.get(d) is Status.DONE for d in t.depends_on)
        and waiting.get(t.id, float("-inf")) <= now
    ]
    return sorted(found, key=lambda t: (t.priority, t.id))


def next_ready(store: Store, now: float | None = None) -> Task | None:
    current = time.time() if now is None else now
    candidates = ready(store.all(), store.not_before(), current)
    return candidates[0] if candidates else None


def claim_next(store: Store, now: float | None = None) -> Task | None:
    """Start the next ready task and return it (None if nothing is ready)."""
    task = next_ready(store, now)
    if task is None:
        return None
    return store.transition(task.id, Status.QUEUED, Status.RUNNING)


def fail(
    store: Store,
    task_id: str,
    error: str,
    *,
    now: float,
    retry_limit: int,
    delay: Callable[[int], float] = backoff,
) -> Task:
    """Record the failure of a RUNNING task; re-queue it with a delay while retries are left."""
    failed = store.transition(task_id, Status.RUNNING, Status.FAILED, error=error)
    if failed.attempts > retry_limit:
        return failed
    return store.requeue_later(task_id, now + delay(failed.attempts))
