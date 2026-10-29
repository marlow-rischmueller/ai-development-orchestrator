VERDICT: CHANGES_REQUESTED  
REVIEWED_SHA: 1d54fde7c5f29f7967943b9266097313ce344a2a  
CONTEXT_COMPLETE: true

Reviewed `8f5083467da86c12b9478b49d1bf599905e9b7af..HEAD`, including the scheduler, watcher, recovery, planning, storage and review-control paths.

1. **medium — `_close_orphaned_calls` can interrupt a live call and overwrite `done`.**  
   [worker_step.py:270](C:/Users/Darts/aq1r/src/aido/engine/worker_step.py:270)

   With two already-running scheduler services, A can lose its lease during a long step after heartbeat failures or process suspension. B acquires the expired lease, recovers and starts a call for another run. When A resumes, `_tick_all` continues to that run without checking lease ownership again. The new helper then marks B’s executing call `interrupted` and triggers a technical retry or task blocking.

   Additionally, the helper acts on a previously read snapshot. If B finishes between that read and `finish_agent_call`, the unconditional update overwrites `done` with `interrupted`, undermining idempotency.

   Both interleavings were reproduced using extracted production methods and in-memory boundaries. The underlying lease-fencing weakness predates this range, but the new helper relies on its absence.

   **Fix:** fence further steps and mutations after lease loss, establish that a call has actually stopped before classifying it as orphaned, and perform the status transition atomically with a `status='running'` condition. Add coverage for takeover during an existing `_tick_all` iteration and completion between snapshot and update.

2. **low — explicit-import compatibility remains incomplete for `MAX_TITLE`.**  
   [storage/engine.py:40](C:/Users/Darts/aq1r/src/aido/storage/engine.py:40)

   Before the split, this module defined public constant `MAX_TITLE = 200`; it remains absent. External `from aido.storage.engine import MAX_TITLE` therefore fails. Its deliberate removal as unused explains the change but does not preserve compatibility. No current repository consumer was found, hence low severity.

   **Fix:** restore the constant at its previous import path and include it in the compatibility check.

The previous findings were rechecked:

- **1:** finish-before-clean-up ordering fixes the reported exception replacement. Original `AgentError` and `GitError` objects survive; unexpected exceptions retain their cause. The orphan fallback has finding 1 above.
- **2:** the previously named imports are restored. Omitting private helpers and incidental transitive imports is acceptable; `MAX_TITLE` remains the public-declaration exception.
- **3:** declining the finding is sound: adapter-raised `ConflictError` takes bounded technical retries; post-call store conflicts remain outside the wrapper.
- **4:** documentation now correctly preserves specification precedence.

The prompt branches preserve file-reading instructions for agents with access and remove contradictory instructions for inline-only agents. In serial execution, orphan handling and `_review_step`’s `called`/`existing` counts showed no additional loop.

Validation: 21 targeted memory probes executed, seven changed Python files compiled in memory, and range `git diff --check` passed. These were **not pytest results**. The expected `.venv` is absent; global Python 3.13.16 lacks pytest, Ruff and pydantic. No full suite, real subprocess takeover test or live-agent validation was performed. No files were changed, and no network or paid APIs were used.