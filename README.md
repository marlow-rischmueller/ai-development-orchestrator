# AIDO — AI Development Orchestrator

Local-first, cross-platform orchestration of Claude Code (implementation) and Codex CLI (review), using existing CLI sign-ins. No paid API integration is required.

## Status
Specification and implementation task pack. **No production orchestrator exists yet.** Start with TASK-001.

## Development environment
- Python 3.13 on macOS and Windows 11
- Git, Claude Code CLI, Codex CLI
- Python virtual environment (`.venv`)

```bash
python3.13 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[dev]'
pytest
```

On Windows PowerShell: `py -3.13 -m venv .venv`, `.venv\Scripts\Activate.ps1`, then the same pip/pytest commands.

## Documents
Read `docs/PRODUCT_REQUIREMENTS.md`, `docs/ARCHITECTURE.md`, `docs/SECURITY.md`, and `docs/DEVELOPMENT_PLAN.md`. Claude Code should follow `CLAUDE.md` and implement one task at a time.
