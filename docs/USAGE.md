# AIDO – usage reference

Commands, configuration and API. Project overview: [README](../README.md) · daily use on Windows (German):
[WINDOWS_ANLEITUNG.md](WINDOWS_ANLEITUNG.md) · design: [ARCHITECTURE.md](ARCHITECTURE.md) · security model:
[SECURITY.md](SECURITY.md)

## Requirements
- Python 3.13 on Windows 11 (primary) or macOS, Git
- For real runs: the official Claude Code CLI (`claude`) and/or Codex CLI (`codex`, also provides the
  sandbox), signed in with your own account. The current terms and usage policies of each provider
  apply. If `ANTHROPIC_API_KEY`, `OPENAI_API_KEY` or similar is set, real runs are refused.

## Setup

```powershell
py -3.13 -m venv .venv
.venv\Scripts\python.exe -m pip install -e ".[dev]"
.venv\Scripts\aido.exe doctor
.venv\Scripts\aido.exe serve        # http://127.0.0.1:8000
```

macOS: `python3.13 -m venv .venv && source .venv/bin/activate && pip install -e '.[dev]'`.
The sandbox is currently verified on Windows only; elsewhere choose "Ohne Isolation" for trusted
projects.

## Commands

| Command | Purpose |
|---|---|
| `aido doctor` | checks Python, Git, Claude Code, Codex (version queries only, no model calls) |
| `aido serve` | dashboard on the loopback address plus the background scheduler |
| `aido scheduler` | scheduler only (e.g. Windows Task Scheduler) |
| `aido sandbox-test` | for the worker agent: runs the prepared tests in the sandbox (no arguments) |

## Configuration (`%APPDATA%\AIDO\config.yaml`, or `AIDO_HOME`)

```yaml
host: 127.0.0.1               # loopback only
port: 8000
allow_real_agent_calls: false # explicit opt-in for real Claude/Codex runs
scheduler_enabled: true
keep_awake: true              # keep Windows awake while a run is active
test_commands:                # extra allowlisted test commands (argument lists, no shell)
  my-tests: ["python", "-m", "pytest", "-q", "tests"]
extra_models:                 # usable after "Verfügbarkeit testen"
  claude-code: ["claude-opus-5-5"]
sandbox_read_roots: []        # extra read-only folders for sandboxed tests
```

Built-in test commands: `python-unittest`, `python-pytest`, `npm-test`. The web API cannot define
command lines; projects select a command by id.

## API (JSON, loopback only, same-origin for writes)

| Area | Endpoints |
|---|---|
| System | `/api/health`, `/api/doctor`, `/api/config`, `/api/scheduler`, `/api/quota`, `/api/power`, `/api/profiles`, `/api/templates/{name}` |
| Models | `GET /api/catalog`, `POST /api/catalog/check` (one tiny real call) |
| Sandbox | `GET /api/sandbox`, `POST /api/sandbox/verify` |
| Projects | `GET/POST /api/projects`, `GET/PATCH /api/projects/{id}/settings` (versioned) |
| Overview | `/api/projects/{id}/overview`, `/board`, `/attention`, `/timeline?run_id=&after=` |
| Tasks | `GET/POST /api/projects/{id}/tasks`, `POST .../tasks/import/preview`, `POST .../tasks/import`, `GET/PATCH /api/tasks/{id}`, `POST /api/tasks/{id}/messages`, `/answer`, `/move`, `/requeue`, `/cancel` |
| Runs | `GET/POST /api/projects/{id}/runs`, `GET /api/runs/{id}`, `POST /api/runs/{id}/pause\|resume\|stop-after-current\|stop\|close\|finalize`, `/events`, `/reviews`, `/report?format=json\|md` |
| Agents | `/api/projects/{id}/agent-calls`, `/api/agent-calls/{id}/output?after=`, `/api/agent-calls/{id}/log` |
| Plans | `POST/GET /api/projects/{id}/plans`, `GET /api/plans/{id}`, `/output`, `POST /preview`, `/apply`, `/discard`, `/cancel` |
| Git | `GET /api/projects/{id}/git`, `POST /api/projects/{id}/git/cleanup` |

Request rules: exactly one loopback `Host`; writes with an `Origin` only from the server's own
origin; error texts are short and German, details go to the server log.

## Development

```bash
pytest            # unit, API and engine tests; agent CLIs mocked, Git only in temp repos
pip install -e ".[e2e]" && pytest tests/test_gui_e2e.py   # browser test with installed Edge
ruff check . && ruff format --check src tests
python scripts/live_correction_demo.py <empty dir>         # live: guaranteed correction round
```
