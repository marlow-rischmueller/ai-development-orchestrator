# Independent review request – Ollama preparation (phase 2, 29.10.2026)

You are an independent reviewer for the AIDO repository. You did not write these changes.
Read-only: do not modify files, commit, use the network, start any model or server, or call
paid APIs.

## Scope

Commit `4c5b44b` (`docs: prepare the Ollama integration and its local-model benchmark`)
on top of `0211b98`; review `git show --stat 4c5b44b` and `git diff 0211b98 4c5b44b`. Name
`git rev-parse HEAD`. This is **preparation**: no product code for Ollama may exist, no model
may have been called, and no benchmark result may be presented as a measurement.

## Focus

1. **Product boundary**: does the commit change AIDO's product behaviour (anything under
   `src/`)? It should not. `pyproject.toml` only adds `benchmarks/ollama` to pytest's
   `pythonpath`/Ruff configuration and excludes fixtures/tasks from Ruff – any side effect on
   packaging, the wheel or the sandboxed test environment A?
2. **Safety of the tool** `benchmarks/ollama/aidobench`: can `run` send anything without
   `--endpoint` and `--confirm-model-calls`? Endpoint validation, system proxies ignored,
   cloud-model refusal (`is_cloud_model`), raw files never overwritten, edit protocol
   (`protocol.py`) path confinement (absolute, `..`, drive letters, backslashes, protected
   files, symlinks via `resolve`), scoring runs only the task's own tests in a temp copy.
3. **Benchmark validity**: are the 20 tasks sound (worker tasks unsolved at start and solved
   by the reference; reviewer defects real and not caught by the visible tests; controls
   really correct; planner checks fair)? Wrong hidden tests, ambiguous specs, keyword
   matching that is trivially gamed or unfairly strict? Is the aggregation (`aggregate.py`:
   severe cap, success, Wilson bound, suitability, fastest suitable) consistent with
   `docs/ollama/BENCHMARK.md`?
4. **Architecture plan** `docs/ollama/ARCHITECTURE.md`, `IMPLEMENTATION_PLAN.md`: does it
   preserve AIDO's rules (user chooses the provider, manual model choice, no AI router,
   commit-bound gates, `ACCEPTED_REVIEWERS`, sandbox, no paid APIs, no cloud calls)? Missing
   risks or wrong claims about the existing code?
5. Honest status: no invented measurements; open decisions clearly marked as proposals.

## Report format

`VERDICT: APPROVED` or `VERDICT: CHANGES_REQUESTED`, `REVIEWED_SHA: <sha>`,
`CONTEXT_COMPLETE: true|false`, findings with severity, file:line, scenario and fix; approve
only without critical/high/medium findings; state what you checked and could not check.
