VERDICT: CHANGES_REQUESTED
REVIEWED_SHA: 02038e63aed924b35f03ae0ad0a0ca1ebb628d65

FINDINGS:

- **WSB16-1 — medium — [src/aido/sandbox/wsb_pilot.py:352](/C:/Users/Darts/Projects/aw14c/src/aido/sandbox/wsb_pilot.py:352)**
  **Scenario:** The new oplock probe can report success without exercising an oplock. With fake `DeviceIoControl` returning failure/error 50, the probe finishes with `granted=false`. Separately, a completed run with guest pytest status `failed` also becomes `oplock_probe_safe`. Through `run_case`, both produce `as_expected=true` when cleanup and digests pass. This permits a false-positive live validation.
  **Required fix:** Require successful guest execution and verified oplock acquisition before declaring the completed probe successful. Report unavailable acquisition or setup failure as inconclusive/failed; record stop safety separately. Add negative tests for both scenarios.

STATUS_OF_PREVIOUS:

- **WSB15-1: FIXED** — `wsb.py:1647` guards enqueueing and deadline initialization. Deadline and post-enqueue interruption probes marked the inspector stalled.
- **WSB15-2: FIXED** — `wsbdriver.py:570` reconciles unresolved states since acknowledgement. Fake replay/restart checks covered interruptions, missing ends, unsettled ends, unfinished answers and acknowledgement after successful preflight.
- **WSB15-3: FIXED** — `wsbdriver.py:396,523` raises and records unscored outcomes without score/pass/fail attribution. Automatic skipping and explicit retry passed.
- **WSB15-4: FIXED** — `wsbdriver.py:362,382` captures failed end-evidence persistence and halts. Fake checks also preserved the original interruption.
- **WSB15-5: FIXED** — `wsbdriver.py:272` rejects short writes; fake short-write check passed.
- **WSB15-6: FIXED** — `wsbdriver.py:249` checks link count before reading. Fake hard-linked replay was refused without consuming contents.
- **WSB15-7: FIXED** — `wsbdriver.py:124–161` enforces exact schema type, approval keys, full-string patterns and worker-only counts. Eleven malformed controls were rejected.
- **WSB15-8: FIXED** — `campaign.py:375` derives text from the selected profile. Fake inventory plans confirmed worker-v2 W and reviewer-order-v2 A wording.

DRIVER_READY_FOR_SUPERVISED_TRIAL: no — resolve WSB16-1 before relying on the prepared live-validation sequence. Subsequently use synthetic/reference answers first, with explicit execution approval and verified stop evidence. This review authorizes no stored-answer execution.

TESTS_EXECUTED / LIMITS:

- Windows, supplied Python **3.13.16**, `-B`, specified `PYTHONPATH`; in-memory fakes with filesystem-write, subprocess and network guards.
- **10 existing fixture-free regression functions passed.** Additional targeted checks passed for driver recovery, evidence failures, unscored retries, manifest strictness, journal protections, reference-manifest generation and fake calibration. One fake setup error was corrected before successful rerun.
- Reproduced WSB16-1 through the probe function with fake native APIs and through fake `run_case` results.
- `ruff check --no-cache .`: passed.
- `ruff format --check --no-cache src tests`: passed; **134 files already formatted**.
- `git diff --check 0b4ced5 02038e6`: **failed**, extra blank line at `docs/ollama/expected_hidden_totals_20261103.json:30`.
- Final SHA unchanged; detached worktree clean. No files changed.
- No Sandbox, model/Ollama, server/agent, stored worker answers, benchmark raw data, network or shares used. Full pytest suites and native oplock/process behavior were not executed.