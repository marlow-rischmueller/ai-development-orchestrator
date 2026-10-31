# External security review WSB7-EXT – Windows Sandbox pilot, live corrections (31.10.2026)

**Review type:** external ChatGPT review (temporary replacement for Codex reviews, user
instruction 31.10.2026). Not a Codex approval. AIDO's security and quality requirements are
unchanged.

You are an independent security reviewer. You did not write this code and have no access to
the author's conversation. Everything you need is in this ZIP. Do not assume anything that is
not in the files; if context is missing, say so and set `CONTEXT_COMPLETE: false`.

## Background

AIDO is a local orchestrator (Python 3.13, Windows 11). Model-generated code (24 stored
"worker" answers) must later be tested in an isolated environment. The chosen isolation is
**Windows Sandbox** driven only through Microsoft's `wsb.exe` CLI. The pilot code
(`src/aido/sandbox/wsb.py`, `wsb_guest.py`, `wsb_pilot.py`) was reviewed six times before
any real sandbox existed (WSB1–WSB5 changes requested, **WSB6 approved on `bcdb728`**; see
`context/previous-reviews/`). The real pilot with synthetic test cases ran on 31.10.2026 and
found three defects that the code reviews had not found. They were corrected in:

| Commit | Change |
|---|---|
| `b170783` | `WindowsSandboxServer.exe` (resident broker of the Store app 0.8.107.0) no longer counts as a running sandbox; clearer `check` note |
| `c4fd604` (+ `952c057` docstring) | No `LogonCommand` (it never runs under `wsb start` without `wsb connect`); after the confirmed start the host runs the fixed runner via `wsb exec --id <own id> -c <fixed command> -r System` (non-blocking `Popen`); a failed exec without `done` → `launch_error` + stop; the exec client is killed after cleanup |
| `cedb961` | `<VGpu>` → `<vGPU>` (case-sensitive; the misspelt element was silently ignored and the vGPU stayed **on** – the guest saw the host GPU); `audit_config` now accepts only the exact element names, each once, requires `MemoryInMB` and root `Configuration` |
| `0ba4b53` | `judge_boundary` requires a successful video query listing no hardware adapter (only names starting with `Microsoft `; live with vGPU off: empty list) |

Live evidence after the fixes (all 8 synthetic cases, cancel and Ctrl+C) is in
`evidence/LIVE_RESULTS_20261031.md` and `evidence/live-20261031/*.json`.

## Scope

- `diff/bcdb728..0ba4b53-sandbox.patch` (code + tests) – **primary scope**.
- Full current files under `repo/` at `REVIEWED_SHA` (see `MANIFEST.txt`): especially
  `repo/src/aido/sandbox/wsb.py`, `wsb_guest.py`, `wsb_pilot.py`,
  `repo/tests/test_wsb_sandbox.py`.
- Documentation: `repo/docs/WINDOWS_SANDBOX_PILOT.md`, `evidence/SECURITY_REPORT_20261031.md`.
- Out of scope: the rest of AIDO (included only so the tests import), Ollama benchmark code.

## Tasks

1. **Correctness and safety of each correction.** In particular:
   - Can the broker exclusion let the pilot start while another (e.g. hand-opened) sandbox
     runs, or make it stop a sandbox it does not own? Consider that sandboxes of the new
     app are listed by `wsb list` and that window/session processes are still checked.
   - `launch_guest` / `run_staged`: argument handling (no shell, fixed command, own id only),
     the non-blocking client, exit-code interpretation (`wsb exec` returns non-zero only for
     start failures; the guest's own code is only printed), the "done just now" race, the
     interaction with grace/reconcile/interrupt deferral from WSB4/WSB5 (is the exec client
     always killed? can an exception in `kill()` mask an interrupt or skip the stop?), and
     what happens if `launch_guest` raises after the sandbox started.
   - Audit strictness: can a configuration that weakens isolation still pass `audit_config`
     (misspelt/duplicate/extra elements, namespaces, comments, whitespace, child elements in
     the wrong place, `MappedFolders` content)? Is anything required by the user's approval
     (network, vGPU, clipboard, audio/video input, printer, protected client, 4 GB,
     read-only input/tools, exactly one writable empty output folder) not enforced?
   - Video rule in `judge_boundary`: sound as a check that the vGPU is off? False passes or
     false failures?
2. **Regression check** against the WSB1–WSB6 findings (`context/previous-reviews/`): did any
   of the four commits reopen an earlier finding? List any that did.
3. **Tests:** do the new/changed tests in `repo/tests/test_wsb_sandbox.py` cover the changes?
   Name missing negative tests. If you can execute Python: from `repo/`, with Python 3.13 and
   `pip install -e .[dev]` (or at least `pytest`, `fastapi`, `httpx`, `typer`, `pydantic`),
   run `python -m pytest tests/test_wsb_sandbox.py -q -p no:cacheprovider`. Author's result on
   Windows 11: **79 passed, 2 skipped** (symlink privilege missing). Several tests need Windows;
   on Linux many will be skipped or fail for platform reasons – report that, do not count it
   as a defect. **Never** call `wsb_guest.main()` (it shuts the machine down) and do not run
   `wsb_pilot run`.
4. **Evidence plausibility:** do the live reports support the claims in
   `LIVE_RESULTS_20261031.md` and `SECURITY_REPORT_20261031.md`? Is anything overstated?
5. **Decision question:** Is the Windows Sandbox boundary, as implemented at `REVIEWED_SHA`
   and evidenced live, sufficient to later execute the 24 stored model-generated worker
   answers (pytest only, one at a time, no network, 4 GB), given that a separate execution
   driver still has to be written and reviewed? State conditions and residual risks. The
   known limit "result can be forged by test code" (case `forged-valid`) is accepted as a
   measurement-validity limit, not a host-safety defect – say if you disagree.

## Required result file

Write **one** Markdown file named `REVIEW_RESULT_WSB7-EXT.md` in exactly this structure:

```
# REVIEW_RESULT_WSB7-EXT
REVIEW_TYPE: external ChatGPT review
VERDICT: APPROVED | CHANGES_REQUESTED
REVIEWED_SHA: <the SHA from MANIFEST.txt>
REVIEWED_RANGE: bcdb728..<REVIEWED_SHA>
CONTEXT_COMPLETE: true | false (+ what was missing)
TESTS_EXECUTED: yes/no (+ platform and exact result)

## Findings
| ID | Severity (critical/high/medium/low/info) | File:line | Scenario | Required fix |
(IDs WSB7-1, WSB7-2, …; "none" if none)

## Earlier findings reopened
(list or "none")

## Answers to tasks 1–5
...

## Decision question (task 5)
SUFFICIENT_FOR_24_ANSWERS: yes | yes-with-conditions | no
Conditions / residual risks: ...
```

Approve only if there is no open critical, high or medium finding.
