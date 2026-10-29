"""Pick and run ready tasks, one at a time."""

from __future__ import annotations

from collections.abc import Callable

from minitask.models import Status, Task
from minitask.store import Store

Worker = Callable[[Task], bool]  # True = the task succeeded


def next_ready(store: Store) -> Task | None:
    """The first queued task whose dependencies are all done.

    Tasks are considered in the order of ``Store.all()``: lowest priority number first, then
    by id. A dependency counts only when it is DONE; unknown dependencies never do.
    """
    statuses = {t.id: t.status for t in store.all()}
    for task in store.all():
        if task.status is Status.QUEUED and all(
            statuses.get(dep) is Status.DONE for dep in task.depends_on
        ):
            return task
    return None


def run_once(store: Store, worker: Worker) -> Task | None:
    """Run the next ready task; return it, or None if nothing is ready."""
    task = next_ready(store)
    if task is None:
        return None
    store.transition(task.id, Status.QUEUED, Status.RUNNING)
    task.attempts += 1
    ok = worker(task)
    store.transition(task.id, Status.RUNNING, Status.DONE if ok else Status.FAILED)
    return task
