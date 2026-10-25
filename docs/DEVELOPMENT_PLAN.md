# Development plan

The binding scope and priority is defined in
`docs/AIDO_Produktauftrag_und_technische_Spezifikation_2026-10-25.md`. The original TASK-001…004
plan is superseded; TASK-001 and TASK-002 were completed in 0.1.0, TASK-003/004 were implemented
together along the end-to-end chain.

| Phase | Content | State |
|---|---|---|
| 0 | Baseline, Windows test fixes (DB path check, malformed IPv6 Host), rules aligned | done |
| 1 | Persistent backlog, dependencies, state machine, mock three-task chain with correction, restart idempotency | done |
| 2 | Real Claude Code worker and Codex reviewer adapters (verified flags, subscription login, API-key refusal), live run | done (see `IMPLEMENTATION_CHECKPOINT.md`) |
| 3 | Scheduler service with lease and recovery, limits/backoff, integration branch, time window, stop-after-current, reports | done |
| 4 | GUI for daily use, backlog import, Windows guide, demo fixtures | done (first version) |
| P1 | Windows Task Scheduler autostart helper, config export/import, GitHub PR creation via separate trusted step | open |
| P2 | Optional second reviewer (dual-review profile), opt-in merge to `main`, multi-project scheduling, macOS validation | open |

## Definition of done for every change
Tests pass (`pytest`), lint passes (`ruff check .`), no secrets or paid APIs, docs updated, error
paths covered, known limitations listed honestly.
