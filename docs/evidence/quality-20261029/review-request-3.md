# Independent follow-up review request 3 – quality phase 1 (29.10.2026)

You are an independent code reviewer for the AIDO repository. You did not write these
changes. Read-only: do not modify files, commit, use the network or call paid APIs.

## Scope

Range `1d54fde7c5f29f7967943b9266097313ce344a2a..HEAD` (one commit: `fix: fence scheduler
steps by the lease and close orphans conditionally`). Name `git rev-parse HEAD`.

It answers your previous review of `8f50834..1d54fde`:

1. medium – `_close_orphaned_calls` could interrupt a live call of another scheduler process
   after a lease takeover, and its unconditional update could overwrite `done`.
2. low – `MAX_TITLE` was no longer importable from `aido.storage.engine`.

## Focus

- `SchedulerService.lease_is_mine`, `_renew`, the `holds_lease` parameter of
  `Orchestrator.tick` and `EvidenceRecords.interrupt_call`: is the previous finding resolved?
  Can a lease holder now be wrongly fenced (false negatives after a normal renewal, clock
  precision of `expires_at`, `run_until_idle`, CLI `aido scheduler`, `aido serve`, the web
  API's scheduler status, the updater's lease checks in `updater/service.py`)?
- Does cancelling the running step on a failed renewal behave correctly
  (`_cancel` cleared per run in `_tick_all`; cancelled calls are recorded `cancelled`, the
  step is repeated by the new holder)? Any path where the cancel stops a call of the *new*
  holder or loops?
- `ConflictError` from `_close_orphaned_calls`: bounded? (`tick` logs it; the next tick
  re-reads the calls.)
- The implementer states that a step already in flight when the lease is lost can still
  finish its own writes (pre-existing, outside this range). Judge whether that residual risk
  is acceptable to document or must be fixed now.
- Tests: meaningful, deterministic, no marker changes.

## Report format

`VERDICT: APPROVED` or `VERDICT: CHANGES_REQUESTED`, `REVIEWED_SHA: <sha>`,
`CONTEXT_COMPLETE: true|false` (+ what was missing), then findings with severity, file:line,
failure scenario and fix. Approve only without critical/high/medium findings. State what you
checked and what you could not check.
