VERDICT: CHANGES_REQUESTED
REVIEWED_SHA: 0b4ced5cc764d7a84dfb174f4050a99751da37a7
CONTEXT_COMPLETE: true — required documents, previous review, scoped diff and relevant dependencies inspected. Worktree clean before and after review.

FINDINGS:

  - id: WSB15-1
    part: A
    severity: medium
    file: src/aido/sandbox/wsb.py:1647
    description: Inspector still has an interruption window after enqueueing work but before entering its exception handler.
    concrete scenario: Injecting KeyboardInterrupt at the deadline calculation on line 1648, during the second inspection, produced status="cancelled", io_stalled=False, cleanup_complete=True and settled(run)=True while the queued inspection retained the output handle.
    required fix: Cover enqueueing and deadline initialization with the unresolved-job exception handling. Any exceptional exit after work may have been queued must conservatively prevent settlement until completion is known.

  - id: WSB15-2
    part: B
    severity: medium
    file: benchmarks/ollama/aidobench/wsbdriver.py:462
    description: Interrupted unsettled runs do not persist the restart gate.
    concrete scenario: A journal containing sandbox_end with stop_failed, unknown client, cleanup_complete=False and io_stalled=True, followed by interrupted, allowed another run_series invocation without acknowledge_halt. Only literal halt records are checked; the BaseException handler writes interrupted instead.
    required fix: Reconcile recorded sandbox states and unfinished sandbox_start records before restarting. Unsettled or unknown outcomes must require explicit acknowledgement, including interruption and crash paths.

  - id: WSB15-3
    part: B
    severity: medium
    file: benchmarks/ollama/aidobench/wsbdriver.py:373
    description: Infrastructure outcomes become scored failures of the answer.
    concrete scenario: Synthetic invalid_result infrastructure outcomes passed through unchanged score_worker and produced score=0.0, passed=False and severe=True. run_series then recorded answer_done with valid=True when no reference count was configured. The finished-answer rule subsequently prevented rerunning that answer.
    required fix: Distinguish infrastructure failures at the driver boundary before publishing a score. Record an unscored infrastructure outcome, with no answer pass/fail attribution, and define its explicit recovery policy without changing score_worker.

  - id: WSB15-4
    part: B
    severity: medium
    file: benchmarks/ollama/aidobench/wsbdriver.py:345
    description: Failure to persist sandbox_end does not prevent returning a test outcome.
    concrete scenario: Making the evidence callback raise OSError caused wsb._report to swallow the failure at wsb.py:2141. WsbTestRunner returned passed with an empty halted field; the journal contained sandbox_start but no sandbox_end. Further scoring can continue without durable stop evidence.
    required fix: Capture callback persistence failures and fail closed after cleanup. Require successful durable end evidence before yielding an outcome or starting another sandbox; preserve the original exception on interruption paths.

  - id: WSB15-5
    part: B
    severity: low
    file: benchmarks/ollama/aidobench/wsbdriver.py:256
    description: Journal.add does not check for a short write.
    concrete scenario: A mocked os.write that persisted only the first byte and returned 1 was accepted as successful after fsync. A start, end or halt record can consequently be incomplete without stopping its caller.
    required fix: Require the single write to return len(line). Treat any shorter write as a journal failure and require explicit recovery of the damaged journal.

  - id: WSB15-6
    part: B
    severity: low
    file: benchmarks/ollama/aidobench/wsbdriver.py:234
    description: Journal replay lacks the hard-link check applied during append.
    concrete scenario: records() read and accepted a synthetic journal while the mocked opened file had st_nlink=2; fstat was never called. The append check occurs after replay has already consumed the file.
    required fix: Check the opened journal descriptor for st_nlink == 1 before reading its contents.

  - id: WSB15-7
    part: B
    severity: low
    file: benchmarks/ollama/aidobench/wsbdriver.py:114
    description: Manifest validation is less strict than specified.
    concrete scenario: schema=true, an approval object containing an unknown field, and entry="e1\n" were all accepted. Boolean equality admits true as schema 1; approval keys are not exact; regex match with "$" permits a final newline. expected_hidden_total also accepts reviewer task IDs.
    required fix: Enforce the exact schema type, exact approval fields, full-string pattern matching, and worker-only reference-count keys.

  - id: WSB15-8
    part: C
    severity: low
    file: benchmarks/ollama/aidobench/campaign.py:374
    description: Worker-v2 plans contain contradictory profile instructions.
    concrete scenario: A generated plan correctly freezes profile W, but adaptive_rules states that every task uses profile A and describes A eligibility. The build_plan docstring makes the same outdated claim.
    required fix: Derive this explanatory text from focused_profile and update the docstring.

