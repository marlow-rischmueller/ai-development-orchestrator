VERDICT: CHANGES_REQUESTED
REVIEWED_SHA: 64bde5019f92a2aae49243e675d9ac0f5561d72f
CONTEXT_COMPLETE: true

`git rev-parse HEAD` returned the SHA above; checkout is detached. Reviewed `f06d40b..HEAD` for the requested paths, their complete contents, WSB1–WSB3 reports, and required repository context. Scoped files are unchanged since `4fcc7b0`.

| Finding | Disposition | Evidence |
|---|---|---|
| WSB3-1: Recovery stops discovering IDs prematurely | FIXED | `_reconcile` queries throughout cleanup, discovers staggered IDs, and resets its quiet window after new IDs or failed queries. An independent simulation stopped three staggered IDs and verified termination after 46 simulated seconds. |
| WSB3-2: Startup interruption/decoding failure bypasses recovery | FIXED | The independent snapshot and `finally` cover startup failures; `_run` uses decoding replacement. Separate `StartUnclear`, `RuntimeError`, `UnicodeDecodeError`, and startup `KeyboardInterrupt` controls stopped the created instance. Cleanup interruption remains a separate defect below. |
| WSB3-3: Unsupported listing accepted as authoritative | PARTIALLY FIXED | Text surrounding a GUID is rejected, including the original error-line scenario. Unmatched braces still pass; see WSB4-3. |
| WSB2-1: Ambiguous-start cleanup lacks verified termination | PARTIALLY FIXED | Discovered instances now receive continuing stop/verification. A returned startup ID is still discarded when confirmation fails; see WSB4-2. |
| WSB2-2: Unrecognized listing falsely verifies shutdown | PARTIALLY FIXED | GUID-free garbage and text containing GUIDs are rejected. Listing validation still accepts malformed brace syntax; see WSB4-3. |
| WSB1-3: Uncertain startup/cleanup leaves VM running | PARTIALLY FIXED | Startup fault handling improved, but WSB4-1/2 independently reproduced live instances with zero stop calls. |
| WSB1-8: Incomplete/inconclusive boundary evidence accepted | FIXED | Complete probe coverage, mandatory positive baselines, child validation, adapter collection, and memory checks remain enforced. Independent positive and seven negative boundary controls behaved correctly. |
| WSB2-3: Child-report validation raises or accepts errors | FIXED | Requires `report`, bounded JSON, exact expected keys and blocked values; catches recursion failures. Error, nested, and deeply nested controls were rejected. |
| WSB2-4: Adapter-query failures resemble no adapters | FIXED | Queries use terminating errors and structured success records. Four independent structured-result controls correctly accepted/rejected success, malformed output, and failed execution. |

Remaining/new findings:

1. **WSB4-1 — High: interruption during cleanup bypasses reconciliation.**
   [wsb.py:853](/C:/Users/Darts/aot7/src/aido/sandbox/wsb.py:853), [wsb.py:882](/C:/Users/Darts/aot7/src/aido/sandbox/wsb.py:882).

   **Scenario:** A successful run enters its cleanup grace period. A single `KeyboardInterrupt` during `_grace` escapes the outer `finally` before `_reconcile` executes. Cleanup itself also remains interruptible.

   **Reproduction:** With a fake live VM and completed output, the first grace-period sleep raised one interrupt. `run_staged` propagated it with the VM still live and **zero stop calls**.

   **Fix:** Ensure grace-period interruption cannot bypass reconciliation. Defer or record interruption during bounded cleanup, then propagate it after cleanup has attempted termination and verification.

2. **WSB4-2 — High: failed startup confirmation loses an available instance ID.**
   [wsb.py:665](/C:/Users/Darts/aot7/src/aido/sandbox/wsb.py:665), [wsb.py:854](/C:/Users/Darts/aot7/src/aido/sandbox/wsb.py:854).

   **Scenario:** `wsb start` succeeds and returns one new GUID, but its confirming `list` query fails. `StartUnclear` retains only the earlier snapshot. Because `start()` never returns, `run_staged` has no known handle. If subsequent listings fail, reconciliation cannot stop the ID already returned by startup.

   **Reproduction:** Successful simulated startup returned ID A; every subsequent listing failed. After 30 simulated seconds, the result was correctly `stop_failed` with no result read, but A remained live after **zero stop calls**.

   **Fix:** Preserve validated newly returned IDs through `StartUnclear` and seed reconciliation’s known-owned set with them. Attempt their termination during unknown state; retain `stop_failed` unless shutdown becomes verifiable.

3. **WSB4-3 — Low: optional braces are accepted independently.**
   [wsb.py:53](/C:/Users/Darts/aot7/src/aido/sandbox/wsb.py:53), [wsb.py:637](/C:/Users/Darts/aot7/src/aido/sandbox/wsb.py:637).

   **Scenario/reproduction:** Both `{GUID` and `GUID}` are accepted because opening and closing braces are independently optional. These violate the requested complete-GUID-or-braced-GUID contract.

   **Fix:** Require either a bare GUID or a GUID enclosed by a matched brace pair; reject both unmatched forms.

**Verification:** `git diff --check f06d40b..HEAD` passed, exit 0. Eight Python files compiled in memory. Behavioral checks used fake launchers, mocked filesystem/process results, synthetic JSON, and virtual time on Windows 11 build 26200, Python 3.13.16. No `.venv`, pytest, or Ruff is available; their checks were not rerun. Documented **66 passed, 2 skipped** remains historical evidence.

**Pilot readiness:** Not approved for synthetic execution yet because two high findings remain open. After correction and re-review, real-system verification must establish:

- Actual `wsb.exe` invocation/output contracts, decoding, ID visibility timing, ownership, and verified termination under startup ambiguity, query failures, and interruption.
- Effective read-only input/tools mappings, the sole writable output mapping, disabled networking/sharing, protected-client behavior, and configured memory.
- Successful guest fact collection, conclusive host baselines, blocked guest/child probes, and no DevShare contact.
- Timeout/flood cleanup, fresh-instance isolation, and complete shutdown/integrity evidence for every requested case.

No files were modified, network used, model/server/AIDO/Sandbox instance started, paid API called, or prohibited entry point invoked.