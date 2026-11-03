VERDICT: CHANGES_REQUESTED
REVIEWED_SHA: 3722f5a1509e172b03f7803363d5f88171a9575b
CONTEXT_COMPLETE: true — supplied review context, required repository documents, complete scoped diff and relevant implementation paths inspected; no missing review material.

FINDINGS:
  - id: WSB14-1
    severity: medium
    file: src/aido/sandbox/wsb.py:1647
    description: Interrupting Inspector.call abandons its wait without marking the inspector stalled or recording the outstanding inspection in SandboxRun.
    concrete scenario: An in-memory blocked usage call, interrupted in the supervisor, produced status="cancelled", io_stalled=False, cleanup_complete=True and settled(run)=True while the inspection remained blocked and its handle remained open. A subsequent run_staged call completed before the original inspection was released. An actual Python KeyboardInterrupt was delivered after approximately 0.204 seconds and likewise left inspector.stalled=False.
    required fix: Track outstanding inspection work across interrupted waits. Before reporting or re-raising, mark an unresolved inspection so settled() refuses continuation. Preserve the original exception and FIFO handle ownership; prevent subsequent runs while unresolved inspection work remains.

  - id: WSB14-2
    severity: medium
    file: src/aido/sandbox/wsb.py:2239
    description: "completed" is published before cleanup, final_audit and read_result have finished. Later exceptions can reach on_result without withdrawing that status.
    concrete scenario: Interrupting the first stop attempt, followed by successful reconciliation and client termination, caused on_result to receive status="completed", cleanup_complete=True and guest=None, with zero audit/read calls. KeyboardInterrupt or an unexpected RuntimeError during final_audit also left on_result reporting "completed" without a guest result. Relevant propagation paths are lines 2307, 2318 and 2108.
    required fix: Treat the completion marker as provisional. Assign the final completed status only after successful cleanup, audit and result validation. Finalize cancellation/error status before invoking on_result on exceptional exits.

  - id: WSB14-3
    severity: medium
    file: src/aido/sandbox/wsb.py:2248
    description: Failure or interruption during launch_guest is treated as proof that no client was launched. client_ended starts True locally, and cleanup_complete can consequently become True without checking a created client.
    concrete scenario: A fake launch_guest created a live FakeGuestProcess and then raised KeyboardInterrupt. The final callback received client_ended=None, cleanup_complete=True and settled(run)=True while that client remained alive. This represents a real uncertainty window around subprocess creation: interruption can occur after CreateProcess succeeds but before Popen reaches the supervisor.
    required fix: Distinguish “launch never attempted,” “confirmed not created,” and “launch outcome unknown.” Publish client ownership as early as possible; unresolved launch attempts must prevent cleanup_complete=True until termination is confirmed.

  - id: WSB14-4
    severity: low
    file: tests/test_wsb_nofollow.py:876
    description: The direct read_result assertion still expects the old behavior despite the new audit gate.
    concrete scenario: When symlink creation is permitted, this assertion receives “output not audited after a verified stop; nothing read,” rather than “result is not a regular file.” The test can therefore remain hidden behind the symlink-permission skip and fail in a capable Windows environment.
    required fix: Explicitly arrange the reader-only audit prerequisite, or test the failing final audit and subsequent reader refusal. Preserve the assertions proving that the target was never accessed.

  - id: WSB14-5
    severity: low
    file: tests/test_wsb_nofollow.py:254
    description: The recorder judges content access against a stop attempt rather than verified shutdown. It also records CreateFileW access masks but does not judge those events.
    concrete scenario: STOP is marked before FakeLauncher.stop at lines 547–549. Synthetic events containing a GENERIC_READ native open and ReadFile after STOP but before VERIFIED produced access_problems()==[]. A following CreateFileW content open before STOP also produced []. Native-open events are recorded after the underlying call returns, allowing an open begun before shutdown to appear later.
    required fix: Mark successful reconciliation separately and prohibit content access until that mark. Record invocation timing for opens and evaluate relevant CreateFileW events as well. Add controls for reads during reconciliation and opens spanning the stop boundary.

  - id: WSB14-6
    severity: low
    file: src/aido/sandbox/wsb.py:2152
    description: Prelaunch filesystem inspection remains synchronous and unbounded despite the broad “every output call” wording.
    concrete scenario: Both recheck_staged and OutputWatch.open execute before Inspector exists; recheck_staged includes path-based output listings at lines 1290–1303. Fake blocking probes remained blocked beyond inspect_timeout in both paths. No VM had started, so this does not defeat shutdown of this run’s VM.
    required fix: Either bound these operations with safe ownership/disposal of late results, or explicitly narrow the documentation to state that prelaunch checks and opening the directory have no inspection timeout.

  - id: WSB14-7
    severity: info
    file: src/aido/sandbox/wsb.py:657
    description: Hard-link rejection is specific to project copying, rather than a property of every mapped tree or pilot helper.
    concrete scenario: verify_tree accepted a synthetic regular entry with st_nlink=2. Tools are accepted through this function at line 1217; build_tools still uses shutil copying at wsb_pilot.py:117–140, and tree_digest reads files without checking link count at line 199. These paths rely on trusted tool/bootstrap provenance.
    required fix: Document that trust exception explicitly. If verify_tree is intended to enforce single-name files for mapped tools, add the corresponding check and regression coverage.

