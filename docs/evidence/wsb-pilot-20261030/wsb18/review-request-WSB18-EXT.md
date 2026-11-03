# External review WSB18-EXT – fixes of WSB17-EXT (WSB18-1…6) and release gate

You are an independent security and functional reviewer. You did not write this code and have
no access to the author's conversation or machine. Search actively for counter-examples; treat
every author statement (records, commit messages, this file) as a claim to verify.

## Purpose

The user approved, **conditionally**, executing 47 stored untrusted LLM worker answers (Python
edits to small benchmark projects) in Windows Sandbox (fresh sandbox per test run, 4096 MB,
network and vGPU disabled, three audited mapped folders: read-only tools, read-only input,
writable output) – only after: no open critical/high/medium finding in sandbox and driver code,
an independent review of the exact current state, Windows tests and live evidence for this
scope, binding of code/tests/config/review to the exact SHA, verified termination of sandbox and
host client, and no untrusted result processed before stop and integrity conditions hold.

Your previous review **WSB17-EXT** (`context/REVIEW_RESULT_WSB17-EXT.md`, on `49d399f`) returned
CHANGES_REQUESTED with WSB18-1…4 (medium) and WSB18-5/6 (low). The author's fixes and an internal
Claude subagent check (SUB18, not independent) are in this commit.

## What is new in this package (you asked for primary evidence)

- `provenance/branch.bundle`: `git bundle` of the branch – `git clone provenance/branch.bundle r`
  then verify `reviewed_sha`, `git log`, `git diff 49d399f <reviewed_sha>`; compare `repo/` with
  `git archive`. `provenance/release.json`: output of `aidobench answers release` on the reviewed
  SHA (release block the driver would require). `provenance/ls-tree.txt`: blob ids of the release scope.
- `evidence/raw/`: unmodified Windows artifacts: Suite A logs (`pytest -q` output), the live runs
  of 03.11.2026 on `2459f5e` (pilot stdout/stderr, `report.json` of each pilot run, the cancel /
  Ctrl+C report), the oplock probe report, both reference-trial folders (`manifest-approved.json`,
  `journal.jsonl` with `sandbox_start`/`sandbox_end` incl. stop checks, client state, digests;
  `run.out`/`run.err`), the per-run folders `runs/<id>/` (staged input, generated `sandbox.wsb`,
  guest `out/` incl. `result.json`; the 48 MiB `flood.bin` is replaced by its size and sha256 in
  `runs-omitted.txt`) and the guest `tools-manifest.json`. These runs predate the WSB18 fixes;
  no live run was made on the reviewed code (see `WSB18_LIVE_PLAN.md`).
- `REPRODUCE.md`: test commands.

No stored model answer, no benchmark raw data and no credential is included.

## Tasks

1. WSB18-1…6 and SUB18-M1/M2/L1–L5: FIXED / PARTIALLY / NOT FIXED with file:line evidence and
   counter-examples. In particular:
   - WSB18-1: `wsbdriver.release_identity`, `check_runtime`, `check_release`, `run_series`
     (order: approval → reference counts → release → lock → journal → preflight/tools → per-answer
     re-check). Any way to execute code other than the approved commit while passing?
   - WSB18-2: `protocol.check_path`/`apply_edits` against Windows devices, ADS, aliases, case.
   - WSB18-3: **still open by the author's own assessment** – verify that nothing claims a hard
     bound; assess the variants in `WSB18_RECORD.md` §2 and say which you would accept.
   - WSB18-4: `wsb.ExclusiveLock` with a `Global\` named mutex (ctypes) + profile file lock.
   - WSB18-5: `run_staged(pre_read=…)` before `read_result`; WSB18-6: disclosure on every record.
2. Whole-gate re-check of sandbox lifecycle, stop/integrity ordering and result handling as in
   WSB17-EXT (regressions only, unless you find new issues).
3. Primary evidence: do the raw artifacts support the claims in `WSB17_RECORD.md` /
   `WSB18_RECORD.md` (stops verified, client ended, digests, reference trial)? What is missing?
4. Is `WSB18_LIVE_PLAN.md` sufficient and minimal as the live evidence for the 47 answers?
5. Given WSB18-3: under which explicit condition (variant A/B, or an explicit user acceptance of
   the soft bound) could the 47 answers be released?

## Report format

```
VERDICT: APPROVED | CHANGES_REQUESTED
REVIEWED_SHA: <from MANIFEST.json, verified against provenance/branch.bundle: yes|no>
CONTEXT_COMPLETE: true|false (+ what is missing)
FINDINGS: id WSB19-<n>, severity, file:line, description, scenario, required fix
STATUS_OF_PREVIOUS: WSB18-1..6, SUB18-M1, SUB18-M2
EVIDENCE_ASSESSMENT: which claims the raw artifacts support / do not support
WSB18_3_DECISION: which variant (or explicit residual acceptance) suffices
SUFFICIENT_FOR_LIVE_PLAN: yes|no (+ conditions)
SUFFICIENT_FOR_47_STORED_ANSWERS: yes|no (+ conditions)
TESTS_EXECUTED: what you ran and where
```

APPROVED only without open critical/high/medium findings. Write `REVIEW_RESULT_WSB18-EXT.md`.
