# Security and safety requirements

1. Web server listens on `127.0.0.1` only by default. Network exposure requires separate security design and authentication.
2. Treat target repositories, task text and agent output as untrusted. Prompt injection can appear in source comments, markdown, test output and logs.
3. No arbitrary shell commands from web requests or agent-generated content. User config provides an explicit allowlist of test commands. Never use `shell=True`.
4. Never read, log, commit, or transmit credentials from CLI auth stores, `.env`, SSH keys or git credential helpers.
5. Run agents in the minimum required permission mode. Review agents must be read-only. Avoid unrestricted bypass-permission modes.
6. Destructive operations, git push, branch deletion, package publication, deployment and access to production systems require manual approval. Within a registered project AIDO may, as part of a started run, commit on its own `aido/task/<id>` branches and fast-forward its own `aido/integration/<run>` branch after a passed review gate. It never merges into the base branch (`main`) and never force-updates or deletes branches.
11. Cost rule: only the CLI subscription logins (Claude Pro, ChatGPT Plus). When `ANTHROPIC_API_KEY`, `ANTHROPIC_AUTH_TOKEN`, `OPENAI_API_KEY` or `CODEX_API_KEY` is set, real agent runs are refused; these variables are also removed from every agent subprocess environment. Their values are never logged.
12. Executing agent-written code (tests) is only allowed for projects the user explicitly marked as trusted local code. AIDO has no verified sandbox for test execution on Windows; this mode is labelled "trusted, not isolated".
7. Enforce per-run timeouts, maximum retries, max tasks per run and cancellation. On rate limits pause rather than hammer the service. Respect provider policies.
8. Redact secrets from reports/logs. Keep runtime data and SQLite out of Git.
9. Run automated tests against temporary repos; never modify a user's real project during tests.
10. For overnight runs, work in dedicated branches/worktrees and require clean working tree or explicit acknowledgement before starting.
