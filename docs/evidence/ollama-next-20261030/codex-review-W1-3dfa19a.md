VERDICT: CHANGES_REQUESTED
REVIEWED_SHA: `3dfa19a43a1622d5a3a76cc5b7f0d7b7c893d065`
CONTEXT_COMPLETE: true

Reviewed commit `ac497a75ce787b534f884ccedb762bf43542891f` in the requested W1 scope. Those files are unchanged at checkout HEAD. Findings below are based on static inspection.

1. **High — ZIP reference permits writes outside the destination through existing links.**
   Location: [attachments.py:69](/C:/Users/Darts/aq1t/benchmarks/ollama/suites/worker-v2/tasks/W2-H5-safe-zip/reference/taskhub/attachments.py:69).
   Scenario: `dest/link` is a junction or directory symlink pointing outside `dest`; the archive contains `link/new.txt`. The lexical name checks pass, the nonexistent final file passes `exists()`, and publication follows the link outside. Hidden tests cover links inside archives, but omit existing destination links.
   Fix: validate resolved destination containment before writing and publication, reject escaping links/junctions, and add a test proving no outside file appears.

2. **Medium — export reference accepts invalid field types.**
   Location: [export.py:54](/C:/Users/Darts/aq1t/benchmarks/ollama/suites/worker-v2/tasks/W2-H4-atomic-export/reference/taskhub/export.py:54).
   Scenario: correctly checksummed entries containing `priority="3"`, `attempts=True`, numeric titles, or `depends_on="ab"` are silently converted rather than rejected. Both statements require invalid entries to raise `ExportError`; hidden tests never exercise malformed entries with valid checksums.
   Fix: validate field types before constructing `Task`, and test correctly checksummed malformed entries with an unchanged destination database.

3. **Medium — export round trips lose `last_error`.**
   Location: [export.py:35](/C:/Users/Darts/aq1t/benchmarks/ollama/suites/worker-v2/tasks/W2-H4-atomic-export/reference/taskhub/export.py:35).
   Scenario: export a failed task with `last_error="boom"` and import it. `task_out` omits that field, and reconstruction defaults it to `""`. This contradicts preservation of all fields. The test named `test_roundtrip_keeps_every_field` omits this field too.
   Fix: serialize and restore every task field; compare a complete task containing a nonempty error after round trip.

4. **Medium — atomic-export failure test can pass without exercising writing and rejects valid serializer alternatives.**
   Location: [test_hidden_export.py:42](/C:/Users/Darts/aq1t/benchmarks/ollama/suites/worker-v2/tasks/W2-H4-atomic-export/hidden_tests/test_hidden_export.py:42).
   Scenario: patching both `json.dump` and `json.dumps` makes the reference fail during checksum calculation, before opening any output file. A broken implementation that calculates its checksum first and then writes directly to the destination could pass this test. Conversely, a correct implementation using `JSONEncoder` can avoid both patched functions and fail the expected-exception assertion. Neither statement mandates those serializer functions.
   Fix: inject failure at the actual write/publication boundary after checksum calculation, and verify old content and temporary-file cleanup without prescribing a serializer.

5. **Medium — concurrency tests omit the required process boundary.**
   Locations: [test_hidden_lease.py:67](/C:/Users/Darts/aq1t/benchmarks/ollama/suites/worker-v2/tasks/W2-H1-lease-fencing/hidden_tests/test_hidden_lease.py:67), [test_hidden_claim.py:17](/C:/Users/Darts/aq1t/benchmarks/ollama/suites/worker-v2/tasks/W2-H2-claim-cap/hidden_tests/test_hidden_claim.py:17).
   Scenario: both tasks explicitly require safety across processes, but all concurrent callers are threads in one process. A module-level `threading.Lock` around separate read/write operations can satisfy these tests while failing with independent worker processes.
   Fix: add Windows-compatible subprocess contention tests against the same temporary database, with synchronized starts, bounded waits, captured errors, and explicit child cleanup.

