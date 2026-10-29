"""Checks of the dependency graph."""

from __future__ import annotations

from minitask.models import Task


def unknown_dependencies(tasks: list[Task]) -> dict[str, list[str]]:
    known = {t.id for t in tasks}
    result = {}
    for task in tasks:
        missing = [dep for dep in task.depends_on if dep not in known]
        if missing:
            result[task.id] = missing
    return result


def find_cycle(tasks: list[Task]) -> list[str] | None:
    """One dependency cycle as ids (first == last), or None; iterative depth-first search."""
    edges = {t.id: [d for d in t.depends_on] for t in tasks}
    state: dict[str, int] = {}  # 1 = on the current path, 2 = finished
    for start in edges:
        if state.get(start):
            continue
        path = [start]
        state[start] = 1
        stack = [iter(edges[start])]
        while stack:
            dep = next(stack[-1], None)
            if dep is None:
                state[path.pop()] = 2
                stack.pop()
                continue
            if dep not in edges:
                continue
            if state.get(dep) == 1:
                return [*path[path.index(dep) :], dep]
            if not state.get(dep):
                state[dep] = 1
                path.append(dep)
                stack.append(iter(edges[dep]))
    return None
