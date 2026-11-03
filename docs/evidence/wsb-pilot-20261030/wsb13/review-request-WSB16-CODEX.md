# Independent review WSB16-CODEX – release gate for the minimal answer driver (03.11.2026)

You are an independent security and functional reviewer for the AIDO repository; you did not
write this code. This round decides whether the Windows Sandbox pilot plus the minimal answer
driver may execute **24 stored, untrusted LLM worker answers** (Python edits to small benchmark
projects; tests run only inside a fresh Windows Sandbox, 4096 MB, network and vGPU disabled,
three audited mapped folders: read-only tools, read-only input, writable output). Search
actively for counter-examples; do not trust the author's records.

Hard rules: read-only (no file changes, no commits). Do NOT start Windows Sandbox, wsb.exe,
`wsb_pilot run`, `wsb_guest.main()`, `aidobench answers run --execute`, `aidobench campaign run`,
any model/Ollama call, AIDO server or agent; no stored worker answers, no benchmark raw data,
no network or network shares. In-memory Python with fakes and the repository tests are fine
(interpreter `C:\Users\Darts\Projects\AIDO\.venv\Scripts\python.exe`,
`PYTHONPATH=<worktree>\src;<worktree>\benchmarks\ollama`; pytest with `--basetemp` under the
worktree, e.g. `.pt`).

Target: worktree `C:\Users\Darts\Projects\aw16c` (detached), **REVIEWED_SHA must be
`a2eecd1cd04809b516797d22949a9bdd4ea67cac`** (`git rev-parse HEAD`, clean). Code state = `8b4b5b4`
(later commits are docs only).

## Context (in the worktree)

- `AGENTS.md`, `docs/SECURITY.md`, `docs/WINDOWS_SANDBOX_PILOT.md`,
  `docs/WSB_ANSWER_DRIVER_DESIGN_2026-11-02.md`, `docs/ollama/CAMPAIGN_PREP_20261103.md`.
- History and previous reports: `docs/evidence/wsb-pilot-20261030/wsb13/` (WSB13_RECORD.md,
  codex-review-WSB13/14/15-CODEX-*.md, claude-subagent-review-SUB-d048898.md,
  review-request-WSB16-EXT.md, WSB13_LIVE_PLAN.md) and `docs/evidence/wsb-pilot-20261030/wsb10/`
  (the external WSB10-EXT findings WSB13-1…6 are listed in WSB13_RECORD.md).
- Code: `src/aido/sandbox/` (wsb.py, wsb_pilot.py, wsb_guest.py, verify.py),
  `benchmarks/ollama/aidobench/wsbdriver.py`, CLI `answers …` in `benchmarks/ollama/aidobench/runner.py`,
  `benchmarks/ollama/aidobench/campaign.py` (`export`), tests `tests/test_wsb*.py`,
  `tests/test_wsb_answer_driver.py`, `tests/test_ollama_worker_v2_campaign.py`.
- Your last round (WSB15-CODEX on `02038e6`) confirmed WSB15-1…8 FIXED and raised WSB16-1.
  Not yet independently reviewed: `d048898` (WSB16-1 + journal summary) and `8b4b5b4`
  (SUB-1…4 from an internal Claude subagent) – `git diff 02038e6 8b4b5b4`.

## Tasks

1. WSB16-1 and SUB-1…4: FIXED / PARTIALLY / NOT FIXED with file:line evidence; regressions.
2. Whole-driver gate (not only the diff): untrusted answer import (text only, chain/link/
   hard-link/size/hash binding), host never executes or imports answer code, staging into an
   immutable controlled copy, one fresh sandbox per answer, never two sandboxes, bounded
   runtime and output volume, settled-only outcomes, integrity rechecks, restart gate
   (`unresolved`), journal (no repeated execution, halt until acknowledged), `Unscored` vs.
   failure, approval + `--execute`, provenance per run (answer sha, task, model digest, code SHA),
   `export_campaign` (only new files, no raw data overwritten).
3. Stop and integrity conditions: is it impossible that an untrusted result is read/parsed
   or counted before `stopped=true`, `client_ended=true`, `cleanup_complete=true` are verified?
   Does any failed/unclear stop end the whole run (no further sandbox start)?
4. WSB13-2 (blocked native calls on the output share are abandoned, not cancelled): is the
   residual risk bounded and honestly disclosed? Can it lead to a further sandbox start or a
   `completed`/`settled` result?
5. Result integrity: every result `guest_reported` / `provisional` / `accepted=false`;
   plausibility check (`expected_hidden_total`) presented honestly; the known `forged-valid`
   limit (the guest can forge a valid-looking test report) stated wherever results are shown.
6. Is the prepared live plan (`WSB13_LIVE_PLAN.md` steps 0–4 incl. oplock probe and reference
   trial) safe and sufficient as the supervised step before the 24 stored answers?

## Report format (exactly)

```
VERDICT: APPROVED | CHANGES_REQUESTED
REVIEWED_SHA: <sha>
CONTEXT_COMPLETE: true|false (+ what is missing)
FINDINGS: (id WSB17-<n>, severity critical|high|medium|low, file:line, scenario, required fix) or "none"
STATUS_OF_PREVIOUS: WSB16-1, SUB-1..4 each FIXED / PARTIALLY FIXED / NOT FIXED + evidence
SUFFICIENT_FOR_REFERENCE_TRIAL: yes|no (+ conditions)
SUFFICIENT_FOR_24_STORED_ANSWERS: yes|no (+ conditions, assuming the live plan passes)
TESTS_EXECUTED / LIMITS
```

APPROVED only without open critical/high/medium findings. This review does not itself
authorize execution; the author's gate additionally requires the live plan to pass.
