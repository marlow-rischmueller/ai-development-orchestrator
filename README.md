# AIDO – AI Development Orchestrator

> Personal Project · Multi-Agent Orchestration · Human-in-the-Loop · Python, FastAPI, SQLite

AIDO is an experimental prototype for orchestrating AI coding agents through structured implementation, testing, independent review and human approval workflows.

**Status:** Experimental prototype. `main` contains the consolidated version; newer experiments live on development branches.

---

## Motivation

AI coding agents can implement a well-described task, but someone still has to run the tests, obtain an independent review, return the findings and decide what is merged. AIDO explores how much of this loop can be automated while quality gates stay deterministic and the final decision stays with a human.

---

## Key Features

- **Task workflow:** a backlog with dependencies, processed task by task through implementation, tests, review and integration
- **Independent review:** tests and review refer to the exact commit; findings go back to the worker in a limited number of correction rounds
- **Configurable roles:** worker, reviewer and planner can each be assigned to Claude Code or Codex CLI
- **Isolated execution:** tests run from an allowlist inside a restricted Windows sandbox
- **Human approval:** updating `main` requires confirmation or an explicit project permission
- **Persistent state:** runs can be paused, resumed and recovered after a crash
- **Local dashboard:** board, agent activity, reports and pending decisions in the browser

---

## How It Works

![A task moves from the backlog to a worker agent, then to tests on the exact commit, then to an independent review. Findings lead to a bounded correction round. An approved commit passes a gate to the integration branch; updating main needs human approval.](docs/images/aido-workflow.svg)

Scheduling, tests, gates and Git integration are ordinary code. Agent output is treated as untrusted input and never decides on its own whether a task has passed.

### Experiments on development branches

Not part of `main`:

- **Local models via Ollama:** experimental use of self-hosted models as planner, worker or reviewer
- **Windows Sandbox:** pilot for running untrusted agent output in a disposable virtual machine

Both are available on [`feat/windows-sandbox-pilot-20261030`](https://github.com/marlow-rischmueller/ai-development-orchestrator/tree/feat/windows-sandbox-pilot-20261030).

---

## Repository Structure

```
├── src/aido/
│   ├── engine/     # Scheduler, state machine, gates and correction rounds
│   ├── agents/     # Adapters for the agent CLIs
│   ├── sandbox/    # Sandbox profile and checks
│   ├── git/        # Integration branches and optional GitHub step
│   ├── storage/    # SQLite schema and migrations
│   └── web/        # Dashboard and local API
├── tests/          # Automated tests with mocked agents
└── docs/           # Architecture, security, usage and project history
```

---

## Technologies

| Category | Tools |
|---|---|
| Backend | Python 3.13, FastAPI, Typer, SQLite |
| Frontend | JavaScript, HTML, CSS (no framework) |
| Agent integration | Claude Code CLI, Codex CLI |
| Testing | pytest, Ruff |

---

## Setup & Usage

Requires Python 3.13 and Git; developed and tested mainly on Windows 11.

```powershell
py -3.13 -m venv .venv
.venv\Scripts\python.exe -m pip install -e ".[dev]"
.venv\Scripts\aido.exe doctor    # check the environment, no model calls
.venv\Scripts\aido.exe serve     # dashboard at http://127.0.0.1:8000
```

Real agent runs are disabled by default. They use the separately installed official CLIs with the user's own account, and each provider's current terms and usage policies apply. AIDO is a single-user tool for the local machine, and the dashboard is in German.

---

## Documentation & Development

Further reading: [usage reference](docs/USAGE.md), [architecture](docs/ARCHITECTURE.md) and [security model](docs/SECURITY.md). Specifications and project history are partly in German.

Development is specification-driven: requirements and acceptance criteria are written first, AI coding agents support the implementation, and changes are reviewed and tested before integration.

---

## License

© 2026 Marlow Rischmueller. All rights reserved. The source code is published for viewing; see [LICENSE](LICENSE). Dependencies keep their own licenses; see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
