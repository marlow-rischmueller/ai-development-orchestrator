# Security and safety requirements

1. Web server listens on `127.0.0.1` only by default. Network exposure requires separate security design and authentication.
2. Treat target repositories, task text and agent output as untrusted. Prompt injection can appear in source comments, markdown, test output and logs.
3. No arbitrary shell commands from web requests or agent-generated content. User config provides an explicit allowlist of test commands. Never use `shell=True`.
4. Never read, log, commit, or transmit credentials from CLI auth stores, `.env`, SSH keys or git credential helpers.
5. Run agents in the minimum required permission mode. Review agents must be read-only. Avoid unrestricted bypass-permission modes.
6. Destructive operations, git push, branch deletion, package publication, deployment and access to production systems require manual approval.
7. Enforce per-run timeouts, maximum retries, max tasks per run and cancellation. On rate limits pause rather than hammer the service. Respect provider policies.
8. Redact secrets from reports/logs. Keep runtime data and SQLite out of Git.
9. Run automated tests against temporary repos; never modify a user's real project during tests.
10. For overnight runs, work in dedicated branches/worktrees and require clean working tree or explicit acknowledgement before starting.
