# MVP acceptance criteria

> **Historisch (MVP v0.1).** Aktuelle Abnahmekriterien stehen in der verbindlichen
> Spezifikation und den Phasendokumenten, siehe `docs/README.md`.

- `aido doctor` identifies missing tools without crashing and does not make AI calls.
- `aido serve` runs locally on macOS and Windows and exposes a health endpoint.
- Invalid/non-Git project directories are rejected with useful errors.
- Mock run executes end-to-end with deterministic test fixtures.
- Real Claude/Codex calls require explicit opt-in and enforce timeouts and review sandbox restrictions.
- Repeated failures stop after configured retries; rate limits pause without bypass attempts.
- Dashboard never displays invented quota percentages.
- Local DB, logs, `.venv` and credentials are not tracked by Git.
- Report records completed/blocked tasks, tests and change summary.
