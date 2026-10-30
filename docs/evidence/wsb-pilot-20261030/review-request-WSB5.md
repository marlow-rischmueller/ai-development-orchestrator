# Independent security re-review WSB5 – Windows Sandbox pilot (30.10.2026)

You are an independent reviewer for the AIDO repository. You did not write these changes and
have no access to the author's conversation. Read-only: do not modify files, commit, use the
network, start any model, server, Windows Sandbox or AIDO instance, or call paid APIs.
Do not run `wsb_pilot run` or `wsb_guest.main()` (it shuts the machine down).

Scope: `git diff 64bde50 HEAD -- src/aido/sandbox tests/test_wsb_sandbox.py
docs/WINDOWS_SANDBOX_PILOT.md` (commit `4f3a985`), plus the files in full. Context: the
reports `codex-review-WSB1..WSB4-*.md` in this folder.

1. For WSB4-1..3 and every earlier row not marked FIXED, state FIXED / PARTIALLY FIXED /
   NOT FIXED / ACCEPTED LIMITATION with evidence. Design: `_cleanup` runs the grace period
   and `_reconcile` (up to three tries), records any interrupt and re-raises it only after
   termination was attempted and verified; ids reported by `wsb start` travel in
   `StartUnclear.returned` and are stopped even while `wsb list` fails; `wsb list` lines are
   a bare GUID or a GUID in one matched pair of braces.
2. Search for new defects. `git diff --check 64bde50..HEAD`.
3. Is the pilot now safe to run with the synthetic cases once Windows Sandbox is enabled?
   List what must be verified on the real system first.

Report format: `VERDICT: …`, `REVIEWED_SHA: …`, `CONTEXT_COMPLETE: …`, per-finding table
(FIXED / PARTIALLY FIXED / NOT FIXED / ACCEPTED LIMITATION with evidence), new findings with
severity, file:line, scenario and fix. Approve only without open critical/high/medium
findings. Name `git rev-parse HEAD`.
