# minitask

A tiny in-memory task queue: tasks with dependencies, compare-and-set status changes, a
scheduler that runs one ready task at a time, workspace path helpers and small text helpers.

Synthetic fixture of the AIDO local-model benchmark. It contains no real user or project data.

Run the tests with `python -m pytest -q`.

| Module | Purpose |
|---|---|
| `minitask/models.py` | `Task`, `Status` |
| `minitask/store.py` | `Store`: add, get, list, `transition` (compare-and-set) |
| `minitask/scheduler.py` | `next_ready`, `run_once` |
| `minitask/paths.py` | `safe_join` (stay inside a workspace) |
| `minitask/textutil.py` | `parse_duration`, `slugify` |
