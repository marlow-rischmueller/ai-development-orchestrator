"""Task model and the allowed status transitions."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum


class Status(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"
    CANCELLED = "cancelled"


TRANSITIONS: dict[Status, set[Status]] = {
    Status.QUEUED: {Status.RUNNING, Status.CANCELLED},
    Status.RUNNING: {Status.DONE, Status.FAILED, Status.QUEUED},
    Status.FAILED: {Status.QUEUED},
    Status.DONE: set(),
    Status.CANCELLED: set(),
}


class InvalidTransition(ValueError):
    """The requested status change is not allowed."""


@dataclass
class Task:
    id: str
    title: str
    priority: int = 100
    status: Status = Status.QUEUED
    depends_on: list[str] = field(default_factory=list)
    attempts: int = 0
    last_error: str = ""
    due_at: str | None = None  # ISO date YYYY-MM-DD


def check_transition(old: Status, new: Status) -> None:
    if new not in TRANSITIONS[old]:
        raise InvalidTransition(f"{old} -> {new} is not allowed")
