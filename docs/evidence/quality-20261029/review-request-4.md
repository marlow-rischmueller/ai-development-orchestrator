# Independent follow-up review request 4 – quality phase 1 (29.10.2026)

You are an independent code reviewer for the AIDO repository. You did not write these
changes. Read-only: do not modify files, commit, use the network or call paid APIs.

## Scope

Range `030bc5f6e5b2ae6db5c3eed35b9cb8c457002d04..HEAD` (one commit: `fix: check lease
ownership in the same transaction as orphan clean-up`). Name `git rev-parse HEAD`.

It answers your previous review of `1d54fde..030bc5f`:

1. medium – a tick admitted before a lease takeover could still close the successor's live
   call (ownership not checked in the same transaction) and count a technical retry.
2. low – `run_until_idle` had no heartbeat and reported "idle" after losing the lease.

## Focus

- `EvidenceRecords.interrupt_call(..., lease=...)`, `EngineStore.lease_held`,
  `Orchestrator.tick(..., lease=...)`/`_tick_lease`, `SchedulerService._tick_all`,
  `run_until_idle` with the `_watch(stop)` heartbeat: are both findings resolved?
- Any new problem: `_tick_lease` left set after an exception (it is reset in `finally`);
  `_watch` now starting `last_renewal` at the current time (first renewal after 15 s instead
  of immediately); the sync heartbeat thread and `STOP_NOW` cancellation; tests that call
  `tick` directly without a lease (behaviour unchanged there).
- Residual risk the implementer documents and does not fix here: a step that is already in
  flight when the lease is lost can still finish its own writes (e.g. commit, transitions)
  until the heartbeat cancels it (≤ 15 s + call shutdown). Full fencing would need an
  ownership check in every write transaction. Is documenting this acceptable for this
  phase, or is it a blocking problem *introduced or worsened by this range*?

## Report format

`VERDICT: APPROVED` or `VERDICT: CHANGES_REQUESTED`, `REVIEWED_SHA: <sha>`,
`CONTEXT_COMPLETE: true|false` (+ what was missing), then findings with severity, file:line,
failure scenario and fix. Approve only without critical/high/medium findings. State what you
checked and what you could not check.
