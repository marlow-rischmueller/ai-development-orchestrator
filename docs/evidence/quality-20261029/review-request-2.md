# Independent follow-up review request – quality phase 1 (29.10.2026)

You are an independent code reviewer for the AIDO repository. You did not write these
changes. Read-only: do not modify files, commit, use the network or call paid APIs.

## Scope

- Range: `8f5083467da86c12b9478b49d1bf599905e9b7af..HEAD` (name `git rev-parse HEAD` in
  your report). Two commits:
  1. `fix: do not tell reviewers and planners without file access to read files`
     (`src/aido/agents/prompts.py`, tests).
  2. `fix: close the remaining gaps found by the independent review` – answers the previous
     review of `f0bfadf..8f50834` (report below).
- Also re-check, in the context of the new code, that the previous findings are resolved
  or that the stated reason for declining finding 3 is sound.

## Previous review (of 8f50834)

1. medium – a failing clean-up (`return_messages`) in `WorkerSteps._call_agent` replaced the
   classified failure; the call stayed `running`; later ticks could start another call.
2. medium – names importable before the split from `aido.engine.scheduler` /
   `aido.storage.engine` (e.g. `SELF_TEST_COMMAND`, `SELF_TEST_ENV`, `MAX_PLAUSIBLE_RESET`,
   `_reload_wanted`, `MAX_TEXT`) were no longer importable; a test import was moved.
3. low – an adapter's `ConflictError` is converted into `AgentError(TOOL_CRASH)` instead of
   reaching `tick`'s concurrent-change handler. Implementer's position: declined, because
   `tick` would only log it and the next tick would start the agent again without any limit;
   the bounded technical retry is the safer behaviour, and store CAS conflicts after the call
   (the case `tick` handles) are outside the wrapper.
4. low – `docs/README.md` reversed the specification's precedence.

## Focus

- `_close_orphaned_calls`: can it ever close a call that is really still executing (think of
  the scheduler service, its watcher thread, planning threads, a second process, recovery at
  lease acquisition, `stop now`)? Can it block a task forever or loop? Is a `done` call ever
  affected? Interaction with `_review_step`'s handling of `called`/`existing` counts.
- Ordering in `_call_agent`: finish first, then clean-up; exception chaining; `GitError`.
- The prompt change: does any agent with file access lose instructions; does any agent
  without file access still get contradictory instructions?
- Re-exports: anything still missing that external code or tests imported before
  `f0bfadf`? Private helpers are intentionally not all re-exported – judge whether that is
  acceptable.

## Report format

`VERDICT: APPROVED` or `VERDICT: CHANGES_REQUESTED`, `REVIEWED_SHA: <sha>`,
`CONTEXT_COMPLETE: true|false` (+ what was missing), then findings with severity, file:line,
failure scenario and fix. Approve only without critical/high/medium findings. State what you
checked and what you could not check.
