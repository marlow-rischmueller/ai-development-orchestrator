# Independent security re-review WSB6 – Windows Sandbox pilot (30.10.2026)

You are an independent reviewer for the AIDO repository. You did not write these changes and
have no access to the author's conversation. Read-only: do not modify files, commit, use the
network, start any model, server, Windows Sandbox or AIDO instance, or call paid APIs.
Do not run `wsb_pilot run` or `wsb_guest.main()` (it shuts the machine down).

Scope: `git diff 4a0f02d HEAD -- src/aido/sandbox tests/test_wsb_sandbox.py
docs/WINDOWS_SANDBOX_PILOT.md`, plus the files in full. Context: `codex-review-WSB1..WSB5-*.md`.

1. For WSB5-1/2 and every earlier row not marked FIXED, state FIXED / PARTIALLY FIXED /
   NOT FIXED / ACCEPTED LIMITATION with evidence. Design: ownership is one shared set owned
   by `run_staged`; `WindowsSandboxLauncher.start(staged, owned)` adds every id that
   `wsb start` reports before the confirmation query; `_reconcile` adds discovered ids to
   the same set before stopping, so a retried cleanup stops them again, even while
   `wsb list` fails.
2. Search for new defects. `git diff --check 4a0f02d..HEAD`.
3. Is the pilot now safe to run with the synthetic cases once Windows Sandbox is enabled?
   List what must be verified on the real system first. Distinguish defects from residual
   risks that only the real system can settle.

Report format: `VERDICT: …`, `REVIEWED_SHA: …`, `CONTEXT_COMPLETE: …`, per-finding table
(FIXED / PARTIALLY FIXED / NOT FIXED / ACCEPTED LIMITATION with evidence), new findings with
severity, file:line, scenario and fix. Approve only without open critical/high/medium
findings. Name `git rev-parse HEAD`.
