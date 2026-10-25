# AIDO — AI Development Orchestrator

Local-first, cross-platform orchestration of Claude Code (implementation) and Codex CLI (review), using existing CLI sign-ins. No paid API integration is required.

## Status
Version 0.2 development (branch `feat/autonomous-orchestrator`). Implemented:

- Persistent backlog with priorities, dependencies (cycle check), locking, Markdown/JSON import.
- Deterministic scheduler: implement → approved tests on the exact commit → independent review of
  that commit → one consolidated correction per round (default max 2, configurable 0–3) → gate →
  fast-forward of `aido/integration/<run>` → next ready task starts automatically.
- Review gate bound to the full SHA, built only from AIDO's own Git/test/review records.
- Real adapters: Claude Code CLI worker (claude.ai login) and Codex CLI reviewer (ChatGPT login,
  read-only sandbox, structured output). Mock agents for tests and demos.
- Usage limits → `waiting_limit` (reported reset time or conservative backoff), login/policy
  problems → `needs_user`, technical retries separate from correction rounds, pause / resume /
  stop after current / stop now / close, night window and run limits, crash recovery via a
  scheduler lease, Markdown/JSON run reports.
- Dashboard (`aido serve`) with run controls, live events, tasks, reviews, settings.

See `docs/WINDOWS_ANLEITUNG.md` for setup and daily use on Windows 11 and
`IMPLEMENTATION_CHECKPOINT.md` for the verified state, live-run evidence and known limitations.

## Requirements
- Python 3.13 on Windows 11 (primary) or macOS
- Git
- For real runs: Claude Code CLI (`claude`, signed in with Claude Pro/Max) and Codex CLI
  (`codex`, signed in with ChatGPT). No API keys: if `ANTHROPIC_API_KEY`, `ANTHROPIC_AUTH_TOKEN`,
  `OPENAI_API_KEY` or `CODEX_API_KEY` is set, real runs are refused.

## Setup

macOS (zsh/bash):

```bash
python3.13 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[dev]'
```

Windows 11 (PowerShell):

```powershell
py -3.13 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
```

If PowerShell blocks the activation script, run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once, or call `.venv\Scripts\python.exe` directly.

## Usage

```bash
aido --help       # list commands
aido --version    # show the installed version
aido doctor       # check Python, Git, Claude Code and Codex CLI
python -m aido doctor   # same, without relying on the entry-point script
```

`aido doctor` locates each tool with `shutil.which` (on Windows this includes `.cmd`/`.exe` wrappers via `PATHEXT`) and runs only `<tool> --version` with a timeout — never a model call. AIDO never uses `shell=True`; note, however, that Windows itself starts `.cmd`/`.bat` wrappers (e.g. npm-installed CLIs) through `cmd.exe`. The arguments passed are fixed and never contain user or agent input. It prints the path and version of every tool, the configuration file location and the effective server settings.

Exit codes: `0` if Python ≥ 3.13 is running, Git is found **and** answers `git --version` successfully, and the configuration is valid; `1` otherwise (Git missing, timing out, not executable or failing counts as an error). Claude/Codex CLIs are optional: if they are missing, time out or fail, `doctor` shows a warning but still exits with `0`.

> **Windows 11:** the test suite and a live run were executed natively on Windows 11 (Python 3.13.16, Claude Code 2.1.310, codex-cli 0.164.0). For agent runs the npm `codex.cmd` shim is bypassed: AIDO starts `node <codex.js>` directly so no prompt or argument passes through `cmd.exe`.

### Web dashboard

```bash
aido serve        # start the dashboard; open the printed URL, stop with Ctrl+C
```

`aido serve` listens on the configured `host`/`port` (default `http://127.0.0.1:8000`). Only loopback addresses are accepted; `localhost` is bound as `127.0.0.1`. The dashboard shows the development run (state, active task, running process, resume time in UTC and Berlin time, integration branch/SHA, next step, controls, live events), tasks, reviews and test evidence, the run report, project settings, projects, system status and configuration. It loads no external resources. `aido serve` also runs the background scheduler that drives open runs; `aido scheduler` runs only the scheduler (e.g. from Windows Task Scheduler). Only one process drives runs at a time (database lease, 90 s expiry); a restarted process takes over and repeats an interrupted step from the persisted Git state.

On first start `aido serve` creates the data directory and the SQLite database `aido.db` in it (see table below). An existing database is opened and migrated, never replaced. Its tables, columns, indexes, triggers and views (plus `PRAGMA quick_check`) are compared with the schema the migrations produce for its stored version before any migration runs, and again inside each migration's transaction afterwards; a failed check rolls that migration back completely. A file that is not an AIDO database, or whose schema is inconsistent, is rejected and left untouched. `aido doctor`, `--help`, `--version` and loading the configuration never create files.

Storage safety rules (`aido serve` stops with an error message if they are violated; AIDO never changes permissions of existing files itself):

