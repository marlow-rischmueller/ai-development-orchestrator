VERDICT: CHANGES_REQUESTED
REVIEWED_SHA: 240ebefe158c6bba1bdb54bc2c90a1de036c0db1
CONTEXT_COMPLETE: true

| Open H4 finding | Status | Evidence |
|---|---|---|
| Malformed multiline answers | FIXED | [evalround.py:432](/C:/Users/Darts/aorv/benchmarks/ollama/aidobench/evalround.py:432) decodes complete fenced payloads or the whole input. Multiline malformed-wrapper probes stored no records. |
| Overlapping ingests | FIXED | [evalround.py:450](/C:/Users/Darts/aorv/benchmarks/ollama/aidobench/evalround.py:450) acquires the intake lock before checking and publishing, releasing it in `finally`. Memory probes rejected overlapping intake and preserved the spooled score after primary recovery. |
| Unindexed evaluation-round spool records | FIXED | [store.py:266](/C:/Users/Darts/aorv/benchmarks/ollama/aidobench/store.py:266) scans campaigns, evaluation rounds and private records. Production `pending`/`sync` probes recovered unindexed files while excluding temporary, derived, ledger and local control files. |

1. **Medium — Overlapping collections can supersede campaign evaluation evidence.**
   **Location:** [evalround.py:503](/C:/Users/Darts/aorv/benchmarks/ollama/aidobench/evalround.py:503).

   Two rounds can contain different evaluations of the same campaign/code. Two collectors on the same computer can both observe that the campaign evaluation is absent. During an outage/recovery interleaving, one publishes its record to the spool and the other publishes different content to primary storage. `collect` has no coordination lock around this check and publication.

   A memory-only interleaving using production `collect`, `ResultStore.put` and read methods reproduced both collectors returning `copied`, with no conflicts: spool score **75**, primary score **0**. Reads selected **0**, and production campaign export consumed that score. This violates H3 point 3’s immutable collection requirement.

   **Fix:** serialize collection’s destination check and publication across primary storage and spool, using shared coordination for writers to campaign evaluation paths. Recheck existing content under that coordination and report differing content as a conflict. Add a regression with two rounds, overlapping collection and primary-storage recovery.

I reviewed `a3cdd31..HEAD` and the complete `73d1316..HEAD` feature against all seven H3 points, including anonymity, deduplication, byte preservation, validation, evaluator separation, collection/export, start commands and GPU attribution. No additional defects were identified in the changed `runner_lock` signature or `pending` implementation.

Validation: seven syntax checks and both range diff checks passed. Memory-only probes covered the H4 fixes and surrounding feature behavior. Full pytest/Ruff checks were unavailable: the prescribed `.venv` and required system dependencies are absent. Native OS-lock contention, calibration prompt rendering, actual results-folder creation and live evaluator execution were not exercised; lock acquisition and calibration rendering were stubbed in probes.

No files were modified, network used, or models, servers or AIDO instances started.