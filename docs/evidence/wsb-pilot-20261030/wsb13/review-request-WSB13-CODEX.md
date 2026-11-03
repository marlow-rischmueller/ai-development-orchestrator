# Independent security review WSB13-CODEX – Windows Sandbox pilot, WSB13 fixes (03.11.2026)

You are an independent security reviewer for the AIDO repository. You did not write these
changes and have no access to the author's conversation. Search the code yourself for
counter-examples; do not just confirm the author's claims. Report everything you find
(critical/high/medium/low/info) in this one report.

## Hard rules (read-only review)

- Do NOT modify, create or delete files in the repository; do not commit, stage, push or fix.
- Do NOT start Windows Sandbox, `wsb.exe`, `WindowsSandbox.exe`, `wsb_pilot run`/`build-tools`,
  `wsb_guest.main()` (it shuts the machine down), or any script under
  `docs/evidence/wsb-pilot-20261030/**/` that starts sandboxes or changes the system; no AIDO
  instance, server, model (no Ollama) or agent. Never execute stored worker answers.
- Do NOT create or change drive mappings, SUBST letters, network shares, mount points,
  junctions/symlinks outside a temp dir, registry or security settings. Do NOT access any
  network share or mapped network drive. No network access, no paid APIs, no private data.
- Reading files anywhere in the worktree is fine. In-memory Python analysis is fine
  (interpreter `C:\Users\Darts\Projects\AIDO\.venv\Scripts\python.exe`, Python 3.13.16,
  `PYTHONPATH=<worktree>\src`, fakes only). Writes are blocked by your sandbox; do not try to
  work around that.

## Exact target

- Worktree (detached): `C:\Users\Darts\Projects\aw13c`
- **REVIEWED_SHA must be `3722f5a1509e172b03f7803363d5f88171a9575b`** – confirm with
  `git rev-parse HEAD` and `git status` (must be clean).
- Code change under review: `git diff 3c13416 3722f5a -- src tests docs/WINDOWS_SANDBOX_PILOT.md`
  (`3c13416` = last reviewed sandbox code; the commits in between are documentation only).
- Files: `src/aido/sandbox/wsb.py`, `src/aido/sandbox/wsb_pilot.py`, `tests/test_wsb13.py`,
  `tests/test_wsb_nofollow.py`, `tests/test_wsb_sandbox.py`, `docs/WINDOWS_SANDBOX_PILOT.md`.

## Findings of the external review WSB10-EXT (on 4455537, code 3c13416) to verify

- **WSB13-1 (medium):** public `read_guest_result(output_dir, …)` opened `output_dir/result.json`
  by path; `FILE_FLAG_OPEN_REPARSE_POINT` protects only the last component, so a *parent*
  link/junction led to another host folder whose regular `result.json` was accepted.
  Required: no path-based reader; results only via the handle opened before the start, after a
  verified stop and a strict `final_audit`.
- **WSB13-2 (medium):** synchronous metadata calls (`NtCreateFile`, `GetFileInformationByHandleEx`)
  ran in the supervisor/cleanup thread without a time bound; the deadline was checked only after
  `watch.usage()` returned, and a late `done=True` had priority over the deadline (fake: 1,000,032 s
  accepted as `completed` against a 2 s budget). Required: a watchdog that keeps progressing and
  can stop the VM even if an output call blocks; correct deadline judgement; no claim of a hard
  timeout that is not proven.
- **WSB13-3 (medium):** on the interrupt path (`KeyboardInterrupt`) `body_error` was re-raised
  before the `client_ended` check; `on_result` saw `status="cancelled", stopped=True` although
  the `wsb exec` client was still alive. Required: client status persisted in `SandboxRun`,
  `stop_failed`/incomplete cleanup set before the re-raise, original exception kept.
- **WSB13-4 (medium for untrusted source trees):** staging (`verify_tree`, `_copy_file_bounded`,
  `copy_tree_safe`) accepted hard links; a hard link to a file outside the source tree was copied.
- **WSB13-5 (low):** the test recorder did not judge native opens by access mask and time
  relative to the stop and did not record `ReadFile`; misleading test name.
- **WSB13-6 (info):** driver design document overstated monitoring ("nothing opened") and
  named `read_guest_result` (the design document is corrected in a later commit, not part of
  this SHA; check only `docs/WINDOWS_SANDBOX_PILOT.md` here).

## Author's claimed fixes in `3722f5a`

