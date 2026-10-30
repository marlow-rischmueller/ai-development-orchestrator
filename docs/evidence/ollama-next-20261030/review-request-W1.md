# Independent review request W1 – worker benchmark stage 2 (`worker-v2`, 30.10.2026)

You are an independent reviewer for the AIDO repository. You did not write these changes and
you have no access to the author's conversation. Read-only: do not modify files, commit, use
the network, start any model, server or AIDO instance, or call paid APIs. Do **not** execute
any code from `benchmarks/ollama/suites/worker-v2/tasks/*/reference` or hidden tests on this
machine unless your own sandbox isolates it; reading is sufficient.

Scope: commit `ac497a7` (`git show --stat ac497a7`): `benchmarks/ollama/suites/worker-v2/**`,
`benchmarks/ollama/aidobench/{workerv2,suite,runner}.py`, `tests/test_ollama_worker_v2.py`.
Design: `benchmarks/ollama/suites/worker-v2/README.md`. Name `git rev-parse HEAD`.

Check in particular:

1. **Fairness of the two variants.** For each of the 18 tasks: does `goal.md` state every
   behaviour the hidden tests check (as a requirement, not necessarily as an example)? Does
   `detailed.md` add preparation (files, interfaces, edge cases, pitfalls) **without**
   handing over the solution? Flag hidden-test expectations that neither statement implies.
2. **Hidden tests.** Correct, deterministic, independent of implementation details not named
   in the statements, no reliance on `conftest` (the hidden run disables it), reasonable on
   Windows (paths, SQLite locking, threads). Would a correct alternative implementation pass?
   Would plausible wrong implementations fail (missing edge cases)?
3. **References.** Do they meet both statements and pass visible + hidden tests by reading?
   Overlays: is each intended bug the only difference to the fixture?
4. **Comparability.** Are the two tasks of each pair (same difficulty and family) of similar
   size and difficulty? Is the counterbalanced assignment (`workerv2.assignment`) correct and
   does it respect the one-shot rule (every model sees each task once)?
5. **Tooling.** `validate` (leak check, prompt budget), `self_check` (trusted runner only for
   suite reference code), `summarize` (no invented significance, unscored never counted as
   failure), suite-local fixtures in `suite.py` without changing the 20-task suite 1.0 or its
   digest, CLI.
6. **Safety.** Nothing here may run model-written code on the host; `score_worker` for model
   answers must still require AIDO's proven sandbox.

Report format: `VERDICT: APPROVED|CHANGES_REQUESTED|BLOCKED`, `REVIEWED_SHA`,
`CONTEXT_COMPLETE`, findings with severity (critical/high/medium/low), file:line, scenario
and fix. Approve only without open critical/high/medium findings. State what you checked and
could not check.
