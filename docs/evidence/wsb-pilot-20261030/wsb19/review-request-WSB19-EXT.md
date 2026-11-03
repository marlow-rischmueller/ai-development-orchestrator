# External review WSB19-EXT – output isolation on a dedicated VHDX (variant A) and release gate

You are an independent security and functional reviewer. You did not write this code and have
no access to the author's conversation or machine. Treat every author statement (records,
commit messages, this file) as a claim to verify; search actively for counter-examples.

## Context

Goal: execute 47 stored untrusted LLM worker answers (Python edits to small benchmark projects)
in Windows Sandbox – fresh sandbox per test run, 4096 MB, network and vGPU disabled, three mapped
folders (read-only tools, read-only input, writable output) – only after all release gates hold
(no open critical/high/medium finding, independent review of the exact state, Windows tests and
live evidence, SHA binding, verified stop of sandbox and host client, no result processed before
stop and integrity checks).

Your review **WSB17-EXT** found WSB18-1…6. The author's package **WSB18-EXT** (`776c03b`, code
`bb0cde9`; `context/`) fixed WSB18-1/2/4/5/6 and left **WSB18-3 open** (the 16 MiB output limit
was only polled; live evidence: 48 MiB written in one poll window). The user then decided:
**variant A** – the writable output on a dedicated fixed-size VHDX volume; variant B (results via
`wsb exec` stdout) only if simpler and equally safe (it is not: `wsb exec` returns no process
output per Microsoft's documentation); **variant E (accepting the soft bound) is not approved**.
No VHDX has been created yet (needs the user's explicit approval and an admin account); no live
run was made on the reviewed code.

## Package

- `MANIFEST.json` (sha256 of every file, `reviewed_sha`); `provenance/branch.bundle`
  (`git clone` it, verify the SHA, `git diff bb0cde9 <reviewed_sha>`), `provenance/ls-tree.txt`,
  `provenance/release.json` is **absent** on purpose: `answers release` now refuses without an
  approved output volume, which does not exist yet.
- `repo/`: complete `src/aido`, `benchmarks/ollama`, `tests`, docs incl.
  `docs/evidence/wsb-pilot-20261030/wsb19/` (record, VHDX design + setup/rollback plan, live plan).
- `evidence/raw/`: unedited Suite A logs, the live artifacts of 03.11.2026 on `2459f5e`/`c8190be`
  (pilot reports, journals with start/stop/client/digests, `runs/<id>/`, tools manifest) – they
  predate variant A; `REPRODUCE.md`.
- `context/`: WSB17-EXT result, WSB18-EXT task, earlier results.

## Tasks

1. Variant A code (`git diff bb0cde9 <reviewed_sha>`): `wsb.VolumeFacts`, `_volume_facts`,
   `_disk_descriptor` (ctypes, `IOCTL_STORAGE_QUERY_PROPERTY` offsets), `load_output_volume`,
   `check_output_volume`, layout changes in `audit_config`/`stage_run`/`recheck_staged`;
   driver `approved_output_volume`, release key `output_volume`; pilot `volume-fill`,
   `host_exposure`, `volume-spec`. Can the writable mapping ever lie outside the approved volume,
   can a non-VHDX or a different volume pass, can answers run without the volume?
2. Is the resulting host exposure bound sound and honestly stated (`DISCLOSURE.host_output_bound`,
   docs)? What residuals remain (TOCTOU of letter-based queries, VHDX location/type verified only
   at setup, full volume)?
3. Setup/rollback plan `VHDX_OUTPUT_VOLUME.md` §3 (diskpart, ACL, letter after reboot, admin
   needs, system impact): correct and minimal? Anything unsafe or missing?
4. Regressions of WSB18-1…6 fixes and of the stop/integrity ordering.
5. Is `WSB19_LIVE_PLAN.md` (V0–V4, 14 starts) sufficient live evidence for the 47 answers, and
   what exact criterion should V4 (`volume-fill`) meet?

## Report format

```
VERDICT: APPROVED | CHANGES_REQUESTED
REVIEWED_SHA: <from MANIFEST.json, verified against provenance/branch.bundle: yes|no>
CONTEXT_COMPLETE: true|false (+ what is missing)
FINDINGS: id WSB20-<n>, severity, file:line, description, scenario, required fix
STATUS_OF_PREVIOUS: WSB18-1..6, SUB18-M1/M2, SUB19-M1..M3
SETUP_PLAN_OK: yes|no (+ required changes)
SUFFICIENT_FOR_LIVE_PLAN: yes|no (+ conditions)
SUFFICIENT_FOR_47_STORED_ANSWERS_AFTER_LIVE_PLAN: yes|no (+ conditions)
TESTS_EXECUTED: what you ran and where
```

APPROVED only without open critical/high/medium findings. Write `REVIEW_RESULT_WSB19-EXT.md`.
