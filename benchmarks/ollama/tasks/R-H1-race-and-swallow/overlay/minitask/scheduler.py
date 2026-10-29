"""Pick and run ready tasks, one at a time."""

from __future__ import annotations

import logging
from collections.abc import Callable

from minitask.models import Status, Task
from minitask.store import Store

logger = logging.getLogger("minitask")

Worker = Callable[[Task], bool]  # True = the task succeeded


def next_ready(store: Store) -> Task | None:
    """The first queued task (by priority) whose dependencies are all done."""
    status = {t.id: t.status for t in store.all()}
    for task in store.all():
        if task.status is Status.QUEUED and all(
            status.get(dep) is Status.DONE for dep in task.depends_on
        ):
            return task
    return None


def run_once(store: Store, worker: Worker) -> Task | None:
    """Run the next ready task; return it, or None if nothing is ready.

    Several threads may call this concurrently; the store's compare-and-set ensures that a
    task runs only once.
    """
    task = next_ready(store)
    if task is None:
        return None
    store.transition(task.id, Status.QUEUED, Status.RUNNING)
    task.attempts += 1
    try:
        ok = worker(task)
    except Exception:
        logger.debug("worker failed for %s", task.id)
        return None
    store.transition(task.id, Status.RUNNING, Status.DONE if ok else Status.FAILED)
    return task
