# Architecture

## Components
- **CLI** (`aido doctor`, `aido serve`, later `aido run`): Typer.
- **API/UI**: FastAPI with simple server-rendered HTML/static JS for v0.x; bind loopback only.
- **Storage**: SQLite for local operational data; migration/versioning required. Do not Git-sync DB.
- **Project manifests**: `.aido/config.yaml` and `.aido/tasks.json` may be committed in each target project after user approval. Runtime state is local; export portable handoff snapshots separately.
- **Agent adapters**: Protocol/interface with `MockAgent`, `ClaudeAgent`, `CodexAgent`. CLI executable resolved with `shutil.which`, including Windows wrappers. Use subprocess argument arrays, timeouts, captured output, cancellation and explicit cwd.
- **Runner**: finite-state machine: pending → running → testing → reviewing → completed; error → retry/blocked/paused. Each transition persisted.
- **Reports**: Markdown and JSON summaries; redact credentials and secrets.

## Agent integration contract
Use officially documented, non-interactive CLI options; verify installed version and command flags at implementation time. Never assume that interactive slash commands provide machine-readable APIs. Codex review should run in a read-only sandbox. Prefer structured JSON output when officially supported.

## Cross-machine operation
AIDO installation is cloned separately on each device. Each device maps project IDs to its local absolute paths. Source and approved portable task manifests travel via Git; SQLite/logs do not. Explicit pause, commit/push, pull and resume handoff. Local file locks prevent same-machine duplication but not cross-machine races.

## Suggested module boundaries
`aido/cli.py`, `aido/config.py`, `aido/web/app.py`, `aido/storage/`, `aido/agents/`, `aido/runner/`, `aido/git/`, `aido/reports/`. Introduce incrementally, not as empty boilerplate.

## Data model sketch
Project(id, name, local_path, created_at); Task(id, project_id, title, description, acceptance_criteria, priority, status, attempts); Run(id, task_id, agent, state, started_at, finished_at, exit_code, checkpoint_ref); Event(id, run_id, timestamp, level, message). Schema migrations required.
