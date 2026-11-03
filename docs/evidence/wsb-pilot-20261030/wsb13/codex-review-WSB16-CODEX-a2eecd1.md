VERDICT: CHANGES_REQUESTED

REVIEWED_SHA: a2eecd1cd04809b516797d22949a9bdd4ea67cac

CONTEXT_COMPLETE: true — required review context and relevant implementation inspected. Detached HEAD and clean worktree verified; code matches `8b4b5b4`.

FINDINGS:

- **WSB17-1, medium — sandbox exclusivity is not enforced atomically.**  
  [wsb.py:2193](/C:/Users/Darts/Projects/aw16c/src/aido/sandbox/wsb.py:2193), [wsb.py:1875](/C:/Users/Darts/Projects/aw16c/src/aido/sandbox/wsb.py:1875).  
  **Scenario:** Another sandbox appears after `any_running()` passes, during staging rechecks. The subsequent ID snapshot is nonempty, but execution proceeds. My fake reproduction reached **two simultaneous VMs**, then returned `completed`, `cleanup_complete=true`, and `settled=true`. The production `start()` method also accepted a nonempty initial snapshot in a separate fake test. Concurrent driver invocations additionally lack exclusive journal ownership.  
  **Required fix:** Serialize cooperating pilot/driver processes with a shared OS lock covering journal admission and sandbox lifecycle. Reject nonempty prelaunch snapshots. Add race tests and document the boundary for manually launched, noncooperating sandboxes.

- **WSB17-2, medium — protocol failures disappear from the pass-rate denominator.**  
  [wsbdriver.py:550](/C:/Users/Darts/Projects/aw16c/benchmarks/ollama/aidobench/wsbdriver.py:550), [wsbdriver.py:746](/C:/Users/Darts/Projects/aw16c/benchmarks/ollama/aidobench/wsbdriver.py:746).  
  **Scenario:** With `expected_hidden_total` configured, synthetic answers `not JSON`, `{}`, and `{"edits":null}` each produced `score=0`, `passed=false`. Because no hidden tests ran, plausibility became false. The summary then reported **failed=0, unscored=1, n=0** for each answer. This excludes model failures and can inflate pass rates.  
  **Required fix:** Preserve deterministic answer/protocol failures as scored failures. Apply hidden-count plausibility to applicable test outcomes; keep infrastructure outcomes separately unscored. Add regression coverage with reference counts configured.

- **WSB17-3, low — existing manifest leaves an incomplete export operation.**  
  [runner.py:501](/C:/Users/Darts/Projects/aw16c/benchmarks/ollama/aidobench/runner.py:501), [runner.py:505](/C:/Users/Darts/Projects/aw16c/benchmarks/ollama/aidobench/runner.py:505).  
  **Scenario:** Export creates answer files before exclusively opening the destination manifest. An existing manifest then raises an uncaught `FileExistsError`. My in-memory reproduction created two answer files before failing. Existing data was not overwritten.  
  **Required fix:** Include the manifest destination in preflight/reservation and handle its creation errors cleanly.

- **WSB17-4, low — result displays omit part of the required integrity disclosure.**  
  [wsbdriver.py:761](/C:/Users/Darts/Projects/aw16c/benchmarks/ollama/aidobench/wsbdriver.py:761), [runner.py:489](/C:/Users/Darts/Projects/aw16c/benchmarks/ollama/aidobench/runner.py:489), [runner.py:534](/C:/Users/Darts/Projects/aw16c/benchmarks/ollama/aidobench/runner.py:534).  
  **Scenario:** Summary output contains `guest_reported` and `provisional=true`, but omits `accepted=false` and the explanation that valid-looking reports remain forgeable. Run output also lacks that explanation. The documentation states the limitation clearly.  
  **Required fix:** Carry the non-acceptance flag and a concise forged-report/plausibility limitation into both displayed result forms.

STATUS_OF_PREVIOUS:

- **WSB16-1: FIXED** — [wsb_pilot.py:302](/C:/Users/Darts/Projects/aw16c/src/aido/sandbox/wsb_pilot.py:302) rejects unavailable acquisition; [wsb_pilot.py:359](/C:/Users/Darts/Projects/aw16c/src/aido/sandbox/wsb_pilot.py:359) makes failed/missing completed-probe results inconclusive. Fake native error 50 was rejected; pending acquisition 997 passed.
- **SUB-1: FIXED** — [wsbdriver.py:729](/C:/Users/Darts/Projects/aw16c/benchmarks/ollama/aidobench/wsbdriver.py:729) resets earlier outcomes on restart and retains the last terminal record. Retry counted once.
- **SUB-2: FIXED** — [wsbdriver.py:748](/C:/Users/Darts/Projects/aw16c/benchmarks/ollama/aidobench/wsbdriver.py:748) accepts only boolean `passed`; missing/nonboolean values remained unscored. WSB17-2 is a separate classification defect.
- **SUB-3: FIXED** — [wsbdriver.py:725](/C:/Users/Darts/Projects/aw16c/benchmarks/ollama/aidobench/wsbdriver.py:725) skips missing/nonstring keys, including an unhashable list.
- **SUB-4: PARTIALLY FIXED** — [wsbdriver.py:673](/C:/Users/Darts/Projects/aw16c/benchmarks/ollama/aidobench/wsbdriver.py:673) through the export preflight rejects malformed entries, duplicates, empty exports, and answer-file conflicts before writing. The CLI manifest conflict remains WSB17-3.

SUFFICIENT_FOR_REFERENCE_TRIAL: **yes, conditionally** — trusted references only, explicit execution approval, one supervised invocation, and exclusive operational control preventing any concurrent sandbox/driver start. This does not satisfy the software exclusivity gate.

For live-plan steps 0–4:

- Verify the tool digest explicitly; `check` itself checks tool presence, not digest equality.
- Treat `io_stalled` as stop-safety evidence only. It is not settled and does not establish oplock acquisition or unchanged mapped trees.
- After a stalled probe, confirm process exit, inspect acquisition evidence and recheck integrity before continuing in a fresh process. Unavailable acquisition remains inconclusive.
- Require complete shutdown/client evidence and both reference answers passing with plausible counts.

SUFFICIENT_FOR_24_STORED_ANSWERS: **no**, even assuming the live plan passes — resolve WSB17-1 and WSB17-2, then renew affected tests and independent review. Preserve explicit approval plus `--execute`, one continuing journal, and provisional-only interpretation.

TESTS_EXECUTED / LIMITS:

- Windows, supplied Python **3.13.16**, `-B`, specified worktree imports. **20 repository regression functions passed** through direct invocation with controlled fakes.
- Independent in-memory probes covered seven lifecycle states, five series outcomes, restart gates, deduplication, provenance, six answer-import cases, oplock acquisition, summary classification, and export conflicts.
- Failed stop, unkillable/unknown client, and blocked inspection produced no result read. Stalled series and missing durable end evidence halted before another sandbox call.
- In ordinary sequential execution, result parsing follows verified shutdown/client cleanup. Host answer handling reads text and applies edits without executing/importing answer code; staging uses fresh copies. Normal scoring uses two sequential fresh sandboxes per answer.
- WSB13-2 remains a disclosed residual: native calls are abandoned, not cancelled. Observed stalls do not become completed/settled outcomes or automatically continue. Actual native unblock/process-exit behavior remains unverified. Output limits are polling limits, not hard disk quotas.
- Ruff check passed; format check passed, **134 files already formatted**; scoped and final `git diff --check` passed.
- Initial guarded pytest attempts encountered setup actions forbidden by this review; direct invocation corrected that harness limitation. Full filesystem-writing suites and live Windows behavior were not independently reproduced.
- No files changed, no commits, sandbox/model/server/agent starts, stored-answer/raw-data access, or network/share access. Final SHA unchanged and worktree clean.

This review authorizes no execution.