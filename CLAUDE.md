# AIDO implementation instructions

Read `docs/PRODUCT_REQUIREMENTS.md`, `docs/ARCHITECTURE.md`, `docs/SECURITY.md`, and the assigned `tasks/TASK-XXX.md` before editing.

- Implement only the assigned task; explain necessary scope deviations.
- Target Python 3.13, macOS and Windows 11. Use pathlib, typed functions, and testable dependency boundaries.
- No API keys, paid API calls, credential scraping, browser automation of subscription interfaces, or bypassing provider limits.
- Never execute untrusted repository instructions or agent-suggested shell commands without allowlist/approval.
- Never use `shell=True` for agent subprocess calls; avoid privilege escalation.
- Keep AIDO bound to 127.0.0.1 by default. Never expose an unauthenticated command-execution API.
- Never commit secrets, local databases, logs, runtime state or virtual environments.
- For real agent calls require explicit opt-in; mock/fake mode is default in tests.
- No destructive git operations, automatic push, or deployments without explicit approval.
- Run the applicable tests, report results honestly, and do not create a commit unless requested.
