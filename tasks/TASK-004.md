# TASK-004 — Task engine, Git and reports

Implement persistent task state transitions, task import/export, bounded retries, Git change inspection/checkpoint workflow, approved test command execution, Markdown reports and UI run controls. Respect security policy; no automatic push or deployment. Provide safe pause/cancel behavior and recovery after restart.

Acceptance: mocked multi-task run generates report; failures are bounded; restart recovers checkpoint; Git state remains consistent; tests pass.
