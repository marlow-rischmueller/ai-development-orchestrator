# TASK-001 — Foundation and diagnostics

## Scope
1. Implement installable Python 3.13 package with Typer CLI (`aido --help`, `aido doctor`).
2. `doctor` checks Python version, Git, Claude and Codex executables using `shutil.which`; prints paths and versions when safely obtainable; graceful handling of absent executables and timeouts.
3. Add configuration loader with platform-independent paths and safe defaults (loopback host, port 8000, no real calls).
4. Add pytest tests that mock executable discovery and subprocess calls. Add Ruff configuration.
5. Update README with macOS and Windows setup and usage.

## Acceptance
- `python -m pip install -e '.[dev]'` succeeds.
- `aido --help`, `aido doctor` work.
- `pytest` and `ruff check .` pass.
- No Claude/Codex inference calls; no project files changed outside AIDO.

## Exclusions
No dashboard, DB, task execution, network access, or real agents.
