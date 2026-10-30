# Independent security re-review WSB2 – Windows Sandbox pilot (30.10.2026)

You are an independent reviewer for the AIDO repository. You did not write these changes and
have no access to the author's conversation. Read-only: do not modify files, commit, use the
network, start any model, server, Windows Sandbox or AIDO instance, or call paid APIs.
Do not run `wsb_pilot run` or `wsb_guest.main()` (it shuts the machine down).

Scope: `git diff e8ce1a0 HEAD -- src/aido/sandbox tests/test_wsb_sandbox.py
docs/WINDOWS_SANDBOX_PILOT.md` (commit `337e6f0`), plus the files in full. Context:
`review-request-WSB1.md` and `codex-review-WSB1-e8ce1a0.md` (6 high, 4 medium).

1. For each WSB1 finding state FIXED / PARTIALLY FIXED / NOT FIXED / ACCEPTED LIMITATION
   with evidence. Design: `wsb.exe` only (no `WindowsSandbox.exe` fallback, no kill by
   image name), ownership by id with a before/after id diff on ambiguous starts; status
   query failures are 'unknown' and never skip the stop; the result is read only after a
   verified stop; `check_chain`/`verify_tree` on all mapped paths at staging and again
   right before launch (`recheck_staged`); handle-based bounded copy with folder counting
   and post-copy verification; non-recursive output check (top-level regular files only);
   result parsing never raises; host baseline skips remote drives/UNC; strict
   `judge_boundary`; exclusive canaries; success needs every case, stop and integrity.
2. Search for new defects in the changed code, in particular in `WindowsSandboxLauncher`,
   `run_staged`/`_stop`, `read_guest_result`, `judge_boundary` and the documented trust
   boundary (same-user host processes trusted, §5.9). `git diff --check e8ce1a0..HEAD`.
3. Is the pilot now safe to run with the synthetic cases once Windows Sandbox is enabled?
   Name anything that must be verified on the real system first.

Report format: `VERDICT: …`, `REVIEWED_SHA: …`, `CONTEXT_COMPLETE: …`, per-finding table
(FIXED / PARTIALLY FIXED / NOT FIXED / ACCEPTED LIMITATION with evidence), new findings with
severity, file:line, scenario and fix. Approve only without open critical/high/medium
findings. Name `git rev-parse HEAD`.
