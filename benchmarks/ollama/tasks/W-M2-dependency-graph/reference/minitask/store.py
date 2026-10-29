"""In-memory task store with compare-and-set status changes."""

from __future__ import annotations

import threading

from minitask.graph import find_cycle, unknown_dependencies
from minitask.models import Status, Task


class ConflictError(Exception):
    """The task was not in the expected status."""


ALLOWED = {
    Status.QUEUED: {Status.RUNNING},
    Status.RUNNING: {Status.DONE, Status.FAILED, Status.QUEUED},
    Status.FAILED: {Status.QUEUED},
    Status.DONE: set(),
}


class Store:
    def __init__(self) -> None:
        self._tasks: dict[str, Task] = {}
        self._lock = threading.Lock()

    def add(self, task: Task) -> None:
        with self._lock:
            if task.id in self._tasks:
                raise ValueError(f"duplicate task id {task.id}")
            self._tasks[task.id] = task

    def get(self, task_id: str) -> Task:
        return self._tasks[task_id]

    def all(self) -> list[Task]:
        """All tasks, highest priority (lowest number) first, then by id."""
        return sorted(self._tasks.values(), key=lambda t: (t.priority, t.id))

    def validate(self) -> None:
        """Raise ValueError for unknown dependencies or a dependency cycle."""
        tasks = self.all()
        unknown = unknown_dependencies(tasks)
        if unknown:
            details = ", ".join(f"{t} -> {', '.join(deps)}" for t, deps in unknown.items())
            raise ValueError(f"unknown dependency: {details}")
        cycle = find_cycle(tasks)
        if cycle:
            raise ValueError("cycle: " + " -> ".join(cycle))

    def transition(self, task_id: str, expected: Status, new: Status) -> Task:
        """Change the status only if it is still ``expected``; raise ConflictError otherwise."""
        with self._lock:
            task = self._tasks[task_id]
            if task.status is not expected:
                raise ConflictError(f"{task_id} is {task.status.value}, expected {expected.value}")
            if new not in ALLOWED[expected]:
                raise ValueError(f"{expected.value} -> {new.value} is not allowed")
            task.status = new
            return task
