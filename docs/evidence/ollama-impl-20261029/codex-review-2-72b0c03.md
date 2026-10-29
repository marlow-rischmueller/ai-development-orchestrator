VERDICT: CHANGES_REQUESTED
REVIEWED_SHA: 72b0c039262a4511902643d46788eb4582d0bfee
CONTEXT_COMPLETE: true

`git rev-parse HEAD` returned the SHA above. This verdict covers `8b1fdf5..72b0c03`, including the fixes in `29d4ada..72b0c03` and status-report commit `148c266`.

Seven round-one findings are fixed; seven remain partially fixed.

| R1 finding | Status | Evidence |
|---|---|---|
| 1. Cloud aliases | FIXED | Runtime resolution now fetches `/api/show`, checks remote markers and refuses failed detail requests. [adapter.py:179](/C:/Users/Darts/aorv/src/aido/agents/ollama/adapter.py:179) |
| 2. Junction context escape | FIXED | Directory and file selection reject junctions/reparse points and resolved escapes; selected paths are checked again before reading. [adapter.py:430](/C:/Users/Darts/aorv/src/aido/agents/ollama/adapter.py:430) |
| 3. Credential refusal | PARTIALLY FIXED | Original examples and nested secret directories are blocked. Passphrases containing spaces and assignments with comments still escape detection; R2-1 below. |
| 4. Final GPU gate | PARTIALLY FIXED | Invalid final telemetry now prevents claiming/sending. Serialization remains specific to the configured spool directory; R2-5. [campaign.py:570](/C:/Users/Darts/aorv/benchmarks/ollama/aidobench/campaign.py:570) |
| 5. Invalid blind evaluations | FIXED | Validation checks code, evaluator, rubric, six bounded integer scores, overall formula and blocker cap. [review.py:129](/C:/Users/Darts/aorv/benchmarks/ollama/aidobench/review.py:129) |
| 6. Partial edit application | PARTIALLY FIXED | Conflicting writes are rejected and rollback was added, but encoding failures and file-to-directory rollback still leave changes; R2-2. |
| 7. Malformed assessments | PARTIALLY FIXED | Strict booleans and positive completed case counts are enforced. Contradictory objective evidence still qualifies; R2-4. |
| 8. Assessment scope | PARTIALLY FIXED | Qualification now requires the matching profile and all three difficulties. It does not bind the options actually used by the stored review; R2-3. |
| 9. Unknown GPU context | FIXED | Unknown/noninteger context, invalid sizes and VRAM exceeding size cannot yield `GPU_FULL`. [gpu.py:61](/C:/Users/Darts/aorv/benchmarks/ollama/aidobench/gpu.py:61) |
| 10. Incomplete adaptive stages | FIXED | `NOT_RUN` tasks remain in the stage and prevent advancement. [campaign.py:767](/C:/Users/Darts/aorv/benchmarks/ollama/aidobench/campaign.py:767) |
| 11. Maximum provider wait | FIXED | Event lookup paginates through the run. An in-memory probe found an outage start beyond event 5000 and correctly reached `needs_user`. [task_outcome.py:457](/C:/Users/Darts/aorv/src/aido/engine/task_outcome.py:457) |
| 12. Numeric public hosts | FIXED | Alternate numeric and hexadecimal single-label addresses are rejected. [client.py:76](/C:/Users/Darts/aorv/src/aido/agents/ollama/client.py:76) |
| 13. Request deadline | PARTIALLY FIXED | Body trickling and lock waiting are bounded, but connection establishment and model resolution fall outside the shared deadline; R2-6. |
| 14. Spool recovery | PARTIALLY FIXED | The scan recovers orphaned case records, but excludes other immutable records written through `put()`; R2-7. |

The remaining and new findings are:

1. **R2-1 — High: common credential assignments still reach prompts** *(residual R1-3).*
   [adapter.py:88](/C:/Users/Darts/aorv/src/aido/agents/ollama/adapter.py:88)
   `contains_secret()` returns `False` for both `DB_PASSWORD="correct horse battery staple"` and `DB_PASSWORD=ordinary-private-password # production value`. The existing handoff scrubber detects both. Selected source files or task text containing these assignments can therefore be transmitted. Reuse a shared assignment detector that handles quoted whitespace and trailing comments, with regression cases for both.

2. **R2-2 — Medium: rollback can leave modified or deleted files** *(residual R1-6).*
   [edits.py:181](/C:/Users/Darts/aorv/src/aido/agents/ollama/edits.py:181), [edits.py:207](/C:/Users/Darts/aorv/src/aido/agents/ollama/edits.py:207)
   Two in-memory filesystem probes reproduced failures:
   - A second write containing a lone surrogate raises uncaught `UnicodeEncodeError`, leaving the first file changed and the second truncated.
   - Deleting existing file `pkg`, creating `pkg/file.py`, then encountering a later write failure loses the original `pkg`. Restoration attempts to write it while `pkg` is still a directory, suppresses that failure, then removes the directory.

   Pre-encode all output before mutation. Reject file/directory conversions or undo children and created directories before restoring parent files. Report rollback failures instead of claiming everything was undone.

