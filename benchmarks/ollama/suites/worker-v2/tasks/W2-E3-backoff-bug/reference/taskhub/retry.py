"""Delay before a task is retried."""

from __future__ import annotations


def backoff(attempt: int, base: float = 1.0, factor: float = 2.0, cap: float = 60.0) -> float:
    """Seconds to wait before retry number ``attempt`` (1 = first retry).

    The first retry waits ``base`` seconds, every further one ``factor`` times longer, never
    longer than ``cap``.
    """
    if attempt < 1:
        raise ValueError("attempt starts at 1")
    delay = base
    for _ in range(attempt - 1):
        delay *= factor
        if delay >= cap:
            return cap
    return min(delay, cap)
