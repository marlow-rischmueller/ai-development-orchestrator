# Independent security re-review WSB3 – Windows Sandbox pilot (30.10.2026)

You are an independent reviewer for the AIDO repository. You did not write these changes and
have no access to the author's conversation. Read-only: do not modify files, commit, use the
network, start any model, server, Windows Sandbox or AIDO instance, or call paid APIs.
Do not run `wsb_pilot run` or `wsb_guest.main()` (it shuts the machine down).

Scope: `git diff c3aa3a7 HEAD -- src/aido/sandbox tests/test_wsb_sandbox.py
docs/WINDOWS_SANDBOX_PILOT.md` (commit `3bdf10b`), plus the files in full. Context:
`codex-review-WSB1-e8ce1a0.md`, `codex-review-WSB2-c3aa3a7.md` (2 high, 2 medium open).

1. For each open WSB2 finding (WSB2-1..4) and the WSB1 rows marked PARTIALLY FIXED state
   FIXED / PARTIALLY FIXED / NOT FIXED / ACCEPTED LIMITATION with evidence. Design: strict
   `wsb list` parsing (empty output = none, otherwise one GUID per line, anything else
   raises); `start` raises `StartUnclear` with the pre-start id snapshot unless exactly one
   new id is returned and then listed; `run_staged` resolves ownership for up to 60 s and
   stops/verifies every owned id, reporting `stop_failed` when ownership or termination
   stays unknown; guest fact queries need an explicit JSON success record; the child report
   needs outcome `report` (exit 0) and flat JSON <= 4096 chars.
2. Search for new defects in the changed code. `git diff --check c3aa3a7..HEAD`.
3. Is the pilot now safe to run with the synthetic cases once Windows Sandbox is enabled?
   List what must be verified on the real system first.

Report format: `VERDICT: …`, `REVIEWED_SHA: …`, `CONTEXT_COMPLETE: …`, per-finding table
(FIXED / PARTIALLY FIXED / NOT FIXED / ACCEPTED LIMITATION with evidence), new findings with
severity, file:line, scenario and fix. Approve only without open critical/high/medium
findings. Name `git rev-parse HEAD`.