STATUS_OF_PREVIOUS:
  WSB13-1: FIXED — path-based result readers removed; same-object audit gate at wsb.py:1557–1573; production audit/read occur after cleanup_complete at lines 2312–2335. No remaining path-based result-reader counter-example found.
  WSB13-2: PARTIALLY FIXED — ordinary blocked usage/audit/read calls fail closed through Inspector; both late-done paths reject completion. Interrupted outstanding jobs remain untracked (WSB14-1), and prelaunch operations remain unbounded (WSB14-6).
  WSB13-3: PARTIALLY FIXED — _settle now precedes re-raising and correctly reports the supplied unkillable-client scenario. Uncertain client creation and premature completed reporting remain (WSB14-2/3).
  WSB13-4: FIXED for untrusted project copying — opened-fd st_nlink check precedes reads at wsb.py:884; copy_tree_safe uses it at line 932. The runner exemption is explicit at line 1242. Trusted tools/helpers have the narrower protection described in WSB14-7.
  WSB13-5: PARTIALLY FIXED — access masks, ordered events, ReadFile recording and three useful mutation controls were added. The verification boundary and CreateFileW judgement remain incomplete (WSB14-5).
  WSB13-6: FIXED for the original pilot-document claims — WINDOWS_SANDBOX_PILOT.md:152–169 describes metadata opens accurately and names read_guest_result as removed. Native cancellation/live blocking limitations are disclosed at lines 304–310.

TESTS_EXECUTED:
  - Read-only Windows execution using the supplied Python 3.13.16 interpreter, -B and this worktree’s src/tests; fakes only.
  - Two existing fixture-free regression functions passed.
  - Six-case client/state matrix passed its expected outcomes.
  - Two late-deadline probes and three blocked-call probes passed: host_timeout/io_stalled, no accepted guest result.
  - Reproduced the interruption, premature-completion, uncertain-launch, recorder, prelaunch and hard-link-boundary counter-examples above.
  - Confirmed actual Python interrupt delivery; confirmed an opened tracked file’s fd st_nlink matched native link metadata.
  - One preliminary custom interruption harness failed because it also replaced Thread’s internal Event; corrected harness was rerun successfully.
  - ruff check --no-cache .: passed.
  - ruff format --check --no-cache src tests: passed, 132 files formatted.
  - Scoped git diff --check: passed. Final SHA unchanged and worktree clean.

LIMITS:
  - No Windows Sandbox, server, model, agent, stored answer, network access or system-changing operation was executed. No files were written.
  - Full filesystem-writing pytest suites were not run; the author’s 405 passed / 3 skipped result was not independently reproduced.
  - Real oplock/redirector blocking, native-call cancellation, process-exit bounds and actual subprocess-creation interruption were not exercised.
  - In normal sequential use, Inspector’s FIFO close preserves handle lifetime; timed-out jobs did not become accepted results. The open interruption-state findings prevent approval.
  - No additional weakening of the unchanged WSB1–WSB12 protections was identified beyond the findings above. This report does not authorize executing stored worker answers.