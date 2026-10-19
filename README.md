# AIDO — AI Development Orchestrator

Local-first, cross-platform orchestration of Claude Code (implementation) and Codex CLI (review), using existing CLI sign-ins. No paid API integration is required.

## Status
Early implementation. Available today (TASK-001): installable package, `aido --help`, `aido --version` and `aido doctor`, plus a configuration loader with safe defaults. Dashboard, project registry, agent adapters and the task engine follow in TASK-002 to TASK-004.

## Requirements
- Python 3.13 on macOS or Windows 11
- Git
- Optional for later tasks: Claude Code CLI (`claude`) and Codex CLI (`codex`), already signed in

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

> **Windows 11:** path resolution and `.cmd` wrapper handling are covered by unit tests with simulated paths only. Native tests on Windows 11 are still pending.

## Configuration

AIDO reads an optional YAML file; a missing file means the safe defaults apply. Nothing is created automatically.

| Platform | Config file | Data directory |
|---|---|---|
| macOS | `~/Library/Application Support/AIDO/config.yaml` | `~/Library/Application Support/AIDO` |
| Windows 11 | `%APPDATA%\AIDO\config.yaml` | `%LOCALAPPDATA%\AIDO` |

Setting `AIDO_HOME` places both config and data in that directory instead.

```yaml
host: 127.0.0.1               # loopback only; other addresses are rejected
port: 8000
allow_real_agent_calls: false # explicit opt-in for real Claude/Codex runs (later tasks)
```

`allow_real_agent_calls` accepts only the YAML booleans `true` and `false`. Values such as `"true"`, `yes`, `on`, `1` or `0` are rejected.

Precedence: defaults < `config.yaml` < environment variables `AIDO_HOST` / `AIDO_PORT`. Unknown keys, invalid ports and non-loopback hosts are rejected with an error. AIDO does not read `.env` files; `.env.example` only documents the variable names.

## Development

```bash
pytest            # unit tests; executable discovery and subprocesses are mocked
ruff check .      # lint
ruff format .     # format
```

## Documents
Read `docs/PRODUCT_REQUIREMENTS.md`, `docs/ARCHITECTURE.md`, `docs/SECURITY.md`, and `docs/DEVELOPMENT_PLAN.md`. Claude Code should follow `CLAUDE.md` and implement one task at a time.
