# External review WSB10-EXT – Windows Sandbox pilot, host never follows guest-controlled links

You are an independent security reviewer (external ChatGPT review). You did not write this
code and have no access to the author's conversation. The package is self-contained; it does
not run anything on the author's machine.

## Package

- `MANIFEST.json`: sha256 of every file; `reviewed_sha` = the exact commit (`git archive`).
- `repo/`: `src/aido` (complete package), WSB tests (`tests/test_wsb_sandbox.py`,
  `test_wsb_config.py`, `test_wsb_nofollow.py`, `conftest.py`), `pyproject.toml`, `AGENTS.md`,
  `docs/WINDOWS_SANDBOX_PILOT.md`, `docs/SECURITY.md`, design draft
  `docs/WSB_ANSWER_DRIVER_DESIGN_2026-11-02.md` (planning only).
- `evidence/`: `wsb10/` (record, both Codex rounds verbatim with assessments, path-check and
  inspection scripts), `live-20261102-wsb10/` (raw live reports on the code commit),
  `wsb9-live-plan/` (cancel/Ctrl+C script and offline harness), earlier reviews WSB9-CODEX and
  WSB9-EXT, stop-evidence correction, previous full live results.
- `diff/`: `b84926a..HEAD` (this cycle) and `768de8a..HEAD` (since your last review WSB9-EXT)
  for `src` and `tests`, plus stat and log.
- `context/REVIEW_RESULT_WSB9-EXT.md`: your previous result.

## History in one paragraph

WSB9-EXT (on `768de8a`) requested WSB9-1…3; fixed in `b84926a`. Codex WSB9-CODEX (on
`b84926a`) reported WSB10-1 (reparse checks after resolution/bottom-up), WSB10-2 (completion
marker `exists()` follows links while the guest runs), WSB10-3 (stop counters); fixed in
`d669c03`. Codex R1 (`d669c03`) reported WSB11-1…5 (NT-namespace link targets, second-scan
loop, active-run ADS, auxiliary paths, recorder gap); fixed in `84d6a18`. Codex R2 (`84d6a18`)
reported WSB12-1 (UTF-16 name length → measurement bypass, medium), WSB12-2/3 (cleanup,
recorder, low), WSB12-4 (docs); fixed in `3c13416` **without further independent review** –
that is the main purpose of this review. Later commits are documentation only.

## Tasks

1. Verify WSB12-1…4 (and that WSB10-1…3, WSB11-1…5 stay fixed): FIXED / PARTIALLY / NOT FIXED
   with file:line evidence.
2. Independently review the complete host-side handling of guest-controlled data in
   `src/aido/sandbox/wsb.py`: `entry_facts`, `check_chain`, `_vet_resolution`/`_link_target`,
   `canonical`, `OutputWatch` (held handle, `FileFullDirectoryInfo` parsing, `NtCreateFile`
   relative opens, streams, hard links, names, `still_at_path`, `final_audit`, `read_result`),
   `_fd_of_regular`, `open_regular_nofollow`, the run lifecycle (`run_staged`, `_supervise`,
   `_reconcile`, `_stop_counted`, `_cleanup`, `_end_client`) and `wsb_pilot.py`
   (`tree_digest`, `run_case`, `host_baseline`, `check`, `build_tools`, `link-probe`).
3. Judge the negative tests in `tests/test_wsb_nofollow.py`: does the recorder really see every
   file-system entry point the code uses; would the tests catch regressions; any that pass for
   the wrong reason?
4. Judge the live evidence in `evidence/live-20261102-wsb10/` against the claims in
   `evidence/wsb10/WSB10_RECORD.md` §6 (11 starts, all stops verified; the guest could create
   hard links and ADS but no symlinks/junctions through the writable mapping).
5. Is the state sufficient as the base for the planned answer driver (design draft, not code)?
   Name the conditions.

## Accepted limitations (do not re-report unless the code makes them worse)

Forged valid guest results (`forged-valid`); trusted same-user host processes and check-to-use
windows on host-controlled paths; exclusive operation (no concurrent/hand-opened sandboxes);
guest-enumeration blind spots; hypervisor escapes; output growth between two polls; the
guest's own virtual disk growing on the host; fail-closed refusal when a protected profile
folder is a link that cannot be vetted locally; a handle possibly left open until process exit
after an asynchronous interrupt between `CreateFileW` return and ownership transfer.

## Report format (file `REVIEW_RESULT_WSB10-EXT.md`)

```
VERDICT: APPROVED | CHANGES_REQUESTED
REVIEWED_SHA: <MANIFEST reviewed_sha>
CONTEXT_COMPLETE: true|false (+ what was missing)
TESTS_EXECUTED: what you ran and where (or "none")
SUFFICIENT_AS_DRIVER_BASE: yes|no (+ conditions)
```
Then: status table of all prior findings; new findings (ID WSB13-n, severity critical/high/
medium/low/info, file:line, scenario, required fix); answers to tasks 2–5. Approve only without
open critical/high/medium findings.
