# Independent security review WSB10-CODEX-R1 – Windows Sandbox pilot (02.11.2026)

You are an independent security reviewer for the AIDO repository. You did not write these
changes and have no access to the author's conversation. This is review round 1 of at most
two approved rounds for this correction cycle.

## Hard rules (read-only review)

- Do NOT modify, create or delete files in the repository; do not commit, stage, push or fix.
- Do NOT start Windows Sandbox, `wsb.exe`, `WindowsSandbox.exe`, `wsb_pilot run`/`build-tools`,
  `wsb_guest.main()` (it shuts the machine down), or any script under
  `docs/evidence/wsb-pilot-20261030/**/` that starts sandboxes (`wsb_cancel_live.py`,
  `wsb_vgpu_control.py`, `wsb_diag*.py`); no AIDO instance, server, model or agent.
- Do NOT create or change drive mappings, SUBST letters, network shares, `net use`, mount
  points, junctions/symlinks outside a temp dir, registry or security settings. Do NOT access
  any network share or mapped network drive (this host has one mapped drive letter; do not
  query, list or open it). No network access, no paid APIs, no private user data.
- Reading files anywhere in the worktree is fine. In-memory Python analysis is fine; the
  author's interpreter is `C:\Users\Darts\Projects\AIDO\.venv\Scripts\python.exe` (Python
  3.13.16) and you may import the code from this worktree (`PYTHONPATH=<worktree>\src`) with
  fakes. Writes are blocked by your sandbox; do not try to work around that.

## Exact target

- Worktree (detached): `C:\Users\Darts\Projects\aw10c`
- **REVIEWED_SHA must be `d669c03109d9fceee93769a60256a3d7458b3be9`** – confirm with
  `git rev-parse HEAD` and `git status` (must be clean).
- Changes under review: `git diff b84926a d669c03` (one commit; `286b7b1` between them is
  documentation only: `git diff b84926a 286b7b1 -- src tests` is empty).
- Review the **full current security code**, not just the diff: `src/aido/sandbox/wsb.py`,
  `src/aido/sandbox/wsb_pilot.py`, `src/aido/sandbox/wsb_guest.py`, `tests/test_wsb_sandbox.py`,
  `tests/test_wsb_config.py`, `tests/test_wsb_nofollow.py` (new), `docs/WINDOWS_SANDBOX_PILOT.md`,
  `docs/evidence/wsb-pilot-20261030/wsb9-live-plan/*.py`.

## Prior findings to verify (your previous round, WSB9-CODEX on `b84926a`)

Result in the worktree: `docs/evidence/wsb-pilot-20261030/codex-review-WSB9-CODEX-b84926a.md`
and the author's assessment `codex-review-WSB9-CODEX-assessment.md`.

- **WSB10-1 (medium):** reparse validation after remote traversal (bottom-up `check_chain`;
  tools resolved by `local_fixed_path`/`realpath` before `check_chain`).
- **WSB10-2 (medium, conditional):** `(output_dir / "done").exists()` follows links while the
  guest runs (two sites in `_run_staged`).
- **WSB10-3 (low):** failed-list reconciliation branch suppressed stop errors without counting
  them and did not record returned stops.

## Author's claimed fixes (commit `d669c03`)

- `entry_facts()` reads one entry from its parent's listing (`FindFirstFileExW`, exact name,
  wildcard characters refused) – the entry is never opened. `check_chain()` refuses UNC/device
  spellings, judges the drive letter (`check_local_drive`) first, then checks components
  **top-down**, stopping at the first missing one.
