# Independent re-review WSB15-CODEX – fixes of your round WSB14-CODEX (03.11.2026)

You are an independent reviewer for the AIDO repository; you did not write these changes.
This is a narrow, final automatic round: verify the fixes of your previous findings and look
for regressions or new holes **in the changed code only**. Search for counter-examples.

Hard rules: read-only (no file changes, no commits). Do NOT start Windows Sandbox, wsb.exe,
`wsb_pilot run`, `wsb_guest.main()`, `aidobench answers run --execute`, `aidobench campaign run`,
any model/Ollama call, AIDO server or agent; no stored worker answers, no benchmark raw data,
no network or network shares. In-memory Python with fakes is fine (interpreter
`C:\Users\Darts\Projects\AIDO\.venv\Scripts\python.exe`, `PYTHONPATH=<worktree>\src;<worktree>\benchmarks\ollama`).

Target: worktree `C:\Users\Darts\Projects\aw14c` (detached), **REVIEWED_SHA must be
`02038e63aed924b35f03ae0ad0a0ca1ebb628d65`** (`git rev-parse HEAD`, clean). Diff: `git diff 0b4ced5 02038e6`.
Your previous report: `docs/evidence/wsb-pilot-20261030/wsb13/codex-review-WSB14-CODEX-0b4ced5.md`.

Author's fixes: WSB15-1 `Inspector.call` guards queueing + deadline; WSB15-2 `wsbdriver.unresolved()`
restart gate (halt/interrupted/integrity, sandbox_start without sandbox_end, unsettled
sandbox_end, unfinished answers, all since the last `acknowledged`; acknowledging writes
`acknowledged` after preflight); WSB15-3 `Unscored` → `answer_unscored` (infrastructure /
boundary_violation), no pass/fail, not retried unless `--retry-unscored`; WSB15-4 failed
`sandbox_end` write → halt; WSB15-5 short write fails; WSB15-6 replay checks st_nlink;
WSB15-7 exact schema type/approval keys/fullmatch/worker-only counts; WSB15-8 plan text.

Report exactly:
```
VERDICT: APPROVED | CHANGES_REQUESTED
REVIEWED_SHA: <sha>
FINDINGS: (id WSB16-<n>, severity, file:line, scenario, required fix) or "none"
STATUS_OF_PREVIOUS: WSB15-1..8 each FIXED / PARTIALLY FIXED / NOT FIXED + evidence
DRIVER_READY_FOR_SUPERVISED_TRIAL: yes|no (+ conditions; synthetic/reference answers first)
TESTS_EXECUTED / LIMITS
```
APPROVED only without open critical/high/medium findings. No execution of stored answers is
authorized by this review.
