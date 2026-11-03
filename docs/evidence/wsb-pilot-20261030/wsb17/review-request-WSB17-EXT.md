# External review WSB17-EXT – release gate for executing 24 stored worker answers

You are an independent security and functional reviewer (external ChatGPT review). You did
not write this code and have no access to the author's conversation. The package is
self-contained; nothing runs on the author's machine. Search actively for counter-examples;
do not trust the author's records.

## Why this review

The user has approved, **conditionally**, the execution and objective scoring of 24 stored,
untrusted LLM worker answers (plus 12 newer ones) in Windows Sandbox. Conditions (user,
03.11.2026): no open critical/high/medium findings in the sandbox and driver code; an
independent review of the current security-relevant implementation; passing Windows tests and
the live evidence needed for this scope; code/tests/config/review bound to the exact SHA;
verifiable termination of sandbox and host client; no untrusted result processed before the
stop and integrity conditions hold. Each answer in a fresh sandbox, 4096 MB RAM, network and
vGPU disabled, no private host data mapped, offline audited tools only, immutable controlled
input copies, bounded runtime and output, never two sandboxes, never host execution, halt on
any unclear stop.

The last automatic round (Codex WSB16-CODEX on `a2eecd1`, report in
`repo/docs/evidence/wsb-pilot-20261030/wsb13/codex-review-WSB16-CODEX-a2eecd1.md`) returned
CHANGES_REQUESTED with WSB17-1 (medium, sandbox exclusivity not atomic), WSB17-2 (medium,
protocol failures dropped from the pass-rate denominator), WSB17-3/4 (low). The author fixed
them in `2459f5e`. The automatic re-review could not run (Codex usage limit reached). An
internal Claude subagent review of `2459f5e` (not independent of the vendor, not a release)
found SUB-M1 (medium: executing without `expected_hidden_total` let a forged pass go
unchecked) and SUB-L1 (low), fixed in `c8190be`. **This external review is the independent
review of the code state `c8190be`** (the reviewed SHA in `MANIFEST.json` is the docs commit
on top of it; `git diff c8190be <reviewed_sha>` touches docs only).

## Package

- `MANIFEST.json`: sha256 of every file; `reviewed_sha` = the exact commit (`git archive`).
- `repo/`: `src/aido` (complete), `benchmarks/ollama` (harness incl. `aidobench/wsbdriver.py`,
  `aidobench/evaluation.py`, suites, tasks), relevant tests, `pyproject.toml`, `AGENTS.md`,
  `docs/SECURITY.md`, `docs/WINDOWS_SANDBOX_PILOT.md`, driver design, campaign prep, evidence
  folders `wsb13/` (previous reports and requests, live plan) and `wsb17/` (this request, record).
- `diff/`: `a2eecd1..reviewed_sha` (src, tests, benchmarks) and `3c13416..reviewed_sha` for
  the whole driver history, plus the log.
- `context/`: your earlier result WSB10-EXT; the external WSB16-EXT package (on `6f9cdfd`) was
  never answered and is superseded by this one.

## Tasks

1. WSB17-1…4 and SUB-M1/L1: FIXED / PARTIALLY / NOT FIXED with file:line evidence; regressions.
   In particular WSB17-1: `wsb.ExclusiveLock` (OS byte-range lock, held by `wsb_pilot.pilot`
   and `wsbdriver.run_series` around journal admission and the whole series), the empty-snapshot
   refusals in `run_staged` and `WindowsSandboxLauncher.start` (`StartRefused`: nothing started,
   nothing stopped, never settled), and the disclosed boundary for hand-opened sandboxes.
2. Whole-driver gate (not only the diff): untrusted answer import, host never executes or
   imports answer code, staging into immutable copies, one fresh sandbox per test run, never two
   sandboxes, bounded runtime/output, settled-only outcomes, integrity rechecks, restart gate,
   journal, unscored vs. failure, approval + `--execute`, provenance per run, export.
3. Stop/integrity: can any untrusted result be read, parsed or counted before
   `stopped`, `client_ended`, `cleanup_complete` are verified? Does any unclear stop end the
   whole series?
4. WSB13-2 residual (blocked native calls abandoned, not cancelled): bounded and disclosed?
5. Result integrity: `guest_reported` / `provisional` / `accepted=false` everywhere; plausibility
   only for claimed passes; the host-side text screen in `evaluation.py` presented as advisory.
6. Live plan `WSB13_LIVE_PLAN.md` (+ record `wsb17/WSB17_RECORD.md`, which lists any live runs
   done on `2459f5e` and the repeated reference trial on `c8190be`, trusted code only): sufficient as live evidence for this scope?

## Report format

```
VERDICT: APPROVED | CHANGES_REQUESTED
REVIEWED_SHA: <from MANIFEST.json>
CONTEXT_COMPLETE: true|false (+ what is missing)
FINDINGS: id WSB18-<n>, severity, file:line, description, scenario, required fix
STATUS_OF_PREVIOUS: WSB17-1..4, SUB-M1, SUB-L1
SUFFICIENT_FOR_REFERENCE_TRIAL: yes|no (+ conditions)
SUFFICIENT_FOR_24_STORED_ANSWERS: yes|no (+ conditions)
TESTS_EXECUTED: what you ran and where
```

APPROVED only without open critical/high/medium findings. Write the result as
`REVIEW_RESULT_WSB17-EXT.md` (the user puts it next to the ZIP).