- `canonical()` refuses UNC/device spellings untouched and calls `_vet_resolution()` before
  `realpath`: every reparse component on the way must be a symlink/junction whose target
  (read with `os.readlink`, never followed) is a local drive or `\\?\Volume{GUID}\` path that
  passes the same vetting (bounded to 32 links); UNC, `\\?\UNC\`, device, drive-relative,
  non-local drives and unknown reparse tags raise `WsbError`. Consequence: protected folders
  that are links to a share now make `check_pilot_root` fail closed instead of being resolved.
- `stage_run`/`recheck_staged` call `check_chain` on the tools and mapped folders before
  `local_fixed_path`; `runs` is checked before `mkdir(exist_ok=True)`; `audit_config` never
  lists an output folder whose chain failed.
- `OutputWatch`: the output folder is opened once before the start (`CreateFileW` with
  `FILE_FLAG_OPEN_REPARSE_POINT|BACKUP_SEMANTICS`, verified as a non-reparse directory) and
  every poll lists the entries of that handle (`GetFileInformationByHandleEx`
  `FileFullDirectory[Restart]Info`) – no child is opened, no path is resolved again. `done` is
  taken from the same listing as the link/size checks. After the verified stop only:
  `final_audit()` re-checks the folder identity (`check_chain` + `FileIdInfo` of path vs. held
  handle), lists again and opens every entry as itself: no reparse point, folder, device, hard
  link (`NumberOfLinks != 1`), alternate data stream, unusual name (trailing dot/space, DOS
  device names, control/stream characters), all-stream size within the limit. `result.json` is
  opened with `FILE_FLAG_OPEN_REPARSE_POINT` and refused unless a regular non-reparse file.
- `_stop_counted()`: identical stop accounting in both reconciliation branches;
  `WindowsSandboxLauncher.stop` raises `LauncherError` on a non-zero `wsb stop` exit.
- `wsb_pilot`: `tree_digest` walks via listings only, refuses links, opens files without
  following (digest identical for plain trees – verified against the real tool manifest);
  `run_case` digests mapped folders only after a verified stop (`None` otherwise, never
  `as_expected`); `host_baseline` skips paths whose links cannot be vetted
  (`skipped_unverifiable`); `check`, `build-tools`, canaries, sources, reports check chains
  first; new synthetic opt-in case `link-probe` (guest tries symlinks/junction/hard link/ADS in
  `C:\aido\out` pointing only at guest-only paths or the output folder itself; not in the
  default case list).

## Author's test results (not independently verified by you unless you rerun in memory)

Windows 11, author's venv: WSB files 364 passed / 2 skipped (symlink privilege); offline
cancel harness 5/5; ruff, format, `git diff --check` clean. Counter-check: of the first 38 new
tests, **33 fail on `b84926a`** (behavioural evidence on the old code: `realpath` of the tools
junction, `lexists` of `link\child`, `stat` of `out\done` three times, `stop_errors 0 == 30`),
5 pass there (positive controls / unchanged behaviour). The new tests record every
file-system call and assert nothing went *through* a forbidden link or touched its target.

## Tasks

1. WSB10-1, WSB10-2, WSB10-3: FIXED / PARTIALLY FIXED / NOT FIXED with evidence (file:line).
2. Independently search the full sandbox code for further defects, especially **host-side
   access to guest-controlled files**: any remaining path that opens, stats, resolves or lists
   something the guest can create or swap while it may still run; TOCTOU between listing and
   use; the ctypes structures/offsets (`WIN32_FIND_DATAW`, `FILE_FULL_DIR_INFO`,
   `FILE_STANDARD_INFO`, `FILE_STREAM_INFO`, `FILE_ATTRIBUTE_TAG_INFO`, `FILE_ID_INFO`) and
   handle/error handling (`INVALID_HANDLE_VALUE`, last-error, leaks, 32/64-bit).
3. Path canonicalisation and identities: `_vet_resolution`/`_link_target`/`_split_local`
   (relative, root-relative, `..`, volume GUID targets, 8.3 names, case), mapped drives, SUBST,
   UNC/loopback shares, mount points, missing components; can `realpath` still reach a share?
4. Sandbox start, run-id attribution, cancel/stop/Ctrl+C, verified-stop gating, no result
   reading or mapped-folder access before a verified stop, residual processes, limits on
   runtime/output/resources; regressions in configuration audit, adapter exception, vGPU.
5. Test effectiveness: would the new negative tests catch a regression? Do any pass for the
   wrong reason (e.g. the recorder missing an API the code uses)? Hidden coverage loss
   (module-wide Windows skip, markers)?
6. State clearly whether any critical, high or medium findings remain.

## Accepted limitations (do not re-report unless the code makes them worse)

Forged valid guest results (`forged-valid`); trusted same-user host processes and the
resulting check-to-use TOCTOU windows on host-controlled paths; hand-opened/concurrent
independent sandbox launches (operate exclusively); guest-enumeration blind spots; hypervisor
escapes; output growth between two polls; the guest's own virtual disk growing on the host.

## Report format (your final message, Markdown)

```
VERDICT: APPROVED | CHANGES_REQUESTED
REVIEWED_SHA: <git rev-parse HEAD>
REVIEWED_RANGE: b84926a..d669c03 (+ full current files listed above)
CONTEXT_COMPLETE: true|false (+ what was missing)
TESTS_EXECUTED: what you ran, where, results (or "none")
```
Then: table of WSB10-1/2/3 status with evidence; table of new findings with ID (WSB11-n),
severity (critical/high/medium/low/info), file:line, concrete scenario, required fix; answers to
tasks 2–6; residual risks only the real Windows system can settle. Approve only without open
critical/high/medium findings.
