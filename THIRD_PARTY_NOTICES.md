# Third-party notices

AIDO does not include third-party source code. It depends on the following packages (declared in `pyproject.toml`,
installed from PyPI); each keeps its own license.

| Package | Used for | License |
|---|---|---|
| fastapi | web API and dashboard server | MIT |
| starlette | ASGI toolkit (via FastAPI) | BSD-3-Clause |
| uvicorn | ASGI server | BSD-3-Clause |
| pydantic, pydantic-core | data validation | MIT |
| PyYAML | configuration | MIT |
| typer, rich, click, shellingham | command line | MIT / MIT / BSD-3-Clause / ISC |
| tzdata (Windows) | time zone data | Apache-2.0 |
| pytest, httpx, ruff (development) | tests and linting | MIT / BSD-3-Clause / MIT |
| playwright (optional browser tests) | dashboard end-to-end tests | Apache-2.0 |

## External tools

AIDO calls the separately installed command-line tools **Claude Code** (Anthropic) and **Codex CLI** (OpenAI), and
on development branches optionally an **Ollama** server, as external programs. They are not part of this repository; their own licenses and
terms of service apply, and each user is responsible for using them within those terms.

All product names belong to their respective owners.
