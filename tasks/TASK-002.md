# TASK-002 — Web dashboard and project registry

Implement FastAPI `aido serve` bound to 127.0.0.1 by default; health endpoint, simple HTML UI, SQLite schema and project registry. Validate local paths point to Git working trees. Include API/UI tests with temporary Git repos and TestClient. No agent calls.

Acceptance: browser opens dashboard; register/list projects; invalid paths rejected; restart preserves registry; tests pass.
