"""Pick and run ready tasks, one at a time."""

from __future__ import annotations

from collections.abc import Callable

from minitask.models import Status, Task
from minitask.store import Store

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


def run_once(store: Store, worker: Worker, max_attempts: int = 1) -> Task | None:
    """Run the next ready task; return it, or None if nothing is ready.

    ``max_attempts`` is the total number of attempts a task gets before it is FAILED.
    """
    task = next_ready(store)
    if task is None:
        return None
    store.transition(task.id, Status.QUEUED, Status.RUNNING)
    task.attempts += 1
    ok = worker(task)
    if ok:
        store.transition(task.id, Status.RUNNING, Status.DONE)
    elif task.attempts <= max_attempts:
        store.transition(task.id, Status.RUNNING, Status.QUEUED)
    else:
        store.transition(task.id, Status.RUNNING, Status.FAILED)
    return task