STATUS_OF_PREVIOUS:

  - WSB14-1: PARTIALLY FIXED — interrupted waits now mark stalled, and _run_staged.finally propagates it before on_result. The enqueue/deadline window remains; see WSB15-1.
  - WSB14-2: FIXED — marker sets incomplete at wsb.py:2262; completed follows audit/read at :2379; exceptional incomplete exits are finalized at :2124. Fake normal/audit-error probes confirmed this.
  - WSB14-3: FIXED — unknown launch outcomes prevent cleanup_complete at wsb.py:2327; LauncherError alone selects not_created. Fake interruption and confirmed-no-client cases behaved correctly.
  - WSB14-4: FIXED — test_wsb_nofollow.py:900 explicitly tests audit refusal, then arranges the reader-only prerequisite.
  - WSB14-5: FIXED — recorder logs open invocation timing, marks successful reconciliation as VERIFIED, and judges CreateFileW events. Synthetic boundary controls passed.
  - WSB14-6: FIXED — unbounded prelaunch operations are explicitly disclosed at wsb.py:2235 and WINDOWS_SANDBOX_PILOT.md:186.
  - WSB14-7: FIXED — the trusted tools/guest-runner hard-link exception is documented at WINDOWS_SANDBOX_PILOT.md:188.

DRIVER_READY_FOR_SUPERVISED_TRIAL: no — resolve the medium findings and validate the affected failure paths first. The first supervised execution should use synthetic answers only. Stored worker answers still require separate explicit user approval.

TESTS_EXECUTED:

  - Windows read-only probes using the supplied Python 3.13.16 interpreter, -B, in-memory fakes and mutation/network guards; no repository writes.
  - Five existing fixture-free regression functions passed: removed reader, bounded inspector, interrupted wait, verified-stop recorder controls, and guest arguments.
  - Fake lifecycle probes confirmed normal completion, audit-error finalization, unknown-client refusal and LauncherError handling. Reproduced WSB15-1 through WSB15-7.
  - Synthetic import checks passed for matching bytes, hash mismatch, hard links, size limits, UTF-8 rejection and chain-before-resolution ordering.
  - Worker-v2 full-suite/subset assignment and profile checks passed for 18 tasks. Fake run_case checks passed for planned wording, prompt hash, family, pending verdict, duplicate prevention within/across campaigns, missing-variant refusal and changed-harness refusal.
  - Reviewer-order-v2 retained profile A; main-suite assignments retained A/B.
  - Corrupted JSON and non-object journal lines were refused.
  - Preliminary custom-harness setup/injection errors were corrected and rerun successfully.
  - ruff check --no-cache .: passed.
  - ruff format --check --no-cache src tests: passed; 134 files already formatted.
  - git diff --check 3722f5a 0b4ced5: passed. Final SHA unchanged; worktree clean.

LIMITS:

  - No sandbox, model, AIDO server/agent, stored worker answer, benchmark raw data, network share or network access was used.
  - Filesystem-writing pytest suites and real Windows process/filesystem interruption scenarios were not executed.
  - Native blocking, actual sandbox shutdown and real subprocess-creation interruption remain unverified.
  - No additional host-execution or answer-hash bypass was found in the inspected paths. Guest results remain forgeable as documented; this report authorizes no execution.