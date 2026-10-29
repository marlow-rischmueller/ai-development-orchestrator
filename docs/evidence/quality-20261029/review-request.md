# Independent review request – quality phase 1 (29.10.2026)

You are an independent code reviewer for the AIDO repository (Python 3.13, FastAPI, SQLite,
plain JavaScript). You did not write these changes. Review them critically; do not trust
commit messages or documents as proof.

## Scope

- Repository: the current working directory (a clean, detached checkout).
- Range: `f0bfadf55bac873c8082b76d92a0b924f2d00d9b..HEAD` (run `git rev-parse HEAD` and name
  the exact SHA in your report). `f0bfadf` is `main` (`fa22d4b`) plus one documentation-only
  commit. Inspect with `git log --stat f0bfadf..HEAD` and `git diff f0bfadf..HEAD`.
- You work read-only. Do not modify files, do not commit, do not run network commands, do not
  call any paid API. Running read-only commands (`git`, reading files, `python -c` imports
  without side effects) is fine.

## What changed (claimed – verify)

1. `fix:` agent calls in `Orchestrator._worker_step`/`_review_call` now run through
   `WorkerSteps._call_agent`; non-`AgentError` exceptions during preparation or the adapter
   call finish the call record as `failed`/`tool_crash` and become a bounded technical retry;
   worker notes return to the queue. Planning thread marks plans failed on unexpected errors.
   Duplicate ready-task / time-bound / window-wait logic consolidated; some unused code removed.
2. `refactor:` `aido/agents/capabilities.py` replaces harness-name comparisons for: Codex
   worker refused in isolated projects, inline review material / planner overview when the
   harness cannot read files in isolation, worker self-test without AIDO wrapper.
3. `refactor:` `engine/scheduler.py` split into mixins `run_start`, `worker_step`,
   `verification`, `task_outcome` (claimed verbatim move).
4. `refactor:` `storage/engine.py` split into `store_base`, `evidence`, `plans_messages`
   (claimed verbatim move, no SQL/schema change).
5. `docs:` architecture/plan/index updates.

## Review focus (all mandatory)

- **Functional regressions** and **changed interfaces**: anything importable before that is
  no longer importable from the same module (`aido.engine.scheduler`, `aido.storage.engine`,
  `aido.agents.codex`), changed method resolution, changed messages/events that tests or the
  GUI rely on.
- **Security**: any weakening of isolation rules, sandbox use, the review gate
  (`evaluate_run_gate`, IR-1: final transfers use the same policy), Git target protection,
  update coordination (`DataGate`, `data_operation`), environment filtering, API-key refusal.
  Pay special attention to whether the capability table preserves exactly the previous
  decisions for `claude-code`, `codex-cli` and the `mock-*` harnesses, and what happens for an
  unknown harness.
- **Data integrity and retries**: can the new `_call_agent` path record a call twice, lose a
  result, mark a successful call failed, swallow `GitError`/`ConflictError` semantics, or
  create unbounded retries in another way? Is `cancelled` still distinguished from `failed`?
  Is the reviewer checkout always removed? Can a failed review ever count for the gate?
- **Module structure**: missing/duplicated methods after the mixin split, circular imports,
  names a mixin uses that no class in the MRO provides.
- **Tests**: are the new tests meaningful (would they fail without the fix)? Hidden coverage
  loss (removed tests, changed `loopback`/`git_transport` marker assignments, weakened
  assertions)?
- **Documentation** accuracy versus the code.

## Evidence provided by the implementer (verify where you can)

- Baseline before the range: environment A 508 passed / 28 skipped, B 211 passed.
- Results on the final HEAD: see `docs/evidence/quality-20261029/README.md` (if present in
  this checkout) – treat as claims.

## Report format

Start with `VERDICT: APPROVED` or `VERDICT: CHANGES_REQUESTED`, then `REVIEWED_SHA: <sha>`,
then `CONTEXT_COMPLETE: true|false` (false if you could not inspect something relevant; say
what). Then findings, each with severity (critical/high/medium/low/info), file:line, a
concrete failure scenario and a suggested fix. Approve only if there is no critical, high or
medium finding. Finish with what you checked and what you could not check.
