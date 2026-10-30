VERDICT: CHANGES_REQUESTED
REVIEWED_SHA: f06d40b818e35d3eba4d8ea72b0f2bb7a1575aed
CONTEXT_COMPLETE: true

`git rev-parse HEAD` returned the SHA above; checkout is detached. Reviewed the requested `c3aa3a7..HEAD` diff, complete scoped files, WSB1/WSB2 reports and required repository context. Scoped files are unchanged since `3bdf10b`.

| Finding | Disposition | Evidence |
|---|---|---|
| WSB2-1: Ambiguous-start cleanup lacks verified termination | PARTIALLY FIXED | `StartUnclear` preserves the snapshot, and discovered IDs receive stop/verification. Ownership discovery ends prematurely, and startup interruption/decoding failures bypass recovery. Findings below. |
| WSB2-2: Unrecognized listing falsely verifies shutdown | PARTIALLY FIXED | GUID-free garbage now raises. Lines containing arbitrary text and one GUID still pass, allowing false shutdown verification. Finding below. |
| WSB2-3: Child-report validation raises or accepts errors | FIXED | [wsb_pilot.py:383](/C:/Users/Darts/aot7/src/aido/sandbox/wsb_pilot.py:383) requires outcome `report`, limits detail to 4096 characters, catches recursion failures and requires exactly the expected keys with string value `blocked`. [wsb_guest.py:197](/C:/Users/Darts/aot7/src/aido/sandbox/wsb_guest.py:197) requires exit 0 for `report`. Independent positive, error, nested, oversized and deeply nested controls behaved correctly. |
| WSB2-4: Adapter-query failures resemble no adapters | FIXED | [wsb_guest.py:76](/C:/Users/Darts/aot7/src/aido/sandbox/wsb_guest.py:76) requires explicit JSON success. Both PowerShell queries use terminating errors. Independent shadow-function tests returned accepted empty records for successful enumeration and rejected exit-1 failures; no real adapter/CIM query ran. |
| WSB1-3: Uncertain startup/cleanup leaves VM running | PARTIALLY FIXED | Normal launcher/query failures improved; startup failure paths and incomplete ownership discovery still leave live instances. |
| WSB1-8: Incomplete/inconclusive boundary evidence accepted | FIXED | Complete probe coverage, mandatory positive baselines, validated child reports, adapter collection and memory checks now cover the previously reported defects. |

Remaining/new findings:

1. **WSB3-1 — High: ownership recovery stops discovering IDs after the first match.**
   [wsb.py:743](/C:/Users/Darts/aot7/src/aido/sandbox/wsb.py:743), [wsb.py:822](/C:/Users/Darts/aot7/src/aido/sandbox/wsb.py:822).

   **Scenario:** An ambiguous start produces multiple IDs whose visibility is staggered. `_owned_after_unclear_start()` returns immediately when the first appears. Subsequent cleanup checks only that fixed list, ignoring additional IDs visible during termination.

   **Reproduction:** A simulated start returned two IDs; the first recovery listing exposed A, subsequent listings exposed A and B. The run stopped A and returned `status="launch_error", stopped=true` after 21 simulated seconds while B remained live. No independent concurrent launch was involved.

   **Fix:** Keep ownership discovery active through a bounded reconciliation window, accumulate newly appearing IDs, stop every owned instance and verify the complete owned set is gone. Unresolved ownership must produce `stop_failed`.

2. **WSB3-2 — High: startup interruption and output-decoding failures bypass ownership recovery.**
   [wsb.py:609](/C:/Users/Darts/aot7/src/aido/sandbox/wsb.py:609), [wsb.py:648](/C:/Users/Darts/aot7/src/aido/sandbox/wsb.py:648), [wsb.py:785](/C:/Users/Darts/aot7/src/aido/sandbox/wsb.py:785).

   **Scenario:** `wsb start` creates a VM, then `subprocess.run()` raises `KeyboardInterrupt` or `UnicodeDecodeError`. Neither becomes `StartUnclear`. `owned` remains empty, so the outer `finally` stops nothing and the exception escapes.

   **Reproduction:** Separate simulated interruption and decoding-failure cases both left the created VM live with **zero stop calls**.

   **Fix:** Retain pending-start ownership before invoking the subprocess. Route decoding failures and startup interruption through bounded ownership reconciliation and verified cleanup before reporting or propagating the failure.

3. **WSB3-3 — High: listing validation still accepts unsupported output as authoritative state.**
   [wsb.py:625](/C:/Users/Darts/aot7/src/aido/sandbox/wsb.py:625), [wsb.py:855](/C:/Users/Darts/aot7/src/aido/sandbox/wsb.py:855).

   **Scenario:** `GUID.findall(line)` validates only the number of GUID substrings. An exit-zero line such as `ERROR: could not query instance <B>` is accepted as a listing containing B. When checking live instance A, this falsely establishes A’s absence.

   **Reproduction:** That malformed simulated listing produced `{B}`; `_stop(A)` returned `True` without issuing a stop while A remained live.

   **Fix:** Require each nonempty line to match the entire supported GUID record. Reject surrounding text and malformed identifiers as unknown state. Add a regression containing garbage **with** a GUID.

**Verification:** `git diff --check c3aa3a7..HEAD` passed. Four scoped Python files compiled in memory. Behavioral checks used fake launchers, virtual time, synthetic JSON and shadow PowerShell functions on Windows build 26200, Python 3.13.16. No `.venv`, pytest or Ruff is available in this checkout; their checks were not rerun. Documented **60 passed, 2 skipped** remains historical evidence.

**Pilot readiness:** Not approved for synthetic execution yet because the high findings remain open. After correction and re-review, real-system verification must establish:

- Actual `wsb.exe` listing/start contracts, ID visibility timing, ownership and verified termination under ambiguous startup and query failures.
- Effective mapping access modes, disabled networking/sharing, protected-client behavior and configured memory.
- Successful guest fact collection, conclusive host baselines, blocked guest/child probes and no DevShare contact.
- Timeout/flood cleanup, fresh-instance isolation and complete shutdown/integrity evidence for every requested case.

No files were modified, network used, model/server/AIDO/Sandbox instance started, or prohibited entry point called.