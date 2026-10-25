# Session handoff – AIDO expansion phase (2026-10-25)

Read this first in a new Claude Code session, then `CLAUDE.md`, `IMPLEMENTATION_CHECKPOINT.md`,
`docs/ARCHITECTURE.md`, `docs/SECURITY.md`. Requirements: `docs/AIDO_Produktauftrag_und_technische_Spezifikation_2026-10-25.md`
(core) and `docs/AIDO_Anforderungen_Ausbauphase_2026-10-25.md` (expansion).

## Git state

- Branch `feat/autonomous-orchestrator`, pushed to `origin`. Last code/docs commit before this
  file: `98b3c50`. `main` (local and `origin/main` = `7f876b3`) untouched – never change it without
  the user's explicit approval (see `CLAUDE.md`).
- Untracked in the repo root: `2026-10-25-213430-AIDO_Claude_Session.txt` (the user's session
  export) – do not commit it.
- Expansion commits: `2433788` requirements → `6989c6d` engine → `bd12f48` API → `e2df8f9` GUI →
  `31a8314` Codex isolation fix → `1f68500`/`33b7ae5` docs + fixes → `98b3c50` evidence.

## Architecture in one paragraph

Python 3.13, FastAPI, SQLite (schema v3), plain JS dashboard. `Orchestrator.tick()`
(`src/aido/engine/scheduler.py`) is a deterministic state machine (no AI decides): queued →
implementing → testing → reviewing → approved → integrating → integrated → completed, with
consolidated correction rounds (max 2, 0–3) and SHA-bound gate (`engine/gate.py`). One scheduler
process holds a DB lease (`engine/service.py`). Tasks integrate by fast-forward into
`aido/integration/<run>`; main only via confirmed fast-forward (`engine/finalize.py`).

## Entry points

| Topic | File |
|---|---|
| CLI (`serve`, `scheduler`, `doctor`, `sandbox-test`) | `src/aido/cli.py` |
| Wiring (agents per role, sandbox, catalog, finalize hook) | `src/aido/engine/factory.py` |
| State machine, preflight, messages, questions, resume | `src/aido/engine/scheduler.py` |
| Sandbox wrapper / probes / cache | `src/aido/sandbox/backend.py`, `verify.py`, `provider.py` |
| Claude adapters (worker live-input+resume, reviewer, planner) | `src/aido/agents/claude.py` |
| Codex adapters (worker, reviewer/planner without shell when isolated) | `src/aido/agents/codex.py` |
| Prompts and JSON schemas | `src/aido/agents/prompts.py` |
| Model catalog / model check | `src/aido/agents/catalog.py` |
| Live transcripts, usage, Claude rate-limit windows | `src/aido/agents/transcript.py` |
| Overview, board, attention, quota | `src/aido/engine/overview.py` |
| German event texts | `src/aido/engine/narrative.py` |
| Report, import/templates, planning | `engine/report.py`, `engine/backlog.py`, `engine/planning.py` |
| HTTP API | `src/aido/web/engine_api.py` (+ `web/app.py` request guard) |
| GUI | `src/aido/web/static/app.js`, `static/js/*.js`, `app.css` |
| Settings model / migrations | `src/aido/models.py`, `src/aido/storage/database.py`, `storage/engine.py` |

## Working features (live-verified on a demo repo, see `docs/evidence/expansion-live/`)

Sandboxed 3-task chain via `aido serve`; live message into running Claude session; correction
round (Codex without shell found seeded defect); Claude planner → plan → tasks; role swap
(Codex worker + Claude reviewer); worker question + answer flow; correction resumes the Claude
session; model check; GUI fast-forward into main and branch clean-up; German dashboard (overview
with attention panel, Kanban, agents, plans/import, reports, Git, settings, help).

## Tests

`.venv\Scripts\python.exe -m pytest` → 444 passed, 28 skipped (POSIX-only). Includes
`tests/test_gui_e2e.py` (Playwright with installed Edge; Playwright is installed in `.venv`,
extra `e2e`). Lint: `ruff check .`, `ruff format --check src tests`. Live correction proof:
`scripts/live_correction_demo.py <empty dir>` (real agents, costs quota).

## Deliberate decisions – do not redo or reverse without new evidence

- **Sandbox = `codex sandbox` + AIDO permission profile**, verified by 12 probes. Windows Sandbox,
  Docker, WSL are not installed and need admin – not an option.
- **`codex exec` cannot use restricted-read profiles** (0.164: fs helper lacks `SYSTEMROOT`;
  elevated backend needs `:root` read). Tested exhaustively (MXC on/off, env policy, deny rules).
  Hence: Codex reviewer/planner run `--disable shell_tool` when isolated (changed files /
  overview in prompt); Codex worker is refused with isolation; browser/computer-use/apps/plugins
  always disabled. Do not retry profiles in `exec` unless Codex is upgraded.
- On Windows Claude Code has **PowerShell, not Bash**; allowed rules include both tool names.
- Claude stream-json input: messages sent mid-turn are merged into the current turn; stdin is
  closed after a `result` with nothing pending (`LiveMessages`). Verified live.
- Claude's `rate_limit_event` gives real 5 h/7 d utilization and reset times; Codex gives none.
- Orchestrator stays rule-based; no extra AI roles; tasks run sequentially (parallelism
  evaluated and rejected for quota/merge-review reasons).
- Integration only by fast-forward; target branch only by confirmed/permitted fast-forward.
- Worker summary = all turn results; `aido sandbox-test` accepts specs only from a `selftest/`
  directory and only wrapped (sandboxed) argv.
- Shell pitfall: Python edits through the Bash tool turn `\n`/`\x00` escapes into real bytes – use
  the Edit tool (also stored in Claude memory).

## Known limitations / open requirements

- No GitHub PR creation/update (no push); no parallel tasks; macOS sandbox not verified.
- Real 5-hour/weekly limit reset not observed live (simulated in tests).
- Agent CLIs run with the user's rights (tools restricted, not OS-isolated).
- Codex quota "nicht verfügbar"; Codex observed model not reported.
- Possible next steps (only on user request): GitHub PR support via `gh` with explicit opt-in;
  first real run on a user project; dual-review profile.

## Do not repeat

Sandbox option research, Codex profile experiments, Claude flag/tool discovery (`--restricted`,
`--json-schema`, `--input-format stream-json`, `--resume`), the live runs A–D, and the GUI
redesign. Live demo data lived only in the session scratchpad (temporary).