3. **R2-3 — Medium: restoring defaults retroactively qualifies an unassessed review** *(residual R1-8).*
   [factory.py:120](/C:/Users/Darts/aorv/src/aido/engine/factory.py:120), [gate.py:135](/C:/Users/Darts/aorv/src/aido/engine/gate.py:135)
   The allowed-profile set reflects current configuration; the gate checks only the stored profile name. A review produced with overridden `standard.num_ctx=2048` is initially advisory. Remove the override and restart: the same stored approval can bind against assessments for default 16k `standard`, without another review. An in-memory gate probe changed from `blocked` to `approved` for the unchanged record. Persist the effective options with each review and compare that snapshot, together with required provenance, against the assessment.

4. **R2-4 — Medium: contradictory PASS assessments qualify** *(residual R1-7).*
   [assessments.py:71](/C:/Users/Darts/aorv/src/aido/agents/ollama/assessments.py:71)
   Entries with `status="PASS"`, `cases=1`, `objective_passed=0` and three `True` evaluation flags pass validation. Providing them for all difficulties grants binding qualification. The probe confirmed this result. Validate objective counts and status consistency: PASS must require every completed objective case to have passed.

5. **R2-5 — Medium: separate spool configurations bypass runner serialization** *(residual R1-4).*
   [campaign.py:697](/C:/Users/Darts/aorv/benchmarks/ollama/aidobench/campaign.py:697)
   Two runners targeting the same GPU server can use different configured `spool_root` values and acquire different `runner.lock` files. Their preparation/generation can overlap; one can unload the other's model after its residency check. Different task claims do not prevent this. Use a shared lock identity for the server/resource, independent of campaign and spool configuration, held across preparation through generation.

6. **R2-6 — Medium: the deadline excludes connection and metadata work** *(residual R1-13).*
   [client.py:104](/C:/Users/Darts/aorv/src/aido/agents/ollama/client.py:104), [adapter.py:224](/C:/Users/Darts/aorv/src/aido/agents/ollama/adapter.py:224)
   The transport starts its deadline after `connect()`, and the adapter starts its deadline after model resolution. A simulated 40-second connection plus 20-second response succeeded with a 30-second request budget. Establish one deadline before resolution and pass the remaining budget through metadata requests, lock acquisition, connection and response handling.

7. **R2-7 — Medium: orphaned campaign metadata remains undiscoverable** *(residual R1-14).*
   [store.py:256](/C:/Users/Darts/aorv/benchmarks/ollama/aidobench/store.py:256)
   The recovery whitelist excludes immutable records such as `campaigns/<id>/environment.json`, `plan.json` and summaries. A crash after their spool publication but before indexing still leaves records that `sync()` never finds. A virtual-spool probe recovered `response.md` but omitted `environment.json`. Recover every immutable `put()` record, while explicitly distinguishing mutable derived state.

8. **R2-8 — Medium: cross-campaign reuse can certify a different task version** *(new).*
   [campaign.py:368](/C:/Users/Darts/aorv/benchmarks/ollama/aidobench/campaign.py:368), [review.py:249](/C:/Users/Darts/aorv/benchmarks/ollama/aidobench/review.py:249)
   `actual_case_rel()` follows the ledger without comparing its `task_hash` against the current plan. After task text or fixtures change under the same ID, the old verdict can drive adaptive advancement and assessment export. An in-memory probe exported PASS from the mismatching old case while attaching the **new** suite digest and campaign. Validate task identity before reuse and retain originating provenance. A mismatch must remain unassessed; preserve the one-shot claim.

I checked the required documents, both ranges, adapter/security boundaries, gate callers, waiting/recovery paths, API/DOM changes, benchmark storage/scoring/export, status-report code and test-marker changes.

Validation on Windows/Python 3.13.16, using the existing main-checkout venv:

- Ruff lint: passed.
- Ruff format check: **118 files already formatted**.
- **13 selected pure test functions passed** by direct invocation, without pytest fixtures.
- Both range-specific `git diff --check` commands failed on trailing whitespace in the saved round-one review.
- In-memory probes reproduced the findings identified above.

I did not run the pytest suite, real filesystem rollback/junction/concurrency/share-failure tests, network requests, models, servers or AIDO. A benchmark test-module import attempted temporary fixture creation and was blocked by the read-only sandbox; subsequent campaign checks extracted only pure functions. No files or refs were modified. The three documented limitations in the request were not counted as findings.