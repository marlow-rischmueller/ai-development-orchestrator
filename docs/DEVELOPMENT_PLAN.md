# Development plan

Binding scope and priority: `docs/AIDO_Produktauftrag_und_technische_Spezifikation_2026-10-25.md`
(AIDO 1.0 core) and `docs/AIDO_Anforderungen_Ausbauphase_2026-10-25.md` (expansion phase).

| Phase | Content | State |
|---|---|---|
| 0–4 | Baseline fixes, backlog, state machine, real Claude/Codex adapters, scheduler with lease, limits, integration branch, first dashboard | done, live-verified |
| A1 | Verified isolation of project code (Codex CLI sandbox + probes), restricted agent tools | done, live-verified |
| A2 | Free role/provider/model/effort choice, model catalog from the CLIs, model check | done, live-verified (Claude worker/Codex reviewer, Codex worker/Claude reviewer, Claude planner) |
| A3 | Live agent output, messages into running sessions, notes, worker questions | done, live-verified |
| A4 | Planning from free text, import templates/preview/duplicates | done, planner live-verified |
| A5 | German dashboard: overview, attention, Kanban, agents, plans, reports, Git, settings, help | done, browser E2E test + live screenshots |
| A6 | Git completion (fast-forward into target branch), safe branch clean-up | done, live on a demo repo |
| A7 | Efficiency: session resume, incremental re-review, no test re-runs by reviewers, usage tracking, Claude quota windows | done; resume path covered by tests, not yet observed live |
| 3 | Quota precaution, extra/reviewer-requested checks, optional GitHub (push, PR per run, guarded merge), task quality, checkpoints, reports/handoff | done (see `IMPLEMENTATION_CHECKPOINT.md`) |
| 5 | Project rules, review coverage, model routing with learning, stable installation and updater, update coordination | done; 0.2.0 is the first unreleased candidate |
| Q1 | Quality phase: bounded adapter failures, provider capability table, module split | done on `refactor/quality-phase1-20261029`, see `QUALITY_PHASE_2026-10-29.md` |
| next | Local models via Ollama (prepared, not implemented): `ollama/README.md` | requirements to be agreed |
| open | optional dual review, parallel tasks, macOS sandbox, Windows Task Scheduler helper, first official release and offline launcher introduction | open |

## Definition of done for every change
Tests pass (`pytest`), lint passes (`ruff check .`, `ruff format --check src tests`), browser
test passes where the GUI changed, no secrets or paid APIs, docs updated, error paths covered,
known limitations listed honestly.
