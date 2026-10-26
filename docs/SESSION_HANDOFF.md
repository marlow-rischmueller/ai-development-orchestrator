# Session handoff – real GitHub test and self-development analysis (2026-10-26 evening)

Read first in a new session, then `CLAUDE.md`, `IMPLEMENTATION_CHECKPOINT.md`,
`docs/SELF_DEVELOPMENT.md`, `docs/evidence/phase4-github-live/README.md`, `docs/ARCHITECTURE.md`,
`docs/SECURITY.md`. Requirements: core spec
(`docs/AIDO_Produktauftrag_und_technische_Spezifikation_2026-10-25.md`), phase 2 and phase 3 packages.

## Git state

- Work branch `feat/phase4-github-selfdev` (from `feat/phase3-autonomy` @ `133b1cc`), pushed to
  `origin`. Not merged anywhere. `feat/phase3-autonomy` is still not merged into
  `feat/autonomous-orchestrator` (do it after the user looked at both phases).
- `main` (local and `origin/main` = `7f876b3`) untouched. No PR in the AIDO repository.
- Session exports (`*_AIDO_Claude_Session.txt`) are the user's files – never commit them.

## Demo setup used for the GitHub test (outside the repository)

- Private repository `marlow-rischmueller/aido-github-demo` (throw-away; user may delete it).
- Local clone `C:\Users\Darts\Projects\AIDO-GitHub-Demo`, AIDO data `C:\Users\Darts\Projects\AIDO-GitHub-Demo-Home`
  (own `config.yaml`, port 8765). Started with
  `AIDO_HOME=<that folder> .venv\Scripts\python.exe -m aido serve`.
- GUI driver and screenshots were in the session scratchpad (not kept).

## Deliberate decisions – do not redo without new evidence

- Loopback stays blocked in the sandbox (AIDO's API is unauthenticated for local processes);
  asyncio tests therefore run in environment B outside the sandbox, by the user, with every AIDO
  instance stopped. A different port is no protection.
- Test split by markers, not by deleting/skipping tests; the conftest guard makes unmarked
  loopback use fail fast instead of hanging.
- Previous decisions of phase 3 still hold (WSL2 postponed, merge = fast-forward push of the
  verified commit, no force, Codex usage via `codex app-server` read-only only).
- Reviews of AIDO: detached worktree per commit, `codex exec -m gpt-6.1-sol -c
  model_reasoning_effort=high -s workspace-write`, prompt via stdin.
- Shell pitfall: script edits through Bash heredocs mangle backslashes – use the Edit/Write tools.

## Open points

- E1 reviewer file-size limit (split `scheduler.py`/`storage/engine.py` or raise limits).
- E2 environment B stays manual (recommended).
- E3 user-maintained "project rules for agents" (the worker does not load `CLAUDE.md`).
- Stable instance not set up yet (`docs/SELF_DEVELOPMENT.md` section 4).
- One unidentified failure in environment B (1 of 5 runs).
- GitHub: successful *automatic* merge, protected branches, "changes requested" only simulated;
  no AIDO function to continue after the base branch moved on GitHub (manual resolution).
- WSL2 isolation still a user decision.
