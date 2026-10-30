VERDICT: CHANGES_REQUESTED
REVIEWED_SHA: c3aa3a7a3b87873b9b7d3de70afa51cf9aaaaa61
CONTEXT_COMPLETE: true

`git rev-parse HEAD` returned the SHA above; checkout is detached. Reviewed `e8ce1a0..HEAD` for the requested paths, their complete contents, WSB1 context, and required repository documentation. Scoped files are unchanged since `337e6f0`.

| WSB1 finding | Disposition | Evidence |
|---|---|---|
| 1. Unchecked mapped-path junctions | FIXED | `check_chain`, `verify_tree`, and `recheck_staged` validate mapping ancestry and contents during staging and before launch. See [wsb.py:365](/C:/Users/Darts/aot7/src/aido/sandbox/wsb.py:365) and [wsb.py:419](/C:/Users/Darts/aot7/src/aido/sandbox/wsb.py:419). |
| 2. Copy races and unbounded directories | FIXED within documented trust boundary | Files use handle identity checks and bounded reads; directories count toward the limit; the completed copy is verified. See [wsb.py:191](/C:/Users/Darts/aot7/src/aido/sandbox/wsb.py:191). Host directory-replacement races remain the explicitly documented §5.9 limitation. |
| 3. Uncertain startup/cleanup leaves VM running | PARTIALLY FIXED | Normal status-query exceptions become unknown and do not prevent stopping. Ambiguous-start cleanup still loses ownership before verified termination; see WSB2-1. |
| 4. Global fallback kills foreign sandboxes | FIXED | Only `wsb.exe` is available as a launcher; stops target IDs. No fallback or image-name termination remains. See [wsb.py:594](/C:/Users/Darts/aot7/src/aido/sandbox/wsb.py:594). Before/after attribution assumes no concurrent independent launch. |
| 5. Output traversal defeats watchdog | FIXED | Inspection is nonrecursive, rejects directories/reparse points, checks the output root, and stops after `max_files + 1` entries. See [wsb.py:441](/C:/Users/Darts/aot7/src/aido/sandbox/wsb.py:441). |
| 6. Host baseline contacts DevShare | FIXED | Remote drives and UNC paths are skipped before existence checks. Mocked checks confirmed neither `Z:\` nor the DevShare UNC path reached filesystem probing. See [wsb_pilot.py:329](/C:/Users/Darts/aot7/src/aido/sandbox/wsb_pilot.py:329). |
| 7. Malformed result exceptions | FIXED for original cases | Required fields/types and nesting are checked; decoding exceptions are converted to invalid results. Four original malformed-input cases passed independent mocked-I/O checks. Downstream child-report parsing has a separate defect, WSB2-3. |
| 8. Incomplete/inconclusive boundary evidence accepted | PARTIALLY FIXED | Expected probes, mandatory baselines, child JSON, and memory are checked. Child validation and adapter-query failures remain defective; see WSB2-3/4. |
| 9. Success ignores stop/integrity/completion | FIXED in aggregation | Every case requires stop and current content hashes; total success requires all requested cases, intact canaries and no listener connections. Empty selections fail; unsuccessful runs return nonzero. See [wsb_pilot.py:472](/C:/Users/Darts/aot7/src/aido/sandbox/wsb_pilot.py:472) and [wsb_pilot.py:549](/C:/Users/Darts/aot7/src/aido/sandbox/wsb_pilot.py:549). Stop evidence remains affected by WSB2-2. |
| 10. Canary overwrites existing files | FIXED | Random names, exclusive creation, checked parent chains, and ownership-based cleanup replace truncating writes. See [wsb_pilot.py:258](/C:/Users/Darts/aot7/src/aido/sandbox/wsb_pilot.py:258). |

The path/copy dispositions accept §5.9’s stated trust in same-user host processes. They do not establish protection against a malicious host process replacing directories after inspection.

Remaining and new findings:

1. **WSB2-1 — High: ambiguous-start cleanup does not verify termination.**
   [wsb.py:635](/C:/Users/Darts/aot7/src/aido/sandbox/wsb.py:635), [wsb.py:765](/C:/Users/Darts/aot7/src/aido/sandbox/wsb.py:765).
   Cleanup discovers new IDs, sends each one stop command, ignores its return code, and raises without checking disappearance. Because `start()` never returned, `run_staged` has no handle and skips `_stop`. If the discovery query fails, no stop is attempted.

   **Reproduction:** A mocked start created a VM without returning an ID. With a failed stop, the VM remained live after exactly one stop attempt and two list calls. With a failed discovery query, it remained live with zero stop attempts.

   **Fix:** Retain discovered ownership across startup errors and route it through bounded stop-and-verification handling. Retry ambiguous discovery within a deadline and report unresolved ownership/termination explicitly. Handle interruption during startup through the same cleanup path.

2. **WSB2-2 — High: unrecognized list output falsely verifies shutdown.**
   [wsb.py:605](/C:/Users/Darts/aot7/src/aido/sandbox/wsb.py:605), [wsb.py:798](/C:/Users/Darts/aot7/src/aido/sandbox/wsb.py:798).
   `_ids()` accepts any exit-zero output and extracts GUIDs. An incompatible response containing no GUID becomes an empty set. Consequently, `running()` returns false and `_stop()` declares success without issuing a stop, allowing result consumption while the VM may remain active.

   **Reproduction:** Exit-zero output `unrecognized listing format` produced `ids=[]`, `running=False`, and `verified_stopped=True`.

   **Fix:** Validate the supported listing structure, including an explicit recognized empty-list representation. Treat unknown, incomplete or malformed responses as `LauncherError`. Verify that the ID returned by a successful start identifies the new instance.

3. **WSB2-3 — Medium: child-report validation can raise or accept an error outcome.**
   [wsb_pilot.py:383](/C:/Users/Darts/aot7/src/aido/sandbox/wsb_pilot.py:383), [wsb_guest.py:182](/C:/Users/Darts/aot7/src/aido/sandbox/wsb_guest.py:182).
   The outer result depth check does not inspect JSON encoded inside the child’s `detail` string. `judge_boundary` decodes it while catching only `ValueError`; deeply nested JSON raises `RecursionError` and aborts the pilot without its normal report. It also ignores the child entry’s outcome, while guest collection ignores the child return code.

   **Reproduction:** A 10,577-byte outer result passed `_clean_result`; its child detail contained 5,000 nested arrays and caused `judge_boundary` to raise `RecursionError`. Separately, `outcome="error"` with otherwise valid blocked child JSON yielded `ok=true`.

   **Fix:** Bound child-detail length/depth, catch decoding and recursion failures, and require a successful child exit plus the expected report outcome before accepting its contents.

4. **WSB2-4 — Medium: suppressed adapter-query failures resemble “no adapters.”**
   [wsb_guest.py:83](/C:/Users/Darts/aot7/src/aido/sandbox/wsb_guest.py:83).
   `Get-NetAdapter -ErrorAction SilentlyContinue | ForEach-Object Name` can suppress an enumeration failure while the pipeline exits successfully with empty stdout. Checking the process return code therefore does not establish successful collection; `_adapters()` returns `[]`, satisfying the boundary gate.

   **Reproduction:** A local PowerShell function simulated an enumeration error; no real adapter query ran. The exact pipeline returned exit code 0 with empty stdout/stderr. `_adapters()` returned `[]`, and otherwise complete synthetic evidence yielded `ok=true`.

   **Fix:** Make enumeration errors terminating and return an explicit structured success record. Require that success record before interpreting an empty adapter array.

**Verification:** `git diff --check e8ce1a0..HEAD` passed. All four scoped Python files compiled in memory. Behavioral checks used mocked filesystem/launcher operations and synthetic data on Windows 11 build 26200, Python 3.13.16. This checkout has no `.venv`; available Python has neither pytest nor Ruff, so their suites/checks were not rerun. The documented `49 passed, 2 skipped` remains historical evidence.

**Pilot readiness:** Not approved to run yet, including the synthetic cases, until the high/medium findings are corrected and re-reviewed. After correction and feature activation, real-system verification must establish:

- Actual `wsb.exe` command/output contracts, startup timing, ID ownership, and verified termination—including ambiguous startup and failed queries.
- Enforcement of disabled networking/sharing, protected client, mapping access modes, and the memory setting.
- Successful adapter collection, conclusive host baselines, blocked guest/child probes, and no DevShare contact.
- Timeout/flood cleanup, fresh-instance isolation, and complete stop/integrity evidence for every requested case.

No files were modified, network used, model/server/AIDO/Sandbox instance started, or prohibited entry point called.