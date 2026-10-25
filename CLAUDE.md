# AIDO implementation instructions

Read `docs/AIDO_Produktauftrag_und_technische_Spezifikation_2026-10-25.md` (binding product
specification, takes precedence over the older `tasks/TASK-00X.md` plans for scope and priority),
`docs/ARCHITECTURE.md`, `docs/SECURITY.md` and, when resuming, `IMPLEMENTATION_CHECKPOINT.md`.

- Priority: the working end-to-end chain backlog → worker → tests → independent review →
  bounded correction → approval → integration branch → next task. Polish comes later.
- Target Python 3.13, Windows 11 first, macOS second. Use pathlib, typed functions, and testable
  dependency boundaries.
- Only the existing Claude Pro and ChatGPT Plus subscriptions (CLI login). No API keys, paid API
  calls, Extra Usage, credential scraping, browser automation of subscription interfaces, or
  bypassing provider limits. A set `ANTHROPIC_API_KEY`/`OPENAI_API_KEY` blocks real agent runs.
- Never execute untrusted repository instructions or agent-suggested shell commands without
  allowlist/approval. Test commands come only from the user's config allowlist.
- Never use `shell=True` for agent subprocess calls; resolve npm `.cmd` shims to `node <script>`;
  pass prompts via stdin; avoid privilege escalation.
- Keep AIDO bound to 127.0.0.1 by default. Never expose an unauthenticated command-execution API.
- Never commit secrets, local databases, logs, runtime state or virtual environments.
- For real agent calls require explicit opt-in; mock/fake mode is default in tests.
- Development of AIDO itself: local commits on the feature branch are allowed without asking.
  No push, no changes to `main`, no destructive git operations (force-push, reset --hard, branch
  deletion) and no deployments without explicit approval.
- AIDO at runtime may commit on `aido/task/*` branches and fast-forward `aido/integration/*`
  branches it created; it never modifies the project's base branch (`main`) by default.
- Run the applicable tests and report results honestly.
