VERDICT: CHANGES_REQUESTED
REVIEWED_SHA: a3cdd31f4902ca03eda92c654c13120625890224
CONTEXT_COMPLETE: true

| H3 finding | Status | Evidence |
|---|---|---|
| H3-1 Campaign identities | FIXED | `evalround.py:338–359`: public metadata omits campaigns; identities remain in private `sources.json`. |
| H3-2 Evaluator independence | FIXED | `evalround.py:174–177,300–325,403–420`: explicit evaluator-specific read restrictions, private Codex output, separate progress files. |
| H3-3 Spooled evaluations superseded | PARTIALLY FIXED | `evalround.py:463–468`: sequential retry preserves the spooled score. Concurrent publication remains possible; see finding 2. |
| H3-4 External-directory Codex command | FIXED | `evalround.py:215` includes `--skip-git-repo-check` and `--sandbox read-only`. |
| H3-5 Malformed nested objects | PARTIALLY FIXED | The single-line reproducer is rejected. Multiline wrappers still expose nested records through the fallback at `evalround.py:435`; see finding 1. |
| H3-6 Incomplete evaluation schema | FIXED | `review.py:142–146` requires nonempty rationale and valid confidence. Export probes returned `PROVISIONAL` when either was missing. |
| H3-7 Mandatory package files | FIXED | `evalround.py:127–129,143–146` rejects missing mandatory files. |
| H3-8 Byte equality | FIXED | `evalround.py:143–152` copies and hashes bytes. CRLF preservation and production `read_bytes` source priority passed targeted probes. |

1. **Medium — H3-5 remains open: malformed multiline input can supply evaluations.** [evalround.py:435](/C:/Users/Darts/aorv/benchmarks/ollama/aidobench/evalround.py:435)
   When whole-input decoding fails, the parser independently decodes lines beginning with `{`. Consequently, this malformed enclosing object imports its nested example:

   ```text
   {"wrapper": INVALID, "examples": [
   <complete rubric-conform evaluation on one line>
   ]}
   ```

   The production-function probe reported `stored: ["B-two"]`, no rejected records, and one unparseable segment. This can turn an example into immutable evaluation evidence. **Fix:** track top-level record boundaries or require complete fenced payloads; never recover lines from an enclosing malformed value. Add a multiline regression.

2. **Medium — H3-3 remains open under overlapping ingests.** [evalround.py:464](/C:/Users/Darts/aorv/benchmarks/ollama/aidobench/evalround.py:464)
   Checking both locations and publishing are separate operations. Two overlapping ingests can both observe absence; during storage recovery, one publishes to primary storage and the other to the spool. An in-memory interleaving using production `ingest`, `exists` and `put` accepted both records: primary score **0**, spool score **75**. Reads prefer primary storage.

   **Fix:** serialize the existence check and publication across both destinations, with shared coordination for all writers. Test concurrent ingestion across an outage/recovery boundary.

3. **Medium — New finding: crash recovery misses unindexed evaluation-round spool records.** [evalround.py:468](/C:/Users/Darts/aorv/benchmarks/ollama/aidobench/evalround.py:468), [store.py:261](/C:/Users/Darts/aorv/benchmarks/ollama/aidobench/store.py:261)
   `put()` publishes the spool file before appending `pending.jsonl`. After interruption between those steps, `pending()` reconstructs missing entries only below `campaigns/`. Newly introduced `evaluation-rounds/` records remain undiscovered and are never synchronized. A production-method probe recovered an unindexed campaign record while omitting an unindexed round evaluation.

   The evaluation remains locally readable but absent from the shared round, undermining fresh-session resume. **Fix:** extend recovery scanning to the new immutable-record namespaces, retaining temporary/derived-file exclusions, and test interruption before indexing.

I reviewed `d2d33e6..HEAD` and the complete feature range `73d1316..HEAD` against all seven H3 request points. Targeted memory-only checks covered deduplication, collisions, copying, evaluator separation, validation, collection conflicts, calibration exclusion, export, and GPU attribution/profile separation. Both diff checks and six syntax checks passed. Three medium findings remain open.

Full pytest/Ruff checks could not run: the prescribed `.venv` and system pytest, Ruff and application dependencies are absent. Calibration prompt rendering was stubbed in initialization probes; storage failures and concurrency used memory-backed simulations. Actual results-folder creation and live evaluator execution were not tested. No files were modified, network used, or models, servers or AIDO instances started.