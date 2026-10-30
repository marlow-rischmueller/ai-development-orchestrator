VERDICT: CHANGES_REQUESTED
REVIEWED_SHA: f1fac6c94f9d401851103367bb47ad5e21561f35
CONTEXT_COMPLETE: true

Reviewed the requested `3dfa19a..HEAD` diff, all eight affected tasks’ statements, references and hidden tests, and supporting fixture/scoring paths. Five W1 findings are fixed; four remain partially fixed.

| W1 | Status | Evidence |
|---|---|---|
| 1 — ZIP destination links | FIXED | `H5/reference/taskhub/attachments.py:54,73` checks resolved containment before extraction and publication. The new hidden test checks that neither an outside file nor `ok.txt` appears. |
| 2 — Export field types | FIXED | `H4/reference/taskhub/export.py:65` validates fields without coercion before insertion. Correctly checksummed malformed entries are tested. |
| 3 — Lost `last_error` | FIXED | `H4/reference/taskhub/export.py:33,84` serializes and reconstructs every field. Roundtrip tests compare complete tasks containing `"boom"`. |
| 4 — Export failure injection | PARTIALLY FIXED | Checksum calculation is excluded, but failure still targets serialization rather than actual writing. Valid serializers can also miss the injected failure. See finding 1. |
| 5 — Process concurrency | PARTIALLY FIXED | Separate-process tests now exist, but their release marker does not wait for child readiness. Cleanup also remains incomplete on failure. See findings 2 and 6. |
| 6 — Finite timeout | FIXED | Both variants require finiteness; the reference uses `math.isfinite`, and hidden tests include both infinities. |
| 7 — Malformed Base64 cursor | FIXED | Alphabet validation and canonical re-encoding reject the reported mutation. Hidden tests now mutate generated cursors. |
| 8 — Retry test contracts | PARTIALLY FIXED | Exception assertions are relaxed, and two clock import forms are supported. Aliased function imports still fail despite correct behavior. See finding 3. |
| 9 — Database-side event selection | PARTIALLY FIXED | SQL tracing rejects the original load-all implementation, but imposes undeclared SQL spelling and connection-lookup requirements. See finding 4. |

Open and new findings:

1. **Medium — Export test still confuses encoding failure with write failure (W1-4).**
   Location: [test_hidden_export.py:45](/C:/Users/Darts/aq1t/benchmarks/ollama/suites/worker-v2/tasks/W2-H4-atomic-export/hidden_tests/test_hidden_export.py:45).
   Scenario: an incorrect implementation can serialize with `json.dumps(document, indent=1)` before opening the destination. The injected exception then preserves the old file without testing atomic writing. Conversely, a correct atomic implementation using default `json.dumps(document)` can produce one encoder chunk, never reaching chunk five, and fail the expected-exception assertion.
   Fix: establish a documented I/O fault-injection boundary and inject failure during writing or publication, independently of serialization strategy.

2. **Medium — Subprocess tests do not establish simultaneous contention (W1-5).**
   Locations: [test_hidden_lease.py:117](/C:/Users/Darts/aq1t/benchmarks/ollama/suites/worker-v2/tasks/W2-H1-lease-fencing/hidden_tests/test_hidden_lease.py:117), [test_hidden_claim.py:142](/C:/Users/Darts/aq1t/benchmarks/ollama/suites/worker-v2/tasks/W2-H2-claim-cap/hidden_tests/test_hidden_claim.py:142).
   Scenario: the parent publishes `go` immediately after spawning. Children perform imports and database initialization before checking it. One child can finish its acquisitions or claims before others become ready, allowing process-unsafe code to pass without overlapping calls.
   Fix: require a readiness acknowledgement from every initialized child before releasing a shared start gate, with bounded waits.

3. **Medium — Retry clock testing still depends on import spelling (W1-8).**
   Location: [test_hidden_retry_scheduling.py:55](/C:/Users/Darts/aq1t/benchmarks/ollama/suites/worker-v2/tasks/W2-M6-retry-scheduling/hidden_tests/test_hidden_retry_scheduling.py:55).
   Scenario: `from time import time as clock`, followed by `clock()` inside `next_ready`, reads current time correctly on every call. Neither monkeypatch replaces that binding, so the first readiness assertion fails. Neither statement requires the identifier `time`.
   Fix: declare a clock-testing seam in both variants, or test current-time behavior without relying on the implementation’s imported identifier.

4. **Medium — Event-feed SQL test rejects correct alternatives (W1-9).**
   Location: [test_hidden_event_feed.py:71](/C:/Users/Darts/aq1t/benchmarks/ollama/suites/worker-v2/tasks/W2-M5-event-feed/hidden_tests/test_hidden_event_feed.py:71).
   Scenario: a bounded query using `FROM "events"` performs selection entirely in SQLite but fails the literal `"from events"` search. A connection function imported before monkeypatching `sqlite3.connect` also escapes tracing. These choices are not prohibited by either statement.
   Fix: instrument an established database boundary and verify bounded selection without requiring particular SQL whitespace, quoting or import spelling.

5. **Medium — Export goal omits the nonempty-ID requirement (new).**
   Locations: [goal.md:16](/C:/Users/Darts/aq1t/benchmarks/ollama/suites/worker-v2/tasks/W2-H4-atomic-export/goal.md:16), [test_hidden_export.py:67](/C:/Users/Darts/aq1t/benchmarks/ollama/suites/worker-v2/tasks/W2-H4-atomic-export/hidden_tests/test_hidden_export.py:67).
   Scenario: the goal requires text fields with appropriate types, but does not require a nonempty `id`. The hidden test rejects `id=""`; only the detailed variant states this constraint. An empty string satisfies the stated text type.
   Fix: explicitly require a nonempty text ID in the goal variant.

6. **Low — Child cleanup is incomplete on failure (new).**
   Locations: [test_hidden_claim.py:144](/C:/Users/Darts/aq1t/benchmarks/ollama/suites/worker-v2/tasks/W2-H2-claim-cap/hidden_tests/test_hidden_claim.py:144), [test_hidden_lease.py:110](/C:/Users/Darts/aq1t/benchmarks/ollama/suites/worker-v2/tasks/W2-H1-lease-fencing/hidden_tests/test_hidden_lease.py:110).
   Scenario: the claim helper asserts inside its collection loop, leaving remaining children uncollected after an early failure. Both helpers can also leave already-started children waiting indefinitely if spawning or publishing `go` raises.
   Fix: retain every started process and terminate/reap outstanding children in `finally`; bound child gate waits.

The worker stage 2 suite (`ac497a7` plus fixes) is therefore **not approved**. The affected references show the targeted implementation fixes, but remaining hidden-test fairness and contention gaps can misclassify submissions.

Read-only verification: Python 3.13.16 parsed 67 Python files without importing or executing them; the scoped `git diff --check` passed. A separate standard-library check confirmed default one-shot JSON encoding can yield one chunk. Suite 1.0 task/fixture files are unchanged from `ac497a7`.

No reference or hidden-test code, pytest, self-check, model, server or AIDO instance was executed. Runtime results and Windows locking/link behavior remain unverified. Documented symlink skips and unmeasured paired difficulty are accepted limitations. No network access or file modifications occurred; HEAD remained unchanged and the checkout clean.