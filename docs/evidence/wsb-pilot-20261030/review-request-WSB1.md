# Independent security review WSB1 – Windows Sandbox pilot (30.10.2026)

You are an independent security reviewer for the AIDO repository. You did not write this code
and have no access to the author's conversation. Read-only: do not modify files, commit, use
the network, start Windows Sandbox, any model, server or AIDO instance, or call paid APIs.
Do not run `wsb_pilot run` or `wsb_guest.main()` (it shuts the machine down).

Scope: `src/aido/sandbox/wsb.py`, `src/aido/sandbox/wsb_guest.py`,
`src/aido/sandbox/wsb_pilot.py`, `tests/test_wsb_sandbox.py`, `docs/WINDOWS_SANDBOX_PILOT.md`
(commit `e8ce1a0` on top of `915f7f6`). Read `AGENTS.md` and `docs/SECURITY.md` for the
project's boundaries. Windows Sandbox is **not installed** on this machine; nothing here has
run in a real sandbox yet.

Purpose: later run pytest on model-written Python code in a disposable Windows Sandbox VM
instead of on the host. User constraints: 4 GB RAM; networking, vGPU and clipboard disabled;
no private user folders, no AIDO data directory (`%LOCALAPPDATA%\AIDO`, `%APPDATA%\AIDO`), no
DevShare (`Z:` = `\192.168.178.41\DevShare`, also the Ollama host – must never be contacted),
no credentials, no uncontrolled writable host folders, fresh sandbox per run, time limits,
results treated as untrusted, original benchmark data never mapped.

Verify at least:

1. The rendered `.wsb` and `audit_config`: all sharing features off, exactly one writable
   mapping, all mappings inside the pilot root; XML escaping; can any input (run id, paths,
   pytest args) inject configuration or commands (`LogonCommand`, `wsb start --config`)?
2. `check_pilot_root` / `private_roots`: can a pilot root or mapped folder reach private
   folders, AIDO data, the repository, a network drive, or traverse a junction/symlink
   (including TOCTOU between check and mapping)?
3. `copy_tree_safe` and `stage_run`: links, devices, size limits, the guarantee that only a
   copy is mapped.
4. `run_staged` / `WindowsSandboxLauncher`: the sandbox is always stopped; a sandbox the
   pilot did not start is never stopped; timeouts, output flood, links in the output,
   cancellation; behaviour if `wsb.exe` output differs from expectations.
5. `read_guest_result` and `output_usage`: hostile output (links/junctions, huge files,
   swapped files, malformed JSON, deep nesting) must not make the host follow links, read
   outside the output folder, exhaust memory, or accept a forged result for another run.
6. `wsb_pilot`: probes are harmless, the host canary files are created and removed safely,
   `192.168.178.41` is never contacted, the host baseline really demonstrates that each
   probe would detect a leak, and `judge_boundary` cannot report success when a probe
   leaked or was inconclusive. Is anything claimed in the document that the code does not
   check?
7. Documented limitations in `docs/WINDOWS_SANDBOX_PILOT.md` §5 (forgeable result, guest
   admin account, flood between polls, clipboard only by configuration): correct and
   complete? Missing limitations?

Report: `VERDICT: APPROVED|CHANGES_REQUESTED|BLOCKED`, `REVIEWED_SHA`, `CONTEXT_COMPLETE`,
findings with severity (critical/high/medium/low), file:line, failure scenario, suggested
fix; what you checked and what you could not check (in particular anything that needs a real
Windows Sandbox). Approve only without open critical/high/medium findings.