- The data directory, `aido.db` and any SQLite companion file (`aido.db-journal`, `-wal`, `-shm`) must not be symbolic links.
- On macOS (POSIX) they must be owned by the current user and must not be accessible to group or others. New ones are created as `0700` (directory) and `0600` (database). If you created the directory yourself, e.g. to place `config.yaml` there, restrict it with `chmod 700 "<data directory>"`.
- On Windows these POSIX mode checks are skipped; access is governed by the ACLs of the user profile folders, which AIDO does not inspect.
- Residual risk: SQLite opens the database by path. AIDO checks the directory and file before opening and verifies afterwards (and on every request) that they are still the same objects, but a process running as the same user or as root could still swap them in between. Such a process already has full access to the data. Symbolic links in parent directories (e.g. `/var` → `/private/var` on macOS) are allowed.

API (JSON, loopback only):

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/health` | liveness and version |
| GET | `/api/doctor` | tool checks (only `<tool> --version`) |
| GET | `/api/config` | effective settings and local AIDO paths (no secrets) |
| GET | `/api/projects` | registered projects |
| POST | `/api/projects` | register `{"path": "<absolute path>", "name": "<optional>"}` |
| GET/PATCH | `/api/projects/{id}/settings` | project settings; PATCH needs the current `version` (409 on conflict) |
| GET/POST | `/api/projects/{id}/tasks` | list (with `ready`) / create tasks |
| POST | `/api/projects/{id}/tasks/import` | import `{"format": "markdown"\|"json", "content": "..."}` |
| PATCH | `/api/tasks/{id}` | edit, re-prioritise, lock, change dependencies (cycle → 422) |
| POST | `/api/tasks/{id}/requeue\|cancel` | re-queue a blocked task / cancel |
| GET/POST | `/api/projects/{id}/runs` | list runs / start a run with optional `limits` (409 if one is open) |
| GET | `/api/runs/{id}` | run state, active task, running process, last checkpoint |
| POST | `/api/runs/{id}/pause\|resume\|stop-after-current\|stop\|close` | run controls |
| GET | `/api/runs/{id}/events?after=N`, `/reviews`, `/report?format=json\|md` | evidence and report |
| GET | `/api/test-commands`, `/api/scheduler` | allowlisted test commands, scheduler lease |

A project path must be absolute, local (no UNC/network paths) and the top-level directory of an existing, non-bare Git working tree. AIDO checks this with `git rev-parse` (argument list, no shell, 10 s timeout) and stores the path in its own database only; the repository itself is never modified.

Request rules:

- Every request needs exactly one `Host` header naming a loopback address with an optional port 1–65535; otherwise `400` (protects against DNS rebinding).
- A `POST` that carries an `Origin` header is accepted only if there is exactly one, of the exact form `http://host[:port]` (no path, query, fragment or user info), equal to the server's own origin (configured port; the bound address, or `localhost` when bound to `127.0.0.1`) and to the `Host` header. `Origin: null`, `Sec-Fetch-Site: cross-site`/`same-site` and anything else get `403`.
- A `POST` without `Origin` is accepted: browsers always send it on such requests, so its absence means a non-browser local client such as `curl`.
- Error responses contain short generic messages; SQLite/Git details and local paths are written only to the server log.

## Configuration

AIDO reads an optional YAML file; a missing file means the safe defaults apply. Nothing is created automatically.

| Platform | Config file | Data directory |
|---|---|---|
| macOS | `~/Library/Application Support/AIDO/config.yaml` | `~/Library/Application Support/AIDO` |
| Windows 11 | `%APPDATA%\AIDO\config.yaml` | `%LOCALAPPDATA%\AIDO` |

Setting `AIDO_HOME` places both config and data in that directory instead. It must be an absolute path (`~` is expanded); relative values are rejected rather than resolved against the current directory.

```yaml
host: 127.0.0.1               # loopback only; other addresses are rejected
port: 8000
allow_real_agent_calls: false # explicit opt-in for real Claude/Codex runs
scheduler_enabled: true       # run the background scheduler inside `aido serve`
test_commands:                # extra allowlisted test commands (argument lists, no shell)
  my-tests: ["python", "-m", "pytest", "-q", "tests"]
```

Built-in test commands: `python-unittest` (`python -m unittest discover -v`), `python-pytest`
(`python -m pytest -q`), `npm-test` (`npm test`). A project selects one by id; the web API cannot
define or change command lines. Tests run agent-written code: a project must be explicitly marked
as *trusted local code* (there is no verified sandbox on Windows), otherwise runs do not start.

`allow_real_agent_calls` accepts only the YAML booleans `true` and `false`. Values such as `"true"`, `yes`, `on`, `1` or `0` are rejected.

Precedence: defaults < `config.yaml` < environment variables `AIDO_HOST` / `AIDO_PORT`. Unknown keys, invalid ports and non-loopback hosts are rejected with an error. AIDO does not read `.env` files; `.env.example` only documents the variable names.

## Development

```bash
pytest            # tests; agent CLIs are always mocked, Git runs only in temporary repos
ruff check .      # lint
ruff format .     # format
```

## Documents
Binding specification: `docs/AIDO_Produktauftrag_und_technische_Spezifikation_2026-10-25.md`. Also `docs/ARCHITECTURE.md`, `docs/SECURITY.md`, `docs/WINDOWS_ANLEITUNG.md` and `IMPLEMENTATION_CHECKPOINT.md`. Claude Code follows `CLAUDE.md`.
