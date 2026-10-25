# Implementation checkpoint – 2026-10-25

- Branch: `feat/autonomous-orchestrator` (pushed to `origin`), `main` untouched.
- Environment of verification: Windows 11 Pro 10.0.26200, Python 3.13.16, Git for Windows,
  Claude Code 2.1.310 (claude.ai login, Pro), codex-cli 0.164.0 (ChatGPT login), no API keys set.
- Tests: `pytest` → 394 passed, 28 skipped (POSIX-permission and symlink tests that do not apply
  on Windows); `ruff check .` clean.

## Milestones done

1. Phase 0: Windows DB-path test defect fixed; malformed IPv6 `Host` handling made robust
   (`request.url` is no longer rebuilt in middleware/handlers; regression test added). Rules in
   `CLAUDE.md`/`docs/SECURITY.md` aligned with the new specification and the git autonomy grant.
2. Phase 1: schema v2 (tasks, dependencies, runs, agent calls, revisions, test executions,
   reviews, events, leases, checkpoints; v1 databases upgrade without losing projects), state
   machine, mock three-task chain with correction, restart/duplicate/limit/window scenarios.
3. Phase 2: real Claude Code worker and Codex reviewer adapters, verified against the installed
   CLIs; npm `codex.cmd` shim bypassed (`node codex.js`); prompts via stdin; API keys refused.
4. Phase 3: scheduler service with lease takeover, technical retries with backoff, limit
   waiting, `needs_user`, integration branch with compare-and-set fast-forward, night window,
   run limits, stop-after-current, reports.
5. Phase 4: dashboard with run controls, live events, tasks/import, reviews/tests, report,
   settings; `docs/WINDOWS_ANLEITUNG.md`; demo fixture `scripts/create_demo_repo.py`.

## Live evidence (real agents, subscription logins)

Demo repository created by `scripts/create_demo_repo.py`, driven through `aido serve` and the
same HTTP API the dashboard uses. Reports: `docs/evidence/live-run-1/`, `docs/evidence/live-run-2/`.

| Run | Tasks | Result |
|---|---|---|
| `20261025-114203-c9c2` | T1 → T2 → T3 (each depends on the previous) | all completed automatically in 5 min; 3 Claude worker calls, 3 Codex reviews (all approved), tests on every reviewed SHA; integration branch fast-forwarded three times; `main` unchanged |
| `20261025-114759-048c` | T4 → T5 (continues from run 1's unmerged integration head) | T4 approved first time; **T5: Codex requested changes on `9b487fd` (integer min/max became floats with `--precision`), AIDO sent one consolidated correction, Claude produced `8e99cd5`, tests and a new Codex review on `8e99cd5` passed, integrated**; run stopped at `max_tasks=2` |

Also observed live:

- Two real Windows defects found and fixed during run 1 (`git diff a..b` without `--` failed
  with "Filename too long" on long worktree paths; Claude used its PowerShell tool for tests).
  The run was paused, `aido serve` was killed and restarted with the fix. The new process took
  over the expired lease after 90 s and continued the task from its persisted Git state without
  re-implementing it (worker call `done` was reused, commit detected).
- Codex reviewed in its read-only sandbox, read the files and ran the tests itself; the GitHub
  401 issue does not matter because the review never touches GitHub.

## Acceptance criteria status

| AC | Status |
|---|---|
| 01 Windows start, GUI, register project | done (native); GUI layout not visually inspected in a browser by me – API and JS syntax verified |
| 02 three tasks without input between starts, dependencies | done live (run 1) and in tests |
| 03 real finding → correction → commit → re-test/review, max 2 rounds | done live (run 2, T5) and in tests |
| 04 negative cases (limit of rounds, missing reviewer, no tests) | tests (`test_engine.py`) |
| 05 SHA binding | tests + live (T5: review of `9b487fd` did not approve `8e99cd5`) |
| 06 restart without duplicate start | live (lease takeover) + tests |
| 07 5 h / weekly limit → `waiting_limit`, resume without re-creation | simulated in tests only (no real limit hit) |
| 08 dependent tasks on integration branch, `main` unchanged | done live |
| 09 window / max duration | tests (DST included) |
| 10 API key → blocked | tests |
| 11 controls without PowerShell | implemented in GUI; stop-now/pause/resume tested via API and service tests |
| 12 tests kept and passing, Host-header defects fixed | done |
| 13 honesty | quota shown as unknown; Codex observed model shown as unknown; tests labelled "trusted, not isolated" |
| 14 independent reviewer, gate only for current commit | done |
| 15 live Claude worker + Codex reviewer + automatic next task | done |

## Known limitations / open points

- Real usage-limit messages could not be observed; classification uses documented/observed
  patterns and falls back to a conservative backoff when no reset time is given.
- Codex does not report the model it actually used; reports show the requested model.
- Tests and the Codex review execute agent-written code without a verified sandbox; only for
  projects explicitly marked as trusted.
- An interrupted agent call is restarted on the existing worktree state, not resumed inside the
  same CLI session.
- Not implemented yet (P1/P2): GitHub PR creation, dual review, opt-in merge to `main`,
  Windows Task Scheduler helper, config export/import, multi-project parallelism.
- `scripts/live_correction_demo.py` (seeded first-attempt defect for a guaranteed correction
  round) is provided but has not been executed; run 2 already demonstrated a natural correction.

## Resume control

AIDO's own scheduler resumes open runs after restarts and after limit resets. The *development
of AIDO itself* in this chat session has no unattended resume: if a usage limit stops this
session, continue from this file.

## Next step

Run AIDO on a real (trusted) project of yours via the dashboard following
`docs/WINDOWS_ANLEITUNG.md`, starting with 2–3 small tasks; then decide on P1 items
(PR creation, autostart).
