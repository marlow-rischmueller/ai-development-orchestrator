# Session handoff – AIDO expansion phase 3 (2026-10-26)

Read first in a new session, then `CLAUDE.md`, `IMPLEMENTATION_CHECKPOINT.md`,
`docs/ARCHITECTURE.md`, `docs/SECURITY.md`. Requirements: core spec
(`docs/AIDO_Produktauftrag_und_technische_Spezifikation_2026-10-25.md`), phase 2
(`docs/AIDO_Anforderungen_Ausbauphase_2026-10-25.md`), phase 3
(`docs/AIDO_Anforderungspaket_Ausbauphase_3_2026-10-26.md`).

## Git state

- Work branch `feat/phase3-autonomy` (pushed to `origin`), based on `feat/autonomous-orchestrator`
  @ `599a189`. Not yet merged into `feat/autonomous-orchestrator` (local merge of own sub-branches
  is allowed by CLAUDE.md – do it after the user has looked at the phase).
- `main` (local and `origin/main` = `7f876b3`) untouched. No PR created.
- Session exports (`*_AIDO_Claude_Session.txt`) are the user's files – never commit them.

## New modules (phase 3)

| Topic | File |
|---|---|
| Quota precaution (thresholds, reliable windows) | `src/aido/engine/quota.py` |
| Codex usage without a model call (`codex app-server`) | `src/aido/agents/codex_quota.py` |
| Token normalization per CLI | `src/aido/agents/transcript.py` `token_totals` |
| Extra/requested checks, output summaries | scheduler `_test_step/_review_checks/_gate`, `engine/testrun.py` |
| GitHub push/PR/merge | `src/aido/engine/github.py` (+ `git/repo.py remote_run`) |
| Task quality hints | `src/aido/engine/quality.py` |
| Efficiency figures | `src/aido/engine/metrics.py` |
| Checkpoints, restore, undo, recovery intents | `src/aido/engine/checkpoints.py` |
| Period reports, handoff export, scrubbing | `src/aido/engine/handoff.py` |
| Schema v4 migration | `storage/database.py` (reviews.requested_checks_json, test_executions.origin/summary, plans.resume_at) |

## Deliberate decisions – do not redo without new evidence

- Sandbox: WSL2 recommended, **installation postponed by the user** (`docs/SANDBOX_EVALUATION_2026-10-26.md`).
  Do not install anything without explicit consent.
- Codex usage via `codex app-server` `account/rateLimits/read` only – never call
  `account/rateLimitResetCredit/consume` or any other account-changing request.
- Pauses happen only before agent calls; a running call is never interrupted.
- GitHub merge = atomic fast-forward push of the verified commit (not `gh pr merge`).
- Remote target must be exactly the displayed repository; `GitHubService.allow_local_targets`
  exists only as a test seam.
- Quality stop only for real runs (protects quota); mock runs never stopped.
- Restore only for the latest finished run, refused for checked-out branches; recovery only via
  the restore intent file in `<data>/restore-intents/`.
- Task worktrees are removed only without force; any local or ignored file keeps them.
- Reviews of AIDO were run with `scratchpad/reviews/run_review.sh` (detached worktree per commit,
  `codex exec -m gpt-6.1-sol -c model_reasoning_effort=high -s workspace-write`, prompt via stdin).
- Shell pitfall: script edits through Bash heredocs mangle backslashes – write Python edit scripts
  with the Write tool (Claude memory has this).

## Open points

- Stronger isolation (WSL2) – user decision.
- Self-development: AIDO suite in the sandbox not yet proven green (see checkpoint); separate
  stable instance; `scheduler.py` size vs. Codex reviewer prompt budget; repository `CLAUDE.md`
  vs. worker rules (`docs/SELF_DEVELOPMENT.md`).
- GitHub flows never exercised against GitHub itself (only bare repo + fake gh).
- Real usage limit/reset not observed naturally.
- Claude 5-hour window was at 75 % during the live run (this session shares the account).
