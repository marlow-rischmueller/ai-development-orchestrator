# Independent security re-review WSB4 – Windows Sandbox pilot (30.10.2026)

You are an independent reviewer for the AIDO repository. You did not write these changes and
have no access to the author's conversation. Read-only: do not modify files, commit, use the
network, start any model, server, Windows Sandbox or AIDO instance, or call paid APIs.
Do not run `wsb_pilot run` or `wsb_guest.main()` (it shuts the machine down).

Scope: `git diff f06d40b HEAD -- src/aido/sandbox tests/test_wsb_sandbox.py
docs/WINDOWS_SANDBOX_PILOT.md` (commit `4fcc7b0`), plus the files in full. Context:
`codex-review-WSB1-e8ce1a0.md`, `codex-review-WSB2-c3aa3a7.md`, `codex-review-WSB3-f06d40b.md`.

1. For WSB3-1..3 and every earlier row not marked FIXED, state FIXED / PARTIALLY FIXED /
   NOT FIXED / ACCEPTED LIMITATION with evidence. Design: `run_staged` takes its own id
   snapshot before every start; after any start attempt (success, `StartUnclear`, any
   exception incl. KeyboardInterrupt via `finally`) `_reconcile` stops every id new since
   the snapshot until successful queries show none for 20 s (late ids included; known own
   id stopped even while the state is unknown); otherwise `stop_failed` and no result is
   read. `wsb list` lines must be exactly one GUID (optionally in braces); undecodable
   output is replaced, not raised.
2. Search for new defects. `git diff --check f06d40b..HEAD`.
3. Is the pilot now safe to run with the synthetic cases once Windows Sandbox is enabled?
   List what must be verified on the real system first.

Report format: `VERDICT: …`, `REVIEWED_SHA: …`, `CONTEXT_COMPLETE: …`, per-finding table
(FIXED / PARTIALLY FIXED / NOT FIXED / ACCEPTED LIMITATION with evidence), new findings with
severity, file:line, scenario and fix. Approve only without open critical/high/medium
findings. Name `git rev-parse HEAD`.