6. **Medium — finite-timeout requirement differs between variants and is absent from reference enforcement.**
   Location: [config.py:36](/C:/Users/Darts/aq1t/benchmarks/ollama/suites/worker-v2/tasks/W2-E5-config-validation/reference/taskhub/config.py:36).
   Scenario: `load({"timeout_seconds": float("inf")})` is accepted. The detailed statement explicitly requires a finite value; the goal statement only says a number greater than zero. Hidden tests include NaN but omit infinity, allowing the noncompliant reference to pass.
   Fix: state finiteness in both variants, enforce it, and add infinity cases to the hidden tests.

7. **Medium — cursor reference accepts malformed Base64 wrapped around a valid cursor.**
   Location: [api.py:63](/C:/Users/Darts/aq1t/benchmarks/ollama/suites/worker-v2/tasks/W2-M3-cursor-pagination/reference/taskhub/api.py:63).
   Scenario: inserting four `!` characters into a generated cursor preserves its padding calculation; permissive Base64 decoding discards them and accepts the original payload. Both statements require malformed/manipulated cursors to return 400. The hidden malformed-cursor cases do not mutate a valid cursor this way.
   Fix: validate the encoding alphabet and padding strictly, and add mutations of actual generated cursors.

8. **Medium — retry tests impose contracts absent from the goal statement.**
   Locations: [test_hidden_retry_scheduling.py:50](/C:/Users/Darts/aq1t/benchmarks/ollama/suites/worker-v2/tasks/W2-M6-retry-scheduling/hidden_tests/test_hidden_retry_scheduling.py:50), [test_hidden_retry_scheduling.py:58](/C:/Users/Darts/aq1t/benchmarks/ollama/suites/worker-v2/tasks/W2-M6-retry-scheduling/hidden_tests/test_hidden_retry_scheduling.py:58).
   Scenario: the goal requires an error without mutation for a nonrunning task, but the test accepts only `Conflict` or `InvalidTransition`. A suitable `ValueError` fails. The clock test also assumes lookup through `time.time`; a correct implementation using `from time import time` still reads the current time on each call but misses that monkeypatch.
   Fix: specify required exception types in both statements or relax the assertion; establish a clock-testing contract that does not accidentally prescribe import style.

9. **Medium — event-feed tests do not enforce database-side selection.**
   Location: [test_hidden_event_feed.py:34](/C:/Users/Darts/aq1t/benchmarks/ollama/suites/worker-v2/tasks/W2-M5-event-feed/hidden_tests/test_hidden_event_feed.py:34).
   Scenario: an implementation can load every event with `Store.events()` and filter/slice in Python while satisfying all hidden assertions. Both statements explicitly prohibit loading all events for selection.
   Fix: add verification of bounded database selection without requiring a particular new helper name.

Checked all 18 goal/detailed statements, hidden tests, references, task definitions, fixture files, and both overlays, plus the scoped tooling changes and supporting scoring/execution paths. Hidden fixtures are self-contained and do not require `conftest`. The overlays contain only the intended backoff and paging changes.

The nine pairs match their declared difficulty/family. Assignment gives each of the two model positions every task once, with three goal and three detailed tasks per difficulty and opposite variants across models. Equal empirical difficulty remains unestablished. `summarize` handles `None` as unscored and makes no significance claim. The trusted self-check CLI accepts only suite references; the model-answer CLI retains verified sandbox execution with no host fallback.

Read-only verification: 70 Python files parsed successfully without execution; `git diff --check ac497a7^ ac497a7` passed. Suite 1.0 remains 20 tasks with digest `8dc9e2ca344bcacb84e4bc4cdf0f2040a55c2b7f0daef27574f0fdbc430c60ff`.

No reference or hidden-test code, pytest, self-check, model, server, or AIDO instance was executed. Windows locking/link behavior and actual test results therefore remain unverified. No network access or file modifications occurred; the checkout remains clean.