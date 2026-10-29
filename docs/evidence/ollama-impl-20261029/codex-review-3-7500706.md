VERDICT: CHANGES_REQUESTED
REVIEWED_SHA: 7500706931b756a49474fc2c877a9a5624772a91
CONTEXT_COMPLETE: true

`git rev-parse HEAD` returned the SHA above. Overall verdict covers `8b1fdf5..7500706`; fix verification covers `72b0c03..7500706`.

| Finding | Status | Evidence |
|---|---|---|
| R2-1 High: credential refusal | **PARTIALLY FIXED** | Both reported examples are detected. Semicolon-terminated assignments still reach generation; details below. |
| R2-2 Medium: partial edits | **FIXED** | Outputs are encoded before mutation; file/directory conversions are rejected; restoration runs backwards and reports failures. Both original scenarios were rejected without mutation in memory-backed probes. [edits.py:162](/C:/Users/Darts/aorv/src/aido/agents/ollama/edits.py:162) |
| R2-3 Medium: retroactive qualification | **FIXED** | Reviews persist a profile fingerprint; qualification compares against the assessed defaults. A fake-transport probe confirmed that restoring defaults does not qualify the earlier overridden review. [adapter.py:302](/C:/Users/Darts/aorv/src/aido/agents/ollama/adapter.py:302), [assessments.py:149](/C:/Users/Darts/aorv/src/aido/agents/ollama/assessments.py:149) |
| R2-4 Medium: contradictory PASS | **FIXED** | PASS requires `objective_passed == cases`; invalid counts are rejected. The reported contradiction was rejected in a probe. [assessments.py:77](/C:/Users/Darts/aorv/src/aido/agents/ollama/assessments.py:77) |
| R2-5 Medium: runner serialization | **PARTIALLY FIXED** | Different spool roots now share a lock for identical endpoint strings. Equivalent endpoint spellings still bypass it. |
| R2-6 Medium: shared deadline | **PARTIALLY FIXED** | Metadata requests receive the remaining budget, and connection socket timeouts are reduced. Synchronous connection establishment and late-result acceptance still escape enforcement. |
| R2-7 Medium: metadata recovery | **FIXED** | Recovery scans campaign metadata, summaries and cases; newly spooled derived state is separate. An in-memory scan recovered four unindexed immutable records while excluding derived/local files. [store.py:251](/C:/Users/Darts/aorv/benchmarks/ollama/aidobench/store.py:251) |
| R2-8 Medium: task-version reuse | **FIXED** | Hash mismatches return `OTHER_TASK_VERSION`, prevent advancement and are excluded from export; originating campaigns are retained. Confirmed with an in-memory runner/export probe. [campaign.py:377](/C:/Users/Darts/aorv/benchmarks/ollama/aidobench/campaign.py:377), [review.py:252](/C:/Users/Darts/aorv/benchmarks/ollama/aidobench/review.py:252) |

The remaining findings are:

1. **R2-1 — High: shell-style credential assignments still reach prompts.**
   [adapter.py:100](/C:/Users/Darts/aorv/src/aido/agents/ollama/adapter.py:100)
   `contains_secret("export DB_PASSWORD=ordinary-private-password;")` returns `False`. A probe through `generate()` transmitted that text to the fake chat transport. Such a line can occur in selected `.sh` files or task text. The unquoted pattern excludes semicolons but requires the value to end at a comment or line ending.
   **Fix:** recognize assignment terminators such as semicolons and normalize line endings; share assignment parsing with the handoff scrubber. Add regression cases for these forms.

2. **R2-5 — Medium: equivalent endpoints acquire different runner locks.**
   [campaign.py:725](/C:/Users/Darts/aorv/benchmarks/ollama/aidobench/campaign.py:725)
   Lock names hash the endpoint string literally. Accepted endpoints `http://GPU-PC:11434` and `http://gpu-pc:11434` produce different keys. So do the same numeric address with ports `11434` and `011434`. Two runners on the same computer can therefore overlap preparation/generation against the same GPU server.
   **Fix:** use a shared GPU-resource identity independent of URL spelling, or one local runner lock. Canonicalize host and port representations.

3. **R2-6 — Medium: connection establishment can exceed the deadline and return success.**
   [client.py:109](/C:/Users/Darts/aorv/src/aido/agents/ollama/client.py:109), [client.py:136](/C:/Users/Darts/aorv/src/aido/agents/ollama/client.py:136)
   `connect()` remains synchronous before the monitored thread. Python resolves DNS before applying socket connection timeouts. After connection returns, expired deadlines do not prevent sending, and completed results bypass the timeout check. An in-memory connection probe simulated 40 seconds connecting plus 20 seconds responding and returned HTTP 200 under a 30-second budget.
   **Fix:** monitor connection establishment under the same cancellable deadline, check expiry before sending, and reject completion after expiry.

The broader branch review found one additional defect:

4. **R3-1 — Medium: assessment import bypasses update coordination.** *Predates the round-3 delta.*
   [assessments.py:101](/C:/Users/Darts/aorv/src/aido/agents/ollama/assessments.py:101), [cli.py:64](/C:/Users/Darts/aorv/src/aido/cli.py:64)
   `aido ollama import-assessments` replaces safety-relevant runtime data without acquiring `DataGate.operation()`. It can write during closed maintenance or exclusive snapshot/restore, contrary to SECURITY §21. A virtual-filesystem probe confirmed replacement without any DataGate access.
   **Fix:** hold the data directory’s shared operation lease throughout publication and report coordination refusal through the CLI.

Checked: required documents, both ranges, adapter/edit boundaries, qualification and gate callers, waiting/recovery, API/DOM changes, benchmark ledger/GPU/adaptive/export/storage paths, and test-marker changes.

Validation on Windows/Python 3.13.16 using the main checkout’s existing venv:

- Ruff lint passed; format check: **118 files already formatted**.
- Both range-specific `git diff --check` commands passed.
- **13 pure test functions passed** by direct invocation, plus the in-memory probes described above.

I did not run pytest, filesystem mutation tests, real concurrency/DNS/share-failure tests, network requests, models, servers or AIDO. Files and refs remained unchanged; the worktree remained clean. The documented limitations were not counted as findings.