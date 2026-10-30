# Independent review request L1 – advisory local reviews and focused benchmark campaigns (30.10.2026)

You are an independent reviewer for the AIDO repository. You did not write these changes and
you have no access to the author's conversation. Read-only: do not modify files, commit, use
the network, start any model, server or AIDO instance, or call paid APIs. Read
`AGENTS.md`, `docs/SECURITY.md` and `docs/ARCHITECTURE.md` for the binding rules.

Name `git rev-parse HEAD`. Base of this development phase: `ee0f7c2`.

## Scope (authored by Claude; please review all of it)

1. **Advisory local review panel** (product code), commit `f5c1c55`:
   `src/aido/engine/advisory.py`, `src/aido/engine/advisory_step.py`, changes in
   `verification.py`, `scheduler.py`, `factory.py`, `models.py`, `agents/base.py`,
   `agents/prompts.py`, evidence consumers (`checkpoints.py`, `github.py`, `handoff.py`),
   `web/engine_api.py`, `web/static/js/{advisory,task,settings}.js`, tests
   `tests/test_advisory_reviews.py`, `tests/test_advisory_api.py`.
   Requirements to verify:
   - Several local reviewers per commit, configurable models (same model twice allowed but
     never counted as independent), each in its own fresh context; no reviewer sees another
     advisory review of the same commit before finishing; the binding reviewer sees none.
   - Advisory reviews never approve anything: `aido.engine.gate` and every evidence
     consumer ignore advisory roles; no change of the binding gate's behaviour.
   - Merging: agreeing findings grouped; a finding reported by only one reviewer is never
     dropped by a majority; security-related findings stay open; contradictions shown.
   - Records bound to commit, run, settings version and slot model; no silent reuse of stale
     reviews; crash recovery (orphaned running call), bounded retries, cancellation.
   - Serious advisory findings on a commit the gate would pass: run pauses (`ask`) or – only
     with explicit standing permission in the settings – an extra Claude/Codex review runs;
     no silent provider switch; usage precaution respected; a failed extra review asks
     again; the user decision endpoint only answers the pending offer for the current commit.
   - No secrets in logs, no new execution of project code, no network exposure.
2. **Focused benchmark campaigns** (harness), commit `34f9d85`:
   `benchmarks/ollama/aidobench/{suite,campaign,report,review,runner}.py`,
   `tests/test_ollama_focused_campaign.py`. Verify: only explicitly selected new task ids of
   `benchmarks/ollama/suites/<id>` are measured, profile A only (no fallback to B), GPU gate
   and warm-up unchanged, one-shot ledger rule (no repeat of measured tasks; ids disjoint from
   the 20-task suite), suite digest bound into the frozen harness digest, no AIDO export,
   public status without paths. The live measurement planned next: models
   `gemma4:31b-it-q4_K_M` and `qwen3.8:27b`, tasks `R-E2-control-docs-v2`,
   `R-E2-negative-id-order-v2` (4 calls).
3. **Keyword change** of `R-E2-negative-id-order-v2/reference/known_defects.json` (same
   commit) and its tests: correct phrasings must pass, vague criticism must not.

Out of scope: the rest of Codex' reviewer-order-v2 suite (reviewed separately by Claude) and
documents. Known, documented and not findings by themselves: the panel runs sequentially
(one local GPU); the finding grouping is a deterministic heuristic that never drops findings;
benchmark runner locks are per computer.

## Report format

`VERDICT: APPROVED`, `VERDICT: CHANGES_REQUESTED` or `VERDICT: BLOCKED`,
`REVIEWED_SHA: <sha>`, `CONTEXT_COMPLETE: true|false`, then findings with severity
(critical/high/medium/low), file:line, failure scenario and suggested fix. Approve only
without open critical/high/medium findings. State what you checked and could not check.
