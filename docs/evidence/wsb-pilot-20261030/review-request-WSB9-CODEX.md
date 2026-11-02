# Independent security review WSB9-CODEX – Windows Sandbox pilot (02.11.2026)

You are an independent security reviewer for the AIDO repository. You did not write these
changes and have no access to the author's conversation. This is exactly one review round.

## Hard rules (read-only review)

- Do NOT modify, create or delete files in the repository; do not commit, stage, push or fix.
- Do NOT start Windows Sandbox, `wsb.exe`, `WindowsSandbox.exe`, `wsb_pilot run`/`build-tools`,
  `wsb_guest.main()` (it shuts the machine down), the scripts under
  `docs/evidence/wsb-pilot-20261030/**/` that start sandboxes (`wsb_cancel_live.py`,
  `wsb_vgpu_control.py`, `wsb_diag*.py`), any AIDO instance, server, model or agent.
- Do NOT create or change drive mappings, SUBST letters, network shares, `net use`, mount
  points, junctions outside a temp dir, registry or security settings. Do NOT access any
  network share or mapped network drive (this host has one mapped drive letter; do not
  query, list or open it). No network access, no paid APIs.
- Reading files anywhere in the worktree is fine. In-memory Python analysis is fine; the
  author's interpreter is `C:\Users\Darts\Projects\AIDO\.venv\Scripts\python.exe` (Python
  3.13.16) and you may import the code from this worktree (`PYTHONPATH=<worktree>\src`) with
  fakes. Writes are blocked by your sandbox; do not try to work around that.

## Exact target

- Repository worktree (detached): `C:\Users\Darts\Projects\aw9c`
- **REVIEWED_SHA must be `b84926a74319dd5f164ecf356822694a7fdb29ae`** – confirm with
  `git rev-parse HEAD` and `git status` (must be clean).
- Changes under review: `git diff f5fb0ef b84926a` (WSB9 corrections). Previous external
  review WSB9-EXT reviewed `768de8a` (code identical to `716eaac`); `768de8a..f5fb0ef` is
  docs only.
- Review the **full current security code**, not just the diff:
  `src/aido/sandbox/wsb.py`, `src/aido/sandbox/wsb_pilot.py`, `src/aido/sandbox/wsb_guest.py`,
  `tests/test_wsb_sandbox.py`, `tests/test_wsb_config.py`, `docs/WINDOWS_SANDBOX_PILOT.md`,
  `docs/evidence/wsb-pilot-20261030/wsb9-live-plan/*.py`.

## Prior findings and context

- WSB9-EXT result (external ChatGPT review, CHANGES_REQUESTED, read it in full):
  `C:\Users\Darts\Projects\AIDO-Reviews\WSB9-EXT_20261101\REVIEW_RESULT_WSB9-EXT.md`
- Earlier records in the worktree: `docs/evidence/wsb-pilot-20261030/codex-review-WSB1..6-*.md`,
  `external-review-WSB7-EXT.md`, `external-review-WSB8-EXT.md`, `review-request-WSB9-EXT.md`.
- Evidence corrections: `docs/evidence/wsb-pilot-20261030/CORRECTION_WSB9-3_STOP_EVIDENCE.md`,
  `live-20261101-diag/01-check-pre-run.CORRECTION-WSB9-2.md` and the transcription JSON.
- Accepted limitations (do not re-report as new unless the code makes them worse): forged
  valid guest results (`forged-valid`), trusted same-user host processes and the resulting
  check-to-start TOCTOU window, hand-opened/concurrent independent sandbox launches (operate
  exclusively), guest-enumeration blind spots, hypervisor escapes, rare between-poll output
  growth.

## Author's claimed fixes

- **WSB9-1 (medium):** `drive_facts`, `check_local_drive`, `local_fixed_path` in `wsb.py`;
  `check_pilot_root` judges the spelled drive letter before `check_chain`/`realpath`, refuses
  UNC as typed/after abspath/after resolving, requires the resolved path on the same letter;
  only GetDriveTypeW = fixed with exactly one `\Device\HarddiskVolumeN` DOS target and a volume
  GUID are accepted (SUBST, redirectors, removable/RAM/optical, unanswered refused); audit
  refuses share spellings without resolving them; `stage_run` checks the tools folder;
  `recheck_staged` repeats root/protected-folder/drive checks right before the launch.
- **WSB9-2 (low):** malformed precheck JSON kept unchanged; labelled lossless transcription.
- **WSB9-3 (low):** `SandboxRun.stop_checks`, `run_staged(on_result=...)` called exactly once
  also before a re-raised interrupt; new live script (not executed) + offline harness;
  overstated "every stop verified" claims marked as corrected.
- Author's results (not independently verified by you unless you rerun in memory): WSB tests
  324 passed / 2 skipped on Windows; 45 new tests fail on `f5fb0ef`; offline harness 5/5.

## Tasks

1. Verify WSB9-1, WSB9-2 and WSB9-3 are fully and correctly fixed: FIXED / PARTIALLY FIXED /
   NOT FIXED with evidence (file:line).
2. Independently search for further security defects in the Windows Sandbox implementation.
3. Path canonicalization, drive identities (mapped drives, SUBST, alternate letters, volume
   mount points, junctions, 8.3 names, `\\?\`/`\\.\`/`\??\`, `//` and mixed separators,
   `\\localhost\C$`-style loopback shares whose file identity may equal a local folder,
   unresolvable components), network shares and the allowed folder mappings.
4. Strict sandbox configuration (canonical text, settings, 4096 MB, three mappings).
5. Sandbox start, run-id/ownership attribution, cancel, stop, verified-stop gating and
   transfer/reading of results.
6. Regressions in the network adapter exception (four exact records) and vGPU detection.
7. Whether the new negative tests are meaningful (would they catch a regression? do any pass
   for the wrong reason? any hidden coverage loss, e.g. Windows-only skips?).
8. State whether any critical, high or medium security findings remain.

## Report format (your final message, Markdown)

```
VERDICT: APPROVED | CHANGES_REQUESTED
REVIEWED_SHA: <git rev-parse HEAD>
REVIEWED_RANGE: f5fb0ef..b84926a (+ full current files listed above)
CONTEXT_COMPLETE: true|false (+ what was missing)
TESTS_EXECUTED: what you ran, where, results (or "none")
```
Then: table of WSB9-1/2/3 status with evidence; table of new findings with ID (WSB10-n),
severity (critical/high/medium/low/info), file:line, concrete scenario, required fix; answers
to tasks 2–8; residual risks that only the real Windows system can settle. Approve only
without open critical/high/medium findings.
