# TASK-003 — Agent adapters

Implement typed adapter protocol and deterministic MockAgent. Add Claude CLI and Codex CLI adapters only after checking installed non-interactive command syntax (`--help`); use subprocess argument lists, cwd, timeout, cancellation, structured outputs where supported. Real calls require explicit opt-in. Codex review must use read-only permissions/sandbox. Tests mock all subprocess invocations.

Acceptance: mock end-to-end call works without usage; doctor detects both CLIs; real adapters fail safely on unsupported flags, missing auth or limit errors.
