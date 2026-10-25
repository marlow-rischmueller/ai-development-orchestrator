# Implementation checkpoint – 2026-10-25 (expansion phase)

- Branch: `feat/autonomous-orchestrator` (pushed to `origin`), `main` of the AIDO repository
  untouched.
- Environment: Windows 11 Pro 10.0.26200, Python 3.13.16, Git for Windows, Claude Code 2.1.310
  (claude.ai login, Pro), codex-cli 0.164.0 (ChatGPT login, elevated/MXC sandbox installed), no
  API keys set; Windows Sandbox, Docker and WSL are not installed.
- Tests: `pytest` → 444 passed, 28 skipped (POSIX-only permission/symlink tests), including the
  browser test `tests/test_gui_e2e.py` (installed Edge via Playwright); `ruff check .` and
  `ruff format --check src tests` clean.

## What was built in this phase

1. **Isolation** (`aido/sandbox/`): tests and the worker's self-tests run through `codex sandbox`
   with an AIDO permission profile; 12 probes (canary file, user profile, credential files,
   writes outside, internet, DNS, loopback listener, child process, env secrets) plus a baseline
   prove it before runs; GUI shows each probe. Claude agents run with restricted tool sets;
   Codex never executes anything for isolated projects (live finding below).
2. **Roles/models**: worker, reviewer, planner each Claude Code or Codex; catalog from
   `claude --help` aliases and the Codex account model list; effort per provider/model; explicit
   "Verfügbarkeit testen"; same-provider reviews labelled.
3. **Live sessions**: stream output for every call, terminal view, messages into a running Claude
   worker (stream-json input), notes for the next call, worker questions with answer flow.
4. **Planning and import**: free-text planner with editable draft; templates (Markdown, JSON,
   requirements), preview with German errors, duplicates skipped, atomic bulk creation.
5. **Dashboard** (German): overview with attention panel, run hero, agent lanes, readable timeline
   (simple/technical), Kanban board with safe drag and drop, task drawer, agents, plans/import,
   reports, Git, settings with profiles, system & help with first-steps checklist and glossary.
6. **Git completion**: fast-forward into main/target only after confirmation or explicit project
   permission; refuses dirty worktrees and diverged targets; clean-up of integrated AIDO branches.
7. **Efficiency**: session resume for corrections, compact correction prompts, incremental
   re-review, reviewers do not re-run tests, minimal tool sets, token usage per call/task/run,
   Claude 5 h / 7 day windows shown and used as reset times, keep-awake during runs.

## Live evidence (real agents, subscription logins; demo repository, not a user project)

Reports: `docs/evidence/expansion-live/`, screenshots of the live dashboard in
`docs/evidence/expansion-live/screenshots/`.

| Run | Setup | Result |
|---|---|---|
| A `20261025-192214-c90a` | `aido serve`, HTTP API, imported Markdown backlog (T1 → T2 → T3), isolation sandbox, Claude worker (sonnet/high), Codex reviewer (gpt-6.1-sol/high, no shell) | all three integrated in 1.9 min, tests in the sandbox, Claude ran `aido sandbox-test` itself, a **live message** sent during T1 was delivered into the running session and implemented (docstring example in commit `93a0ffd`); afterwards **main fast-forwarded via the GUI** to `2e63d8b` and all AIDO branches cleaned up via the GUI |
| B `20261025-192517-a856` | `scripts/live_correction_demo.py`: seeded defect in T1 attempt 1, everything else real | Codex (without shell, files in the prompt) found the defect (2 findings), one consolidated correction by Claude, re-review approved the new commit, T2 started and completed automatically – `RESULT: PASS` |
| C `20261025-192930-ab75` | Claude **planner** made a plan from free text (17 s) → applied as T4; **Codex worker + Claude reviewer**, isolation none | first attempt: Codex asked a question (prompt mismatch, fixed) → answered through the attention API → re-run: Codex implemented, Claude reviewed read-only and approved, integrated |
| D (script) | real Claude worker, scripted reviewer requesting one change | correction **resumed the same Claude session** (`--resume`, same session id; 482 vs 797 output tokens) |
| Model check | `POST /api/catalog/check` haiku | verified, CLI reported `claude-haiku-5-5` |

Token numbers (as reported by the CLIs): run A 214,893 input tokens (167,586 from cache) and
10,147 output tokens for 3 tasks ≈ 75k tokens per completed task; Codex reviews without shell
used ~15.7k input tokens each (earlier live runs with shell: ~33k).

Defects found and fixed through live tests: `codex exec` cannot use restricted-read permission
profiles on Windows (0.164: helper without `SYSTEMROOT`, elevated backend needs `:root` read) →
Codex agents without shell when isolated, Codex worker refused there; Codex worker prompt assumed
Claude's file tools; worker summary kept only the last turn; `aido sandbox-test` depended on the
default data directory; async view updates after tab switches.

## Acceptance scenarios (expansion requirements, section 15)

| | Status |
|---|---|
| A Roles and models | done live (both providers in both roles, catalog, model check, effort validation, persisted settings) |
| B GUI and live agents | done live (live output, live message delivered, report without logs, overview + board) |
| C Planning | done live (Claude planner → editable plan → tasks → run) |
| D Import | done (template → preview → 3 dependent tasks with correct states; errors explained; browser test) |
| E Core chain | done live (run A three dependent tasks; run B correction round; max rounds enforced in tests) |
| F Git completion | done live on demo repo (task/integration/target status, GUI fast-forward into main, clean-up) |
| G Security | done: verified sandbox with probes; unverifiable combinations blocked (Codex worker + sandbox) |
| H Interruption | covered by tests and the earlier live restart; real 5-hour-limit reset **not observed** (simulated in tests, reset time from Claude's rate-limit stream implemented) |
| I Billing | done: subscription logins only, API keys block real runs |
| J Kanban and attention | done (blocked tasks, questions, finalize decision; "Nichts zu tun" when empty) |
| K Parallelism | deliberately sequential, reason shown on the board (see `docs/ARCHITECTURE.md`) |
| L Agent management | done (lanes for orchestrator/worker/reviewer/planner, sessions view with output and messages) |

## Known limitations / open points

- GitHub PRs are not created or updated (no push); local completion only.
- Parallel execution of independent tasks is not implemented (sequential by design).
- Sandbox depends on the installed Codex CLI's Windows sandbox (verified at run start); macOS
  isolation is not verified. The agent CLIs themselves run with the user's rights.
- Codex reports no quota in `exec` ("nicht verfügbar"); Claude's windows are shown as reported.
- A real 5-hour/weekly limit and its reset have not been observed live.
- Codex reviews without shell rely on the changed files in the prompt (bounded to ~120 KB).

## Resume control

AIDO resumes open runs itself after restarts and limit resets. For the development of AIDO:
continue from this file and `docs/DEVELOPMENT_PLAN.md`.

## Next step

Use AIDO on one of your own trusted projects: Einstellungen (profile "Ausgewogen", sandbox,
test command) → Planen & Importieren → Übersicht → Run starten; decide on GitHub PR support next.
