VERDICT: CHANGES_REQUESTED  
REVIEWED_SHA: 030bc5f6e5b2ae6db5c3eed35b9cb8c457002d04  
CONTEXT_COMPLETE: true

Reviewed the complete single-commit range `1d54fde7c5f29f7967943b9266097313ce344a2a..HEAD` and relevant callers.

1. **Medium — A tick admitted before takeover can still close the successor’s live call.**  
   [scheduler.py:405](C:/Users/Darts/aq1r/src/aido/engine/scheduler.py:405), [worker_step.py:278](C:/Users/Darts/aq1r/src/aido/engine/worker_step.py:278), [evidence.py:139](C:/Users/Darts/aq1r/src/aido/storage/evidence.py:139)

   Process A passes `holds_lease()`, then pauses before reading the run. Its lease expires; B acquires it and starts a worker call. When A resumes, it reads B’s `running` call and marks it `interrupted`. The conditional update checks status but does not check scheduler ownership.

   Reproduced with original scheduling/storage methods, in-memory SQLite and a controlled takeover. Even with A’s cancellation event already set by failed `_renew`, A interrupted B’s call record and incremented the task’s technical retries while B still owned the lease.

   **Fix:** validate the expected scheduler owner/fencing token inside the same transaction that interrupts the call; reject stale cleanup without applying retry changes. Add a regression covering takeover **after** tick admission. Another separate ownership check leaves a race.

   The previous medium finding is therefore only partially resolved. This residual requires correction now because it reaches the successor’s evidence and shared task state.

2. **Low — `run_until_idle` silently returns when its unrenewed lease expires.**  
   [service.py:104](C:/Users/Darts/aq1r/src/aido/engine/service.py:104), [service.py:157](C:/Users/Darts/aq1r/src/aido/engine/service.py:157)

   This driver acquires once and starts no heartbeat. After a step exceeds the 90-second TTL—or several steps cumulatively exceed it—the new predicate rejects subsequent work, and the driver reports idle.

   A deterministic clock probe returned after one simulated 91-second step, leaving the task `testing` and run `running`, with no competing scheduler.

   **Fix:** maintain renewal and cancellation for the synchronous driver throughout execution and distinguish lease loss from idle. Current `aido scheduler` and `aido serve` use `start()`, so this finding concerns the synchronous helper.

Other checks:

- Completed-call overwrite protection and restored `MAX_TITLE` import work.
- Normal renewal passes the ownership predicate. Whole-second expiry truncation shortens TTL by less than one second and matches acquisition’s expiry comparison.
- Renewal cancellation records the old call as `cancelled`; its handling leaves the successor’s call and run unchanged. Clearing `_cancel` is harmless when the following ownership check rejects the stale service.
- The orphan `ConflictError` path re-reads calls next tick; a completed call resolves the conflict without a persistent retry loop.
- Inspected CLI/server wiring, web scheduler status and updater lease checks; found no additional regression there.
- Added tests are deterministic and meaningful, but omit the two scenarios above. No marker changes.

Verification: memory-only probes on Windows/Python 3.13.16; Ruff check passed, format check passed for 107 files, and range `git diff --check` passed. Used the parent checkout’s existing venv. Pytest and real multiprocess/suspension tests were not run under the read-only/no-network constraint. No files or refs were changed; HEAD and clean worktree status remained unchanged.