# Independent review request – Ollama integration and one-shot GPU benchmark (29.10.2026)

You are an independent reviewer for the AIDO repository. You did not write these changes and
you have no access to the author's conversation. Read-only: do not modify files, commit, use
the network, start any model, server or AIDO instance, or call paid APIs.

## Scope

Range `8b1fdf5..29d4ada` on branch `feat/ollama-integration-20261029` (`git log --oneline
8b1fdf5..29d4ada`, `git diff 8b1fdf5 29d4ada`). Name `git rev-parse HEAD`. Binding context:
`AGENTS.md`, `docs/SECURITY.md`, `docs/ARCHITECTURE.md`, `docs/ollama/ARCHITECTURE.md`,
`docs/ollama/BENCHMARK_PROTOCOL.md` (pre-registered benchmark rules),
`docs/ollama/IMPLEMENTATION_STATUS.md`. Product requirements in short: Ollama (a server in
the home LAN) becomes a third provider the user can choose per role (planner, worker,
reviewer); the model never gets shell/Git/file-system access; local reviews are advisory by
default and bind only after proven suitability plus explicit per-project activation; no
silent switch to Claude/Codex; an unreachable server leads to a persistent waiting state with
backoff and a maximum, no endless retries or double starts; no cloud models, no paid APIs.
Benchmark: each task at most once per model version (tag + digest) across all profiles and
sessions, disjoint A/B task sets, GPU residency gate before every call, adaptive stages,
raw data outside Git.

## Focus

1. **Security of the product adapter** (`src/aido/agents/ollama/`): endpoint validation and
   the plain-HTTP restriction, no proxies, credentials/paths refused, cloud-model refusal,
   refusal of prompts containing credential-like text, cancellation, timeouts, error
   categories. Edit protocol (`edits.py`): can an answer write outside the worktree, into
   `.git`/hidden/config/secret files, via symlinks/junctions, Windows device names, ADS
   (`:`), trailing dots/spaces, case tricks, or leave partial writes? Context selection for
   the worker: can secrets or hidden files reach the prompt?
2. **Gate** (`engine/gate.py`, `assessments.py`, callers in `verification.py`/`finalize.py`):
   is a local approval ever accepted without `ollama_binding_reviews`, the exact
   `tag@digest` in the project list and a PASS assessment with objective + Claude + Codex
   evaluations? Is coverage/`context_complete` still required? Mock mode? Can an assessment
   file or settings change bypass this? Are objections from local reviews handled safely?
3. **Waiting for the server** (`task_outcome._wait_for_local_server`, `RunState.WAITING_PROVIDER`,
   scheduler/service/narrative/UI): no double starts, technical retries untouched, bounded
   wait, survives restart, interplay with pause/stop/resume, scheduler lease and recovery.
   Is `ProjectSettings` validation (no `auto` for Ollama, versions) and the routing change
   for Ollama safe? Any regression for Claude/Codex paths?
4. **Web/GUI** (`web/ollama_api.py`, `static/js/*.js`): read-only, no endpoint change via API,
   no unsafe DOM use, correct handling when the server is down or not configured.
5. **Benchmark harness** (`benchmarks/ollama/aidobench/campaign.py`, `store.py`, `gpu.py`,
   `report.py`, `review.py`, `runner.py`): is the one-shot rule really enforced (ledger
   claimed before sending, crash/outage/timeouts, concurrent runners, network share
   failures, spool and sync)? Atomic, never-overwrite writes and path validation? GPU gate
   interpretation (HYBRID / UNVERIFIABLE / attestation) and that every scored call is
   preceded by a residency check? Do the adaptive rules and A/B assignment match
   `BENCHMARK_PROTOCOL.md`? Do blind packages leak model identity? Is the export (PASS/FAIL
   only with all components) correct?
6. **Tests**: are the new tests meaningful (`tests/test_ollama_*.py`)? Loopback tests marked
   for environment B? Hidden coverage loss in the replaced benchmark tests?

Known and documented, not a finding by itself: AIDO's sandbox verification fails on this
machine with Codex CLI 0.165.0, so worker hidden tests are not executed (cases stay
`PENDING_SANDBOX`); a live benchmark campaign is running from a frozen worktree.

## Report format

`VERDICT: APPROVED` or `VERDICT: CHANGES_REQUESTED`, `REVIEWED_SHA: <sha>`,
`CONTEXT_COMPLETE: true|false`, then findings with severity (critical/high/medium/low),
file:line, concrete scenario and suggested fix. Approve only without critical/high/medium
findings. State what you checked and what you could not check.
