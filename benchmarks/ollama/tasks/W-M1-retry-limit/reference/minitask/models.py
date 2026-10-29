"""Task records."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class Status(str, Enum):
    QUEUED = "queued"
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"


@dataclass
class Task:
    id: str
    title: str
    status: Status = Status.QUEUED
    depends_on: list[str] = field(default_factory=list)
    attempts: int = 0
    priority: int = 100
    last_error: str | None = None