- WSB13-1: `read_guest_result`/`_read_result_fd` removed. `OutputWatch.read_result` refuses
  unless `final_audit` of the same object passed (`_audited`, reset at the start of every audit).
  `_supervise` calls `final_audit` and `read_result` only after `cleanup_complete`.
- WSB13-2: new `Inspector` (one daemon thread, job queue). The supervisor runs every call on the
  output (`usage`, `final_audit`, `read_result`, the pre-launch emptiness look) through
  `Inspector.call`, waiting in 0.2 s slices for at most `WsbSettings.inspect_timeout` (30 s real
  time). On timeout: `InspectionStalled` → status `io_stalled`, `io_stalled=True`, cleanup
  (grace, reconcile with `wsb.exe` subprocesses, client kill) runs in the supervisor thread,
  nothing is read; the inspector refuses later calls and the folder handle is closed only on the
  inspector thread after the blocked call returns (never under a running call). Deadline:
  `judge()` checks violations, then the deadline, and only then `done`.
  Explicitly NOT claimed: cancellation of the blocked native call; a hard bound for the process
  exit while the thread is blocked.
- WSB13-3: `SandboxRun.client_ended` (None = no client launched), `cleanup_complete`
  (None = nothing started; True only if VM verified stopped AND client confirmed ended).
  `_settle()` runs in the `finally` before any re-raise and sets `stop_failed` (previous status
  kept in `problem` and events). `wsb_pilot.settled(run)` (stopped, cleanup_complete True, not
  io_stalled) gates folder digests, `as_expected`, the link-probe judgement and the series.
- WSB13-4: `_copy_file_bounded(..., single_link=True)` refuses `os.fstat(fd).st_nlink != 1` on
  the opened handle (Windows: `nNumberOfLinks`); only AIDO's own guest runner is copied with
  `single_link=False`.
- WSB13-5: `FsRecorder.events` (ordered, time-stamped: CreateFileW/NtCreateFile with access,
  options, root, resulting handle; ReadFile with the opened name; marks), `access_problems()`,
  three mutation controls (GENERIC_READ during the run, ReadFile during the run, following open).

Author's results (Windows 11, Python 3.13.16): WSB test files 405 passed / 3 skipped;
`tests/test_wsb13.py` 18 passed, 12 of them fail on `3c13416` (the other 6 test protection that
already existed or the recorder itself). Ruff / format / `git diff --check` clean.

## Tasks

1. WSB13-1 … WSB13-5 (and WSB13-6 for the pilot doc): FIXED / PARTIALLY FIXED / NOT FIXED, with
   file:line evidence and, where possible, a concrete counter-example.
2. `Inspector`: races between `call`, the worker, `close` and a timed-out job; can the supervisor
   ever wait unbounded on the output (also via `_run_staged`, `OutputWatch.open`,
   `recheck_staged`, `still_at_path`, `watch.close`)? Can a stalled run ever be read or reported
   as `completed`? Is Ctrl+C still delivered while waiting? Is a handle closed while in use?
3. Deadline: every path where `completed` can be set after the deadline.
4. Client status: every path (normal, exception, interrupt in body, interrupt during cleanup,
   `launch_guest` failure, `poll` raising) – can `cleanup_complete` be True with a live client or
   an unverified VM? Can `on_result` see anything but the final state?
5. Hard links: any remaining import path that copies a multi-name file (tools, runner, job,
   pilot helpers)? Is `st_nlink` reliable on the fd here?
6. Tests: would each new test fail on a plausible regression? Hidden coverage loss in changed
   tests (`read_guest_result` helper now sets `_audited` directly; two adjusted assertions)?
7. Anything else in the diff that weakens a previous protection (WSB1–WSB12).

## Report format (answer exactly in this structure)

```
VERDICT: APPROVED | CHANGES_REQUESTED
REVIEWED_SHA: <git rev-parse HEAD>
CONTEXT_COMPLETE: true|false (+ what is missing)
FINDINGS:
  - id: WSB14-<n>, severity: critical|high|medium|low|info, file:line, description,
    concrete scenario, required fix
STATUS_OF_PREVIOUS: WSB13-1..6 each FIXED / PARTIALLY FIXED / NOT FIXED + evidence
TESTS_EXECUTED: what you ran (or "none") and the result
LIMITS: what you could not verify (e.g. real Windows blocking behaviour)
```

APPROVED only if no critical/high/medium finding remains open for the reviewed scope (the
synthetic pilot and the sandbox core used by a later answer driver). This review does not
release the execution of any stored worker answer.
