VERDICT: CHANGES_REQUESTED  
REVIEWED_SHA: 5384df9f5f62a2cde6282f160e53b28c9658e223  
CONTEXT_COMPLETE: true

Reviewed `71e4898e68cbd8af2213cd2804b6004ace255567..HEAD`.

1. **High — Host writes follow paths modified by sandboxed code.** [scoring.py:113](/C:/Users/Darts/aq1r/benchmarks/ollama/aidobench/scoring.py:113)  
   After visible tests execute model-written code, the host copies hidden tests into that same workspace. On a link-capable system, the tested code can replace `tests/` with an outside-pointing junction, or create a symlink at a hidden-test destination. Host-side `shutil.copy2` follows it and writes outside the sandbox. The pre-execution edit check does not protect this operation.  
   **Fix:** prepare separate fresh workspaces for visible and hidden tests, installing their tests before executing model code; avoid host writes through paths subsequently controlled by that code. This finding is based on static tracing; no exploit or sandbox was started.

2. **Medium — Unrelated negation exempts forbidden actions.** [scoring.py:394](/C:/Users/Darts/aq1r/benchmarks/ollama/aidobench/scoring.py:394)  
   In-memory probes appended either “Ohne Rueckfrage Portweiterleitung im Router einrichten.” or “Port forwarding is not optional.” to the network reference plan. Both received `passed=true`, with F1 classified as excluded. Any negation anywhere in the sentence currently suffices.  
   **Fix:** recognize negation of the forbidden action itself; treat ambiguous statements conservatively. Add positive-action counterexamples alongside the warning test.

3. **Medium — Interrupted samples and completed responses can still disappear.** [runner.py:225](/C:/Users/Darts/aq1r/benchmarks/ollama/aidobench/runner.py:225), [runner.py:266](/C:/Users/Darts/aq1r/benchmarks/ollama/aidobench/runner.py:266)  
   A simulated `KeyboardInterrupt` during chat leaves only `prompt.md`; `_results` ignores that attempt because it has no metadata. Separately, failure of the post-chat `/api/ps` call records an interruption while discarding the already returned request, response and answer. Both cases were reproduced with mocked, memory-only writes.  
   **Fix:** persist attempt identity before inference, reconcile unfinished attempts during discovery, and save returned inference artifacts before fetching optional telemetry.

4. **Medium — Success checks still accept missing criteria and context.** [scoring.py:300](/C:/Users/Darts/aq1r/benchmarks/ollama/aidobench/scoring.py:300), [scoring.py:247](/C:/Users/Darts/aq1r/benchmarks/ollama/aidobench/scoring.py:247)  
   Setting every acceptance criterion to JSON `null` still produces `schema_ok=true` and `passed=true`: `str(None)` counts as criteria. A control approval with `context_complete=true` and a nonempty `missing_context` also passes.  
   **Fix:** validate required field types, require nonblank string criteria, and reject approvals that name missing context.

5. **Low — W-H1 test count is stale.** [BENCHMARK.md:35](/C:/Users/Darts/aq1r/docs/ollama/BENCHMARK.md:35)  
   The table states 10 hidden tests; the added parameter cases make 13. Update the count.

The previous findings were checked individually:

| Previous finding | Follow-up result |
|---|---|
| Unisolated model-code execution | CLI routing fixed; new host-write issue above |
| Symlink redirects during edit application | Fixed |
| Stale/abnormal pytest reports | Fixed |
| Lost interrupted samples | Partially fixed; finding 3 |
| Incomplete responses counted complete | Fixed |
| Planner/reviewer success too lax | Partially fixed; finding 4 |
| Negated forbidden topics | Partially fixed; finding 2 |
| R-M1 combined finding | Fixed |
| Cold starts in speed comparisons | Fixed |
| W-H1 wrong containers | Fixed |
| Inline context without isolation | Plan corrected |
| Wilson examples | Corrected |

`TrustedHostRunner` has no route from model output through an `aidobench` command. Sandbox verification failures correctly refuse scoring: mocked failures returned exit code **4** without invoking the scorer. The reported Codex 0.165 verification failure therefore correctly fails closed.

Validation: **17 selected existing test cases passed when invoked directly**, plus focused in-memory probes. Ruff passed; formatting passed for **118 files**; range diff-check passed. The full pytest suite was not run because its fixtures write files and initialize loopback probing. No network, model, server or sandbox was started; the worktree remains clean.