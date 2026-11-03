# Independent review WSB14-CODEX – WSB14 fixes, minimal answer driver, worker-v2 campaigns (03.11.2026)

You are an independent security and functional reviewer for the AIDO repository. You did not
write these changes and have no access to the author's conversation. Search the code yourself
for counter-examples; do not just confirm the author's claims. Report everything you find in
this one report. This is the second and last automatic round of this cycle.

## Hard rules (read-only review)

- Do NOT modify, create or delete files in the repository; do not commit, stage, push or fix.
- Do NOT start Windows Sandbox, `wsb.exe`, `WindowsSandbox.exe`, `wsb_pilot run`/`build-tools`,
  `wsb_guest.main()` (it shuts the machine down), `aidobench answers run --execute`,
  `aidobench campaign run`, any Ollama/model call, AIDO server or agent, or any script under
  `docs/evidence/**` that starts sandboxes or changes the system. Never read or execute stored
  worker answers or benchmark raw data; no network access, no network shares or mapped drives.
- Reading files in the worktree is fine. In-memory Python analysis with fakes is fine
  (interpreter `C:\Users\Darts\Projects\AIDO\.venv\Scripts\python.exe`, Python 3.13.16,
  `PYTHONPATH=<worktree>\src;<worktree>\benchmarks\ollama`). Writes are blocked by your sandbox.

## Exact target

- Worktree (detached): `C:\Users\Darts\Projects\aw14c`
- **REVIEWED_SHA must be `0b4ced5cc764d7a84dfb174f4050a99751da37a7`** – confirm with
  `git rev-parse HEAD`; `git status` must be clean.
- Range: `git diff 3722f5a 0b4ced5` (three commits: `7da8a25` driver, `3f0ee5e` WSB14 fixes,
  `0b4ced5` worker-v2 campaign wiring). Your previous round reviewed `3722f5a`; your report is
  `docs/evidence/wsb-pilot-20261030/wsb13/codex-review-WSB13-CODEX-3722f5a.md`.

## Part A – WSB14 fixes (`src/aido/sandbox/wsb.py`, `wsb_pilot.py`, `tests/test_wsb13.py`, `tests/test_wsb_nofollow.py`)

Author's claims: WSB14-1 `Inspector.call` marks itself stalled when its wait is left by any
exception while the job is unresolved; `_run_staged`'s `finally` sets `run.io_stalled` before
`on_result`. WSB14-2 the marker sets interim `incomplete`; `completed` only after cleanup,
`final_audit` and a valid `read_result`; `run_staged` turns `incomplete` into
`cancelled`/`launch_error` on exceptional exits before `on_result`. WSB14-3 `client_state`
(`not_launched`, `unknown`, `not_created` only for `LauncherError`, `launched`, `ended`,
`alive`); `unknown` → `client_ended=False` → `stop_failed`. WSB14-4/5 tests; WSB14-6/7 docs.
Verify each as FIXED / PARTIALLY FIXED / NOT FIXED and look for new state-machine holes
(every path where `on_result` or the return value could claim more than was observed).

## Part B – minimal answer driver (`benchmarks/ollama/aidobench/wsbdriver.py`, CLI in `runner.py` `cmd_answers`, `tests/test_wsb_answer_driver.py`, design `docs/WSB_ANSWER_DRIVER_DESIGN_2026-11-02.md`)

Purpose: score stored worker answers (model-written, untrusted) with `scoring.score_worker`
(unchanged), using `WsbTestRunner` (one fresh sandbox per pytest call) instead of the host.
Requirements to check:

1. **Import:** manifest strictly validated (schema, exact fields, patterns, worker tasks only,
   no duplicate entry or campaign/task/model); answer file read from a local fixed drive with
   the chain checked before resolving, opened as itself, `st_nlink == 1`, size limit, SHA-256
   of exactly the bytes read equals the manifest; UTF-8. No answer directory is imported.
   Any way to make the driver read a file other than the named one, follow a link, or accept
   bytes that differ from the hash?
2. **Host safety:** nothing of the answer executes on the host; `score_worker` → `materialize`
   + `apply_edits` write fresh files in a host temp folder; `stage_run` copies them (links/hard
   links refused). Can an answer's edits make the staging copy include host data, escape the
   workspace, or influence pytest arguments (`guest_args`)?
3. **Gates:** only a run with `wsb_pilot.settled(run)` (VM verified stopped, client ended, not
   io_stalled) yields an outcome; input/tool digests rechecked; any other state → `DriverHalt`
   and the series stops; halt persists in the journal until `--acknowledge-halt`; finished
   answers (`answer_done`, key = entry + hash) never rerun; execution needs `approval` in the
   manifest *and* `execute=True`; `preflight` (pilot root ≠ repository, tools digest =
   manifest, wsb available, nothing running, RAM/disk). Find any path that starts a sandbox
   without these, continues after an unsettled run, or loses evidence on Ctrl+C.
4. **Result integrity:** every result `trust: guest_reported`, `provisional: true`,
   `accepted: false`; optional `expected_hidden_total` plausibility (`valid`). Is anything
   presented as more trustworthy than it is? Is an infrastructure outcome ever counted as a
   test result of the answer?
5. **Journal:** append-only, one write per record, chain/hard-link checks; corrupted lines.
6. **Provenance:** answer hash, task, model (+ digest or empty), campaign, entry, code digest,
   git head, tools digest, config hash, run ids – complete and unambiguous per run?

## Part C – worker-v2 in focused campaigns (`benchmarks/ollama/aidobench/campaign.py`, `tests/test_ollama_worker_v2_campaign.py`)

Claims: `campaign init --suite worker-v2` freezes profile `W` (32k context, A sampling, think
off) from the suite manifest and the counterbalanced goal/detailed assignment per model
(`workerv2.assignment` over the whole suite by `--models` order); `run_case` renders exactly
the planned wording, records `variant` + `prompt_sha256` in the claim and `variant`/`family`
in the verdict; worker answers stay `PENDING_SANDBOX`. Check: the one-shot ledger rule still
holds (no model/task measured twice, also across campaigns); the plan cannot be run with a
different wording than frozen; the harness digest covers the change; main-suite and
reviewer-order-v2 campaigns unchanged (profile A).

## Report format (answer exactly in this structure)

```
VERDICT: APPROVED | CHANGES_REQUESTED
REVIEWED_SHA: <git rev-parse HEAD>
CONTEXT_COMPLETE: true|false (+ what is missing)
FINDINGS:
  - id: WSB15-<n>, part: A|B|C, severity: critical|high|medium|low|info, file:line,
    description, concrete scenario, required fix
STATUS_OF_PREVIOUS: WSB14-1..7 each FIXED / PARTIALLY FIXED / NOT FIXED + evidence
DRIVER_READY_FOR_SUPERVISED_TRIAL: yes|no (+ conditions)  # synthetic answers first
TESTS_EXECUTED: what you ran (or "none") and the result
LIMITS: what you could not verify
```

APPROVED only if no critical/high/medium finding remains. A positive verdict does not release
the execution of any stored worker answer; that needs a separate user approval.
