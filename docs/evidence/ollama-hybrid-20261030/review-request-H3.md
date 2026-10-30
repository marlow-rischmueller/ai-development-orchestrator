# Independent review request – blind evaluation rounds, round H3 (30.10.2026)

You are an independent reviewer for the AIDO repository. You did not write these changes and
you have no access to the author's conversation. Read-only: do not modify files, commit, use
the network, start any model, server or AIDO instance, or call paid APIs.

## Scope

Commit `d2d33e6` on top of `73d1316` (`git diff 73d1316 d2d33e6`):
`benchmarks/ollama/aidobench/evalround.py` (new), the `evalround` CLI in `runner.py`,
`gpu_evidence` in `report.py`, tests in `tests/test_ollama_campaign.py`. Read
`review.py` (blind packages, `valid_evaluation`, export), `store.py`, `docs/ollama/RUBRICS.md`
and `benchmarks/ollama/rubrics/evaluator_prompt.md` as context.

Purpose: model answers of several benchmark campaigns are to be evaluated blind by a fresh
Claude session and a fresh, read-only Codex session, independently of each other. The round
folder must contain only anonymous material; each answered case exactly once; evaluations
must never be overwritten; interrupted evaluation must resume at the open codes; results are
later handed back to the campaign folders read by `campaign export`.

## Check in particular

1. Anonymity: nothing in `evaluation-rounds/<id>/` reveals a model, digest, campaign,
   objective result, timing or the other evaluator's work; the code -> campaign mapping
   stays outside the round; the original answers are copied unchanged.
2. Completeness and de-duplication: every blind package of the named campaigns is included
   once per case; collisions are refused; nothing is silently dropped.
3. Never overwrite: init on an existing round, ingest of an existing code, collect into an
   existing different file.
4. `ingest`: only rubric-conform objects with known codes and the right evaluator are stored;
   malformed or hostile Codex output (nested objects, prompt-injected codes, path-like codes)
   cannot write outside the evaluation folder.
5. `collect` and the export: evaluations reach the right campaign and the existing export
   logic; calibration evaluations (`K-…`) never count.
6. Start texts and blocks: usable for both evaluators; correct paths; the Codex flow (read-only
   sandbox, `-o` output, ingest) works.
7. `gpu_evidence`: shows stored evidence of the measuring campaign without changing any
   stored record; never mixes profiles or hybrid states into A/B.

Name `git rev-parse HEAD` (expected `d2d33e6`). Known and documented, not findings by
themselves: Codex cannot be restricted to writing one folder (hence read-only plus ingest);
anonymity of the round relies on the evaluators following the start text for paths outside
the round.

## Report format

`VERDICT: APPROVED`, `VERDICT: CHANGES_REQUESTED` or `VERDICT: BLOCKED`,
`REVIEWED_SHA: <sha>`, `CONTEXT_COMPLETE: true|false`, then findings with severity
(critical/high/medium/low), file:line, scenario and fix. Approve only without open
critical/high/medium findings. State what you checked and could not check.
