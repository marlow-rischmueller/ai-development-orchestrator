# Independent review request – benchmark hybrid profile H, round H1 (30.10.2026)

You are an independent reviewer for the AIDO repository. You did not write these changes and
you have no access to the author's conversation. Read-only: do not modify files, commit, use
the network, start any model, server or AIDO instance, or call paid APIs.

## Scope

Commit `4674c97` ("feat(bench): separate hybrid short-test profile H") on top of `e2f08c0`:
`git diff e2f08c0 4674c97` (files under `benchmarks/ollama/aidobench/`,
`tests/test_ollama_campaign.py`, `docs/ollama/BENCHMARK_PROTOCOL.md` §7,
`docs/ollama/RUNBOOK.md` §4.6). Read the surrounding unchanged code as needed
(`campaign.py`, `gpu.py`, `store.py`, `report.py`, `review.py`, `runner.py`) and
`src/aido/agents/ollama/assessments.py` (the AIDO import side of the export).

Background: the benchmark harness sends each task at most once per model version (global
ledger `ledger/<digest>/<task>.json`, shared by all campaigns and profiles). GPU campaigns use
profiles A and B and measure only with proven full GPU residency. Profile H is a separate,
explicitly user-approved hybrid short test (part of the model on the CPU), in its own
campaigns (`plan.json` `"kind": "hybrid"`). The harness is about to be used for four more
hybrid calls; nothing will be sent before your verdict.

## Check in particular

1. Strict separation of profiles A, B and H; H never selected in GPU campaigns, A/B never in
   hybrid campaigns; no relocation between them.
2. No mixing of GPU and hybrid results in reports, stage decisions, blind packages, export
   and the AIDO import (`aido_profile`, `assessments.py`); hybrid cases must never become
   evidence for an AIDO profile or a recommendation.
3. Correct GPU share (`size_vram/size` from `/api/ps`) and its recording per call; the gate
   accepts only the expected digest, alone, with the profile context, partly on the GPU,
   with a plausible size; a model that fits the GPU completely is not measured in H.
4. Correct model/digest attribution of every stored record.
5. The global one-shot rule: no task sent twice per digest across profiles, campaigns,
   interruptions and restarts; `init --hybrid` refuses already measured tasks; claims are
   written before sending.
6. Interrupted campaigns (crash after claim, server or storage outage, STOP file), storage
   and resume behave as in GPU campaigns.
7. No execution of model-generated code on the host (workers stay `PENDING_SANDBOX`).
8. Backward compatibility: plans without `"kind"` (older GPU campaigns) behave as before;
   older frozen harness versions do not know H (documented in RUNBOOK §4.6).

Name `git rev-parse HEAD` of your checkout (expected `4674c97`). Known and documented, not
findings by themselves: AIDO's sandbox verification fails with Codex CLI 0.165.0; one
runner per computer only; `/api/ps` cannot show the hybrid share of the gemma4 family (they
are not measurable in H by design); single measurements carry no statistical weight.

## Report format

`VERDICT: APPROVED`, `VERDICT: CHANGES_REQUESTED` or `VERDICT: BLOCKED`,
`REVIEWED_SHA: <sha>`, `CONTEXT_COMPLETE: true|false`, then findings with severity
(critical/high/medium/low), file:line, concrete scenario and suggested fix. Approve only
without open critical/high/medium findings. State what you checked and what you could not
check (you may run the existing tests read-only if your sandbox permits; say whether you did).
