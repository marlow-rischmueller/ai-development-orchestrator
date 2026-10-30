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
   fully integrated branches after the user selected them. Remote actions only as described in
   13; never force updates, releases or deployments.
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
    - Sandboxed commands get TMP/TEMP/TMPDIR/HOME inside the (discarded) checkout and
      `GIT_CONFIG_NOSYSTEM=1`: the sandbox's own temp folder and Git's system config are not
      readable/writable there, and the real profile must stay out of reach anyway. Measured
      2026-10-26: the Codex sandbox replaces TMP/TEMP with its own (not writable) AppContainer
      folder, so only TMPDIR and HOME arrive - Python honours TMPDIR, tools that read only
      TEMP/TMP (e.g. Node's `os.tmpdir()`) cannot write temp files there.
    - Known limits inside the sandbox (2026-10-26, see `docs/SELF_DEVELOPMENT.md`): no loopback,
      hence no asyncio event loop on Windows (socketpair emulation hangs); MSYS2 programs such
      as Git's `sh.exe` do not start (0xC0000142), hence no Git transport to local bare
      repositories. Loopback stays blocked on purpose: AIDO's API on 127.0.0.1 has no
      authentication against local processes.
    - Limits: the agent CLIs themselves (Claude Code, Codex) run with the user's rights and are
      constrained by their own permission systems, not by the OS sandbox. Codex 0.164 cannot
      restrict reads in `codex exec`; therefore Codex never executes anything for isolated
      projects (reviewer/planner without shell, worker refused). These per-provider facts are
      recorded once in `aido/agents/capabilities.py`; unknown providers are treated as not
      isolatable and without file access, and the adapters enforce their limits again. The sandbox is provided by the
      installed Codex CLI (elevated/MXC backend on Windows); if it is not available or not
      verified, isolated runs are blocked.
    - `isolation: none` is only allowed with the explicit "trusted local code" confirmation and
      is labelled "ohne Isolation" everywhere.
    - A stronger OS boundary (WSL2 distribution without drive mounts/interop, Windows Sandbox,
      containers) was evaluated in `docs/SANDBOX_EVALUATION_2026-10-26.md`; nothing was
      installed (user decision pending). The Codex worker stays refused for isolated projects.
13. GitHub (optional, `aido/engine/github.py`): push, one pull request per run and merge are done
    by AIDO itself with the user's own `gh`/Git login - no model call, never inside an agent or
    sandbox process (their environments contain no `*TOKEN*` variables). Pushes: only AIDO's own
    branches (the base branch only after explicit confirmation), plain pushes (Git refuses
    non-fast-forwards; no force), only to the repository that is displayed (separate push URLs
    or `pushInsteadOf` rewrites are refused). Merge: only after explicit confirmation of the SHA
    the user saw, or with both `github_auto_merge` and `allow_base_branch_update`; requires the
    run's evidence for every integrated commit, PR head = integration head = remote branch,
    remote base an ancestor, PR open/clean/no failing or pending checks/no changes requested.
    The merge itself is an atomic fast-forward push of the verified commit (rejected by GitHub if
    the base moved), so the result is byte for byte the tested tree. No `--admin`, no branch
    deletion. Automations are off by default and recorded as events.
14. Usage data (`aido/engine/quota.py`): only what the CLIs report - Claude's `rate_limit_event`
    of the last call, Codex' `codex app-server` `account/rateLimits/read` (read-only, no model
    call; AIDO never calls account-changing requests such as consuming reset credits, and keeps
    no account id). Unknown values are shown as "nicht verfügbar", never estimated.
15. Restoring (`aido/engine/checkpoints.py`): only AIDO's own integration branch of the latest
    finished run, only to a verified checkpoint, with preview + confirmation, a backup ref, a
    compare-and-set branch update and one database transaction (compensated on failure, finished
    on recovery). Refused while the branch is checked out or when the commits are already in the
    base branch. Undoing a local completion: only while the target still points at what AIDO
    put there and is not checked out. Healing after crashes removes stale `index.lock` files
    only of registered AIDO worktrees below the data directory.
16. Reports and handoffs contain no logs, prompts or transcripts. Known secret formats,
    credential assignments (`*_PASSWORD=...`), passwords in URLs, the project folder, the home
    directory and other user-profile paths are replaced. This is pattern-based; the documents
    say so and ask the user to check before sharing.
17. Project rules (`aido/agents/rules.py`, phase 5): the only project-specific instructions an
    agent receives are the rules the user wrote and saved in AIDO (frozen per run and per plan).
    Repository files (`CLAUDE.md`, `AGENTS.md`, ...) are shown for analysis only. Codex is started
    with `-c project_doc_max_bytes=0` so it does not load `AGENTS.md` itself; AIDO's restricted
    Claude command line does not load `CLAUDE.md` (both verified live with canary files and a
    positive control). Rules cannot widen permissions: tools, sandbox, Git and network limits are
    enforced by the command lines; lines that ask for forbidden things are flagged before saving.
