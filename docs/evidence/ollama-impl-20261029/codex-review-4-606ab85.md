VERDICT: CHANGES_REQUESTED
REVIEWED_SHA: 606ab8515085516b0d5fed27b21c94785c450a8b
CONTEXT_COMPLETE: true

`git rev-parse HEAD` returned the SHA above. Fix verification covers `7500706..606ab85`; the overall verdict covers `8b1fdf5..606ab85`.

| Finding | Status | Evidence |
|---|---|---|
| R2-1 High: credential refusal | **PARTIALLY FIXED** | Semicolon and CRLF examples are detected. A common `&&`-terminated assignment still reaches generation; details below. [adapter.py:100](/C:/Users/Darts/aorv/src/aido/agents/ollama/adapter.py:100) |
| R2-5 Medium: runner serialization | **FIXED** | One shared `runner.lock` replaces endpoint-derived names, eliminating equivalent-endpoint spelling bypasses. The lock covers the campaign run. [campaign.py:716](/C:/Users/Darts/aorv/benchmarks/ollama/aidobench/campaign.py:716) |
| R2-6 Medium: shared deadline | **FIXED** | Connection establishment runs under the monitored deadline; expired connections cannot send, and late answers are rejected. Both cases passed in-memory probes. [client.py:116](/C:/Users/Darts/aorv/src/aido/agents/ollama/client.py:116) |
| R3-1 Medium: assessment-import coordination | **FIXED** | The CLI holds `DataGate.operation()` throughout import and handles coordination refusal. Simulated admission/refusal probes confirmed publication occurs only inside the lease. [cli.py:68](/C:/Users/Darts/aorv/src/aido/cli.py:68) |

1. **R2-1 — High: shell credential assignments followed by `&&` still reach prompts.**
   [adapter.py:100](/C:/Users/Darts/aorv/src/aido/agents/ollama/adapter.py:100)

   `contains_secret("export DB_PASSWORD=ordinary-private-password && python app.py")` returns `False`. Calling `generate()` with this synthetic text transmitted the unchanged prompt to the fake chat transport. Such assignments commonly occur in selected shell files or task text; the existing handoff scrubber detects this same assignment.

   **Fix:** recognize shell command separators and inline environment assignments while retaining variable-reference exclusions. Share assignment detection with the scrubber and add regressions.

2. **R4-1 — Medium, new: an abandoned connection worker can send after cancellation returns.**
   [client.py:120](/C:/Users/Darts/aorv/src/aido/agents/ollama/client.py:120), [client.py:137](/C:/Users/Darts/aorv/src/aido/agents/ollama/client.py:137)

   When cancellation occurs during DNS/connection establishment, the caller closes the connection, waits 0.5 seconds and returns `OllamaCancelled`. The worker can subsequently finish connecting before the deadline. It checks only the deadline, then sends the request despite cancellation.

   A controlled fake-connection probe reproduced this order: **caller returned cancelled → request sent**. Generation can therefore begin after Stop-now is acknowledged, potentially overlapping a resumed call.

   **Fix:** check cancellation/abandonment after connecting and immediately before sending, and close late-created connections in the worker’s `finally` block. Add a regression that releases a pending connection after cancellation has returned.

Checked the required context, both ranges, adapter/edit boundaries, gate qualification and callers, waiting/recovery, API/DOM changes, benchmark storage/GPU/adaptive/export paths, and test-marker changes.

Validation used Windows/Python **3.13.16**, the existing main-checkout venv, and this detached review checkout:

- Ruff lint passed; formatting check: **118 files already formatted**.
- Both range-specific `git diff --check` commands passed.
- **15 selected test functions passed** by direct invocation, plus the in-memory probes described above.

I did not run pytest, real filesystem/concurrency/share-failure tests, network requests, models, servers or AIDO. The documented limitations were excluded as findings. No files or refs were modified; HEAD remained unchanged and the worktree remained clean.