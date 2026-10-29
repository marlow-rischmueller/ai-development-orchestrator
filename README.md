# AIDO — AI Development Orchestrator

Local-first orchestration of AI coding agents with the CLI subscription logins you already have
(Claude Code with Claude Pro, Codex CLI with ChatGPT Plus). No API keys, no paid API calls.

## Status
Consolidated development version 0.2.0 on `main` (29 October 2026); no official release yet.
Start new development branches from `main` at `fa22d4b`. The approved documentation integration
and branch cleanup are complete: [Git closeout](docs/GIT_CLOSEOUT.md). Latest local handoff:
[SESSION_HANDOFF.md](docs/SESSION_HANDOFF.md). Implemented and live-tested on Windows 11,
with the commit-specific evidence and limitations recorded in the handoff:

- **Autonomous chain**: backlog with dependencies → worker → approved tests on the exact commit →
  independent review of that commit → one consolidated correction per round (max 2, configurable
  0–3) → SHA-bound gate → fast-forward of `aido/integration/<run>` → next ready task.
- **Free roles**: worker, reviewer and planner can each be Claude Code or Codex; model and effort
  dropdowns list only what the installed CLI reports for the account (or what AIDO verified);
  same-provider reviews are allowed and labelled.
- **Verified sandbox**: project code (tests, the worker's self-tests) runs in the Codex CLI's
  Windows sandbox with an AIDO permission profile – no network, no personal files, writes only to
  the checkout – proven by 12 probes before a run. See `docs/SECURITY.md`.
- **Live agent sessions**: terminal-like live output, messages into a running Claude session,
  notes for the next agent call, worker questions to the user.
- **Planning from free text** (editable draft, then tasks) and **import** with templates,
  preview, precise German errors, duplicate detection, all-or-nothing creation.
- **German dashboard**: overview with "Meine Aufmerksamkeit erforderlich", Kanban board, agent
  lanes, readable timeline (simple/technical), reports, Git view, settings with explanations.
- **Git completion**: fast-forward into main or a target branch only after confirmation (or with
  explicit project permission), safe clean-up of integrated AIDO branches.
- **Efficiency**: corrections resume the worker session, reviewers get AIDO's test result and the
  incremental diff, restricted tool sets, token usage per call and per completed task, Claude's
  5-hour/weekly windows shown and used as exact reset times.
- Limits → wait and continue, login problems → `needs_user`, pause/resume/stop, night window,
  crash recovery via a scheduler lease, keep-awake while a run is active.

Expansion phase 3 (historical branch `feat/phase3-autonomy`, now included in `main`):

- **Precautionary quota pause** (default 90 %) for Claude and Codex 5-hour/weekly windows with
  automatic continuation after the reset; Codex usage read via `codex app-server` without a model
  call; waiting plans resume by themselves.
- **Independent verification**: mandatory extra checks and checks the reviewer may request, run
  by AIDO on the exact commit (no extra model call); test output summaries.
- **Optional GitHub**: push, one PR per run with evidence, guarded merge (atomic fast-forward of
  the verified commit), opt-in automation – no model calls, the user's own `gh` login.
- **Task quality hints** and **efficiency figures**; **verified checkpoints** with loss-free
  restore; **day/night reports** and a privacy-friendly **project handoff**.

Evidence and limitations: `IMPLEMENTATION_CHECKPOINT.md`. Daily use: `docs/WINDOWS_ANLEITUNG.md`.

## Requirements
- Python 3.13 on Windows 11 (primary) or macOS, Git
- For real runs: Claude Code CLI (`claude`, claude.ai login) and/or Codex CLI (`codex`, ChatGPT
  login; also provides the sandbox). If `ANTHROPIC_API_KEY`, `OPENAI_API_KEY` or similar is set,
  real runs are refused.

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
| `aido install-stable` | sets up the separate stable installation once (own source copy and venv per version) |
| `aido release-gates` | runs every release gate on the current clean commit; optionally tags it |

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
| Git | `GET /api/projects/{id}/git`, `POST /api/projects/{id}/git/cleanup`, `GET .../checkpoints`, `POST /api/runs/{id}/restore/preview\|restore\|finalize/undo` |
| GitHub | `GET /api/projects/{id}/github`, `POST .../github/push`, `POST /api/runs/{id}/github/pr\|merge` |
| Reports | `GET /api/projects/{id}/quality`, `/reports/period`, `/handoff` |
| Rules, routing | `GET /api/projects/{id}/rules`, `POST .../rules/preview`, `GET .../routing`, `GET/PUT /api/tasks/{id}/routing`, `POST /api/routing/reset` |
| Update | `GET /api/update`, `POST /api/update/check\|install\|rollback` |

Request rules: exactly one loopback `Host`; writes with an `Origin` only from the server's own
origin; error texts are short and German, details go to the server log.

## Development

```bash
pytest            # unit, API and engine tests; agent CLIs mocked, Git only in temp repos
pip install -e ".[e2e]" && pytest tests/test_gui_e2e.py   # browser test with installed Edge
ruff check . && ruff format --check src tests
python scripts/live_correction_demo.py <empty dir>         # live: guaranteed correction round
```

## Documents
Start with [`docs/README.md`](docs/README.md): it separates current documents from historical
records. Specifications: `docs/AIDO_Produktauftrag_und_technische_Spezifikation_2026-10-25.md`,
`docs/AIDO_Anforderungen_Ausbauphase_2026-10-25.md`. Also `docs/ARCHITECTURE.md`,
`docs/SECURITY.md`, `docs/WINDOWS_ANLEITUNG.md`, `IMPLEMENTATION_CHECKPOINT.md`. Direct
development sessions follow `AGENTS.md` (imported by `CLAUDE.md`).
