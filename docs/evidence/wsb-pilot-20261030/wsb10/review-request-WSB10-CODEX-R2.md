# Independent security review WSB10-CODEX-R2 – Windows Sandbox pilot (02.11.2026)

You are an independent security reviewer for the AIDO repository. You did not write these
changes and have no access to the author's conversation. This is review round 2, the **last**
approved round of this correction cycle – there will be no further automatic round, so report
everything you find, including low/info items, in this report.

## Hard rules (read-only review)

- Do NOT modify, create or delete files in the repository; do not commit, stage, push or fix.
- Do NOT start Windows Sandbox, `wsb.exe`, `WindowsSandbox.exe`, `wsb_pilot run`/`build-tools`,
  `wsb_guest.main()` (it shuts the machine down), or any script under
  `docs/evidence/wsb-pilot-20261030/**/` that starts sandboxes or changes the system
  (`wsb_cancel_live.py`, `wsb_vgpu_control.py`, `wsb_diag*.py`, `wsb10/wsb10_path_checks.py`
  – it creates a SUBST letter); no AIDO instance, server, model or agent.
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
- **REVIEWED_SHA must be `84d6a180ebdb8243e9e4a7804c743eb54d8647dd`** – confirm with
  `git rev-parse HEAD` and `git status` (must be clean).
- Changes since your round 1: `git diff d669c03 84d6a18` (one commit). Full cycle:
  `git diff b84926a 84d6a18`.
- Review the full current security code: `src/aido/sandbox/wsb.py`, `wsb_pilot.py`,
  `wsb_guest.py`, `tests/test_wsb_sandbox.py`, `tests/test_wsb_config.py`,
  `tests/test_wsb_nofollow.py`, `docs/WINDOWS_SANDBOX_PILOT.md`,
  `docs/evidence/wsb-pilot-20261030/wsb9-live-plan/*.py`.

## Your round-1 findings (result: `docs/evidence/wsb-pilot-20261030/codex-review-WSB9-CODEX-b84926a.md` is round 0; round 1 is not in this worktree, summary below)

Round 1 on `d669c03`: CHANGES_REQUESTED. WSB10-2 and WSB10-3 FIXED, WSB10-1 PARTIALLY FIXED.
- **WSB11-1 (medium):** NT-absolute link targets such as `\Device\Mup\server\share` were vetted
  as drive-root-relative (`C:\Device\Mup\…`) and then followed by `realpath`.
- **WSB11-2 (medium):** after a non-zero exec-client exit, a clean first/violating second scan
  took `continue` and bypassed cancellation and the deadline.
- **WSB11-3 (medium, conditional):** named-stream growth invisible during active monitoring;
  without `done` the final stream audit never ran.
- **WSB11-4 (medium):** `build_tools` wrote an existing manifest path; the prepared
  `wsb_cancel_live.py` read the manifest, created sources and wrote reports without chain checks.
- **WSB11-5 (low):** the test recorder did not treat a following `CreateFileW` as following;
  the junction-result test could pass after following because its target was a directory.

## Author's claimed fixes in `84d6a18`

- WSB11-1: `_link_target` refuses every target starting with `\` or `/` after the `\\?\`/`\??\`
  handling (root-relative and NT namespace alike; no guessing).
- WSB11-2: the extra look after a failed client is judged at once (violation or byte limit →
  `output_violation`, marker → `completed`, otherwise `launch_error`) and the loop breaks.
- WSB11-3: `OutputWatch.usage` lists the held handle, then opens each listed entry *relative
  to the held folder handle* (`NtCreateFile`, `RootDirectory` = folder handle, plain entry name
  only, `FILE_OPEN_REPARSE_POINT`, `FILE_READ_ATTRIBUTES|SYNCHRONIZE`, share all) on every
  poll: reparse/folder/device → violation, `NumberOfLinks != 1` → violation, any named stream
  on an entry or on the folder itself → violation; bytes = all streams. An entry that vanished
  between listing and opening is skipped while the guest may run and a violation in the strict
  post-stop audit. `read_result` opens `result.json` the same way (`FILE_NON_DIRECTORY_FILE`).
- WSB11-4: `build_tools` checks the manifest chain before copying and before writing;
  `wsb_cancel_live.py` checks chains before reading the manifest (non-following), creating
  sources and writing the report (exclusive create).
- WSB11-5: `create` added to the recorder's following APIs; new regular-file symlink test
  (skipped without symlink privilege); the misnamed ADS test renamed; active-run ADS tests for
  file and folder streams without a completion marker.

Author's results: WSB files 379 passed / 3 skipped; harness 5/5; ruff/format/diff check clean;
13 new WSB11 tests fail on `d669c03` (3 of them only through missing new API). Suite A on
`d669c03`: 1181 passed / 32 skipped / 214 deselected (on `84d6a18` running).

## Tasks

1. WSB11-1 … WSB11-5 and WSB10-1 … WSB10-3: FIXED / PARTIALLY FIXED / NOT FIXED with evidence.
2. Review the new native code: `_ntdll` structures (`UNICODE_STRING`, `OBJECT_ATTRIBUTES`,
   `IO_STATUS_BLOCK`), `NtCreateFile` argument order/types, NTSTATUS handling, handle leaks on
   every path (incl. interrupts), `_fd_of_regular`, `_streams` parsing, the folder-stream EOF case.
3. Search again for any remaining host access to guest-controlled data before a verified stop,
   any following open/stat/resolve of guest-controlled names, TOCTOU between listing and
   per-entry opens, and whether opening guest entries during the run can itself be abused
   (e.g. oplocks/blocking, names that are not plain, many entries, huge stream lists).
4. Regressions in configuration audit, staging, lifecycle (start, cancel, Ctrl+C, verified stop,
   residual processes, result gating), adapter exception, vGPU, limits.
5. Test effectiveness of the new/changed tests (would they catch a regression; pass for the
   wrong reason; hidden coverage loss).
6. State clearly whether any critical, high or medium findings remain.

## Accepted limitations (do not re-report unless the code makes them worse)

Forged valid guest results (`forged-valid`); trusted same-user host processes and the
resulting check-to-use TOCTOU windows on host-controlled paths; hand-opened/concurrent
independent sandbox launches (operate exclusively); guest-enumeration blind spots; hypervisor
escapes; output growth between two polls; the guest's own virtual disk growing on the host;
fail-closed refusal of pilot roots when a protected profile folder is a link that cannot be
vetted locally.

## Report format (your final message, Markdown)

```
VERDICT: APPROVED | CHANGES_REQUESTED
REVIEWED_SHA: <git rev-parse HEAD>
REVIEWED_RANGE: d669c03..84d6a18 (+ full cycle b84926a..84d6a18 and full current files)
CONTEXT_COMPLETE: true|false (+ what was missing)
TESTS_EXECUTED: what you ran, where, results (or "none")
```
Then: status table of all prior findings; table of new findings with ID (WSB12-n), severity
(critical/high/medium/low/info), file:line, concrete scenario, required fix; answers to tasks
2–6; residual risks only the real Windows system can settle. Approve only without open
critical/high/medium findings.