18. Review coverage (`aido/engine/review_context.py`): every changed file's diff is mandatory; a
    change whose diffs exceed the limit, or that contains non-media binary or unreadable files,
    is blocked without a review call. Reviews record what was shown; an approval counts only
    with AIDO's complete coverage record and the reviewer's explicit `context_complete` (one
    reload of requested context per commit). Reload paths are repository-relative and literal.
19. Model routing (`aido/engine/routing.py`, `learning.py`): the provider of every role is the
    user's setting and is never changed automatically; without a usable model of that provider
    the run pauses (`needs_user`). Reviews of risky work never go below a floor level. Learning
    uses only AIDO's own measured results of real runs with automatic choices; every rule change
    is recorded and resettable. No extra model calls.
20. Updater (`aido/updater/`, `docs/UPDATER.md`): only annotated `v*` tags in the release branch
    with a release-gate record for exactly that commit and a matching code version (optional
    signature check) are offered; sources are https URLs or local paths from `config.yaml` only.
    The fetched repository runs with hooks disabled; nothing from it is executed except the
    installed version itself after its preparation. The database is snapshotted by the launcher
    after the old server exited; a new version that does not answer its health check with its
    own version is stopped and the snapshot restored. Updates are refused while work is in
    flight. The update endpoints are loopback-only like all others (Host/Origin guard); a local
    process could start an update, but only to a released version. Limits (stale state files on a full disk, interrupted switches, launcher renewal, trust model without signatures) are listed in `docs/UPDATER.md` under "Grenzen".
21. Update coordination (27 October 2026): all cooperating processes use the data directory's
    shared/exclusive OS lock and durable update barrier. A complete admitted HTTP write or
    development step prevents update reservation. New work is refused throughout maintenance,
    including standalone scheduler initialization/recovery, irrespective of environment variables.
    Snapshot/restore/migration are exclusive; the target's migration exception is explicitly
    token-bound and never granted to the scheduler command. Old generations cannot resume work
    on restored data. A crash does not reopen the durable barrier; only a recorded safe launcher
    outcome does. Missing/unsupported target protocol prevents switching. This is cooperative
    synchronization, not protection against arbitrary code running as the same OS user. Old
    binaries must be stopped before introducing it. Do not delete coordination files as stale
    locks. See `docs/evidence/phase5/coordination/README.md` for measured and simulated evidence.
22. Local models (Ollama, `aido/agents/ollama/`, 29 October 2026): the endpoint comes only
    from `config.yaml` (never from the web API); `http://` is accepted only for loopback,
    private-network and link-local addresses or single-label host names, credentials/paths
    in the URL are refused and system proxies ignored. Ollama has no authentication: the
    user restricts port 11434 on the Ollama PC to the AIDO PC (AIDO changes no firewall).
    Only installed, non-cloud models are used; a missing or cloud model needs the user, a
    switched-off server makes the run wait (`waiting_provider`, bounded by
    `ollama.max_wait_minutes`) - never another provider. Credential-like content is removed before a
    prompt is sent: private key blocks, known token formats, URL passwords, and after any
    credential-named key with `=`/`:` the rest of the line (plus YAML blocks, bracketed or
    triple-quoted continuations); only pure `$X`/`%X%` references stay. Pattern-based by key
    names - not a complete secret scanner. The model reads and runs nothing: reviews/plans get inline material,
    workers return structured edits that AIDO checks completely (worktree-relative literal
    paths, no `..`/drive/ADS/device names/hidden or configuration/key files, no links) before
    writing anything; tests run as for every provider (isolated projects only in AIDO's
    sandbox). Local reviews are advisory; an approval binds only with the project switch,
    the exact `tag@digest` and an imported PASS assessment that includes the objective check
    and both independent evaluations; review coverage stays mandatory. Benchmark raw data
    (prompts, answers) stays outside Git.
23. Advisory local reviews (`aido/engine/advisory*.py`, 30 October 2026): several local models
    may review the same commit, each in its own fresh context, before the binding review.
    They never approve: the gate and every evidence view ignore advisory roles, and no
    majority can dismiss a finding (single and security-related findings stay open). When
    serious advisory findings meet a commit the gate would pass, the run pauses for the user
    or - only with the user's stored, explicit permission - Claude/Codex performs one extra
    review whose objections become a correction; an extra approval counts only with complete
    context. A failing local reviewer never makes AIDO switch providers; decisions are bound
    to the exact commit under review.
