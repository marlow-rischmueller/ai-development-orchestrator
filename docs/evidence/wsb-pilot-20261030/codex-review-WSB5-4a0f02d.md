VERDICT: CHANGES_REQUESTED
REVIEWED_SHA: 4a0f02d94c569b6cb1b720d8e8d2234516894ce7
CONTEXT_COMPLETE: true

`git rev-parse HEAD` returned the SHA above; checkout is detached. Reviewed the requested `64bde50..HEAD` diff, complete scoped files, WSB1–WSB4 reports, and required repository context. Scoped files are unchanged since `4f3a985`.

| Finding | Disposition | Evidence |
|---|---|---|
| WSB4-1: Cleanup interruption bypasses reconciliation | PARTIALLY FIXED | A grace-period interrupt now permits verified termination. Interrupted reconciliation can lose discovered ownership on retry; see WSB5-2. |
| WSB4-2: Failed confirmation loses returned ID | PARTIALLY FIXED | `StartUnclear.returned` preserves IDs after `LauncherError` or an absent confirmation. Confirmation interrupted by `KeyboardInterrupt` still loses the ID; see WSB5-1. |
| WSB4-3: Unmatched braces accepted | FIXED | `GUID_LINE` requires bare GUIDs or matched braces. Independent controls rejected unmatched/doubled braces and surrounding text; valid forms passed. |
| WSB3-1: Recovery stops discovering IDs prematurely | PARTIALLY FIXED | Discovery continues throughout each reconciliation, but its accumulated ownership does not survive an interrupted attempt; see WSB5-2. |
| WSB3-2: Startup interruption bypasses recovery | PARTIALLY FIXED | The outer `finally` performs discovery, but an interrupt during confirmation discards an already available ID; see WSB5-1. |
| WSB3-3: Unsupported listing accepted | FIXED | `ids()` uses full-record matching and rejects text containing a GUID (`wsb.py:640`). |
| WSB2-1: Ambiguous-start cleanup lacks verified termination | PARTIALLY FIXED | Stop/verification handling exists, but WSB5-1/2 still leave live instances after interruption. |
| WSB2-2: Unrecognized listing falsely verifies shutdown | FIXED | Unsupported nonempty records raise `LauncherError`; matched-brace validation closes the remaining syntax defect. |
| WSB2-3: Child-report validation raises or accepts errors | FIXED | Requires `report`, bounded JSON and exact blocked values; recursion failures are caught (`wsb_pilot.py:383`). Independent malformed/error controls failed closed. |
| WSB2-4: Adapter-query failures resemble no adapters | FIXED | Queries use terminating errors and structured success records (`wsb_guest.py:76`). Independent success/failure controls behaved correctly. |
| WSB1-3: Uncertain startup/cleanup leaves VM running | PARTIALLY FIXED | Both findings below independently reproduced a live instance after cleanup. |
| WSB1-8: Incomplete/inconclusive boundary evidence accepted | FIXED | Coverage, mandatory baselines, child reports, adapter facts and memory remain checked. One valid and eight invalid synthetic boundary controls behaved correctly. |
| Documented host-directory replacement races associated with WSB1-1/2 | ACCEPTED LIMITATION | §5.9 explicitly trusts other same-user host processes. Path checks do not establish protection against malicious replacement after inspection. |

Remaining/new findings:

1. **WSB5-1 — High: interruption during startup confirmation discards the returned instance ID.**
   [wsb.py:672](/C:/Users/Darts/aot7/src/aido/sandbox/wsb.py:672), [wsb.py:855](/C:/Users/Darts/aot7/src/aido/sandbox/wsb.py:855).

   **Scenario:** `wsb start` successfully returns A. Its confirmation query raises `KeyboardInterrupt`, which bypasses the `except LauncherError` handler. `start()` never returns, so the caller has neither `handle` nor `StartUnclear.returned`. If subsequent listings fail, cleanup cannot target A.

   **Reproduction:** A fake launcher created A and returned its GUID, then interrupted confirmation and failed subsequent listings. After 30 simulated seconds, `KeyboardInterrupt` propagated with A still live and **zero stop calls**.

   **Fix:** Preserve returned ownership before entering interruptible confirmation. Carry both that ownership and the pending interruption into cleanup, attempting termination and verification before propagating the interruption.

2. **WSB5-2 — High: cleanup retries discard IDs discovered by the interrupted reconciliation.**
   [wsb.py:758](/C:/Users/Darts/aot7/src/aido/sandbox/wsb.py:758), [wsb.py:770](/C:/Users/Darts/aot7/src/aido/sandbox/wsb.py:770), [wsb.py:907](/C:/Users/Darts/aot7/src/aido/sandbox/wsb.py:907).

   **Scenario:** An ambiguous start provides no returned ID. Reconciliation discovers A, then its stop operation is interrupted before termination. `_reconcile` accumulated A only in its local copy of `known`. The retry starts with the original empty set; if listings now fail, it cannot retry stopping A.

   **Reproduction:** One simulated interrupt during the first stop, followed by listing failures, left A live. There was **one interrupted stop invocation and no subsequent stop attempts**. `_cleanup` returned the pending interrupt with `run.stopped=False`; the end-to-end run propagated it.

   **Fix:** Persist every discovered ID in ownership state shared across cleanup attempts, before any interruptible stop operation. Retain that state until termination is verified or explicitly reported unresolved.

**Verification:** `git diff --check 64bde50..HEAD` passed, exit 0. Eight scoped Python files compiled in memory. Behavioral checks used fake launchers, mocked staging validation, synthetic JSON and virtual time on Windows build 26200, Python 3.13.16. The grace-interruption control stopped and verified its instance. The returned-ID control with continuously failing listings attempted stops and correctly returned `stop_failed` without reading results.

This checkout has no `.venv`; available Python has neither pytest nor Ruff. Those checks were not rerun. Documented **71 passed, 2 skipped** remains historical evidence.

**Pilot readiness:** Not approved for synthetic execution yet because two high findings remain open. After correction and re-review, real-system verification must establish:

- Feature activation/reboot, actual `wsb.exe` command/output contracts, ID visibility and ownership, and termination under ambiguous startup, query failures and interruption.
- Validated local staging/tools paths and hashes, read-only input/tools mappings, and exactly one writable output mapping.
- Effective disabled networking/sharing, protected-client behavior and configured memory.
- Successful guest fact collection, conclusive host baselines, blocked guest/child probes and no DevShare contact.
- Timeout/flood cleanup, fresh-instance isolation, and complete shutdown/integrity evidence for every requested case.

Result forgery, guest administrator privileges, between-poll output growth and configuration-only clipboard verification remain documented limitations.

No files were modified, network used, model/server/AIDO/Sandbox instance started, paid API called, or prohibited entry point invoked.