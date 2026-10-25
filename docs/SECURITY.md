# Security and safety requirements

1. The web server listens on `127.0.0.1` only by default. Network exposure requires a separate
   security design and authentication. Mutating requests must be same-origin (Host/Origin
   checks in `aido.web.app`).
2. Treat target repositories, task text, agent output, test output and review findings as
   untrusted. Prompt injection can appear in source comments, markdown, test output and logs;
   prompts frame them as data.
3. No arbitrary shell commands from web requests or agent-generated content. Test commands come
   only from the user's `config.yaml` allowlist and are referenced by id. Never `shell=True`.
4. Never read, log, commit or transmit credentials from CLI auth stores, `.env`, SSH keys or Git
   credential helpers. Agent subprocesses get the parent environment minus API keys, provider
   switches and every variable that looks like a token, secret, password or key (only
   `CLAUDE_CODE_OAUTH_TOKEN` is kept for the subscription login). Sandboxed project code gets an
   allowlisted minimal environment. Logs, live output and reports are redacted.
5. Agents run with the minimum tools for their role:
   - Claude Code worker: `--tools` limited to Read/Edit/Write/Glob/Grep (+ the shell tool only
     for the approved test command), `--permission-prompts none`, no MCP servers, no web tools;
     for isolated projects additionally `--restricted` (file tools confined to the worktree, no
     writes to Git or tool configuration, user/project settings not loaded) and the only
     runnable command is `aido sandbox-test`.
   - Claude Code reviewer/planner: `--restricted --tools Read,Grep,Glob`, fresh session, no
     session persistence, structured output.
   - Codex reviewer/planner: `--sandbox read-only`, ephemeral; for isolated projects without the
     shell tool (`--disable shell_tool`), so Codex cannot execute anything. Browser, computer-use,
     app and plugin tools are always disabled.
   - Codex worker: `--sandbox workspace-write`; refused for isolated projects (see 12).
6. Within a registered project AIDO may, as part of a started run, commit on its own
   `aido/task/<id>` branches and fast-forward its own `aido/integration/<run>` branch after a
   passed review gate. A target branch is only moved by a fast-forward to the tested and reviewed
   integration head: after an explicit confirmation in the GUI, or automatically when the
   project enables `merge_mode: target` - for the base branch (e.g. `main`) only with the
   separate `allow_base_branch_update` permission. Deleting branches is limited to AIDO's own,
   fully integrated branches after the user selected them. No push, force update, release or
   deployment.
7. Enforce per-run timeouts, maximum retries, max tasks per run and cancellation. On usage
   limits wait (until the reset time the CLI reports, otherwise with a conservative backoff)
   instead of retrying. Respect provider policies.
8. Redact secrets from reports/logs/live views. Keep runtime data and SQLite out of Git.
9. Run automated tests against temporary repos; never modify a user's real project during tests.
10. For overnight runs, work in dedicated branches/worktrees.
11. Cost rule: only the CLI subscription logins (Claude Pro, ChatGPT Plus). When
    `ANTHROPIC_API_KEY`, `ANTHROPIC_AUTH_TOKEN`, `OPENAI_API_KEY`, `CODEX_API_KEY` or a provider
    switch variable is set, real agent runs are refused; their values are never logged. The
    "Verfügbarkeit testen" model check makes one tiny subscription call and only on request.
12. Isolation of agent-written code (`isolation: sandbox`, the default):
    - Tests and the worker's self-tests run through `codex sandbox` with an AIDO permission
      profile: read access only to Windows runtime paths, the checkout/worktree and the runtime
      that runs the tests; write access only to the checkout/worktree; no network (loopback
      included). Child processes inherit the restrictions.
    - Before a run (at most every 6 hours) AIDO proves the boundary with probes inside the
      sandbox plus a baseline outside it: canary file, user profile listing, opening the agent
      CLIs' credential files (opened, never read), writes outside the workspace, internet, DNS,
      a loopback listener, a child process. The run is refused unless every conclusive probe is
      blocked. The result is shown in the GUI.
    - Limits: the agent CLIs themselves (Claude Code, Codex) run with the user's rights and are
      constrained by their own permission systems, not by the OS sandbox. Codex 0.164 cannot
      restrict reads in `codex exec`; therefore Codex never executes anything for isolated
      projects (reviewer/planner without shell, worker refused). The sandbox is provided by the
      installed Codex CLI (elevated/MXC backend on Windows); if it is not available or not
      verified, isolated runs are blocked.
    - `isolation: none` is only allowed with the explicit "trusted local code" confirmation and
      is labelled "ohne Isolation" everywhere.
