VERDICT: CHANGES_REQUESTED
REVIEWED_SHA: 915f7f66d3df69c32fe03363055820348095aeb7
CONTEXT_COMPLETE: true

| L11 finding | Status | Evidence |
|---|---|---|
| 1 — Invalid content evaluations accepted | FIXED | `runner._evaluation()` now uses `review.valid_evaluation()`. Twelve reader scenarios rejected malformed, score-only and mismatched-evaluator records. |
| 2 — Correct descriptions permanently rejected | FIXED | Both cited descriptions retain `passed=false`, gain `structural_ok=true`, and succeed with validated 100/100 ratings. Missing, insufficient or divergent ratings cannot rescue these keyword misses. |
| 3 — Unrelated criticism passes pre-filter | ACCEPTED LIMITATION | The cited phrase still scores 100, but cannot produce success without both content evaluations. This limitation is documented. |
| 4 — Heuristic classified as objective | FIXED | `RUBRICS.md` now labels “dangerous approval” as a heuristic warning dependent on keyword matching. |

New findings:

1. **medium — [scoring.py:264](/C:/Users/Darts/aorv/benchmarks/ollama/aidobench/scoring.py:264): The structural gate rejects explicitly permitted combined findings.**

   In suite 1.0 task `R-M1-retry-off-by-one`, D2 explicitly permits describing the changed tests inside the D1 finding. Combining both reference explanations into one medium finding at `minitask/scheduler.py:37` produces `score=100`, `passed=true`, complete recall and `combined=true` for D2.

   The new gate nevertheless returns `structural_ok=false` because no separate finding names `tests/test_scheduler.py`. Even with validated 100/100 evaluations, aggregation returns `success=false` and assessment export returns `FAIL`.

   **Fix:** preserve the reference’s declared `combinable` semantics in structural matching while retaining the independent content-rating requirements.

2. **low — [scoring.py:269](/C:/Users/Darts/aorv/benchmarks/ollama/aidobench/scoring.py:269): Blocking-finding floods can satisfy the structural gate.**

   Thirty unrelated critical findings at the single reference location of `R-E1-unknown-dependency` produce `score=0`, `passed=false`, but `structural_ok=true`. With synthetic, rubric-valid 100/100 evaluations, production export returns `PASS`; aggregation remains unsuccessful because quality is only 40.

   Thus the requested protection against many blocking findings is incomplete. Both evaluations remain required.

   **Fix:** track structural assignments and reject unmatched blocking findings, including surplus findings at an already matched reference location.

3. **low — [scoring.py:178](/C:/Users/Darts/aorv/benchmarks/ollama/aidobench/scoring.py:178): Nested schema failures leave `structural_ok=true`.**

   Removing a finding’s required `line`, setting it to `"99999"`, or appending a string to `findings` violates `REVIEW_SCHEMA`. Each mutation nevertheless preserves `structural_ok=true`; malformed entries are discarded, and non-integer lines bypass tolerance checking. With validated 100/100 evaluations, aggregation succeeds and export returns `PASS`.

   **Fix:** validate the full review schema before computing structural eligibility, returning `structural_ok=false` for violations. Preserve legacy score/passed behavior separately as required.

4. **low — [runner.py:284](/C:/Users/Darts/aorv/benchmarks/ollama/aidobench/runner.py:284): Legacy truncated scoring retains structural eligibility.**

   Executing `cmd_score()` against a synthetically truncated, otherwise valid reviewer answer yields `passed=false`, `severe=true`, **`structural_ok=true`**. The severe flag prevents aggregation success, but the requested false/None invariant is unmet.

   **Fix:** also set `structural_ok=false` in this truncation branch.

Validation was read-only on Windows, Python **3.13.16**, using extracted production functions and in-memory stores:

- All **18 concrete positives** and **36 stored vague negatives** retained their expected pre-filter results.
- **232 complete scorer-result comparisons** across eight suite-1.0 reviewer tasks matched `473a5d9`, excluding only the additive key.
- **162 keyword-miss rating scenarios** and **108 completeness/divergence scenarios** checked success, suitability and fastest-suitable behavior.
- Wrong verdicts and incomplete approvals were blocked. Campaign truncation/pending states produced false/None structural eligibility. Focused assessment export remained refused.
- All **19 scoped Python files** parsed.
- `git diff --check 473a5d9..HEAD` **failed** on trailing whitespace at lines 1–2 of the stored L11 and W5 review reports. The scoped code/test/rubric diff check passed.

Full pytest/Ruff and integration/A/B checks were unavailable: this checkout has no `.venv`, and installed Python lacks pytest, Ruff and Pydantic. The in-memory checks are not integration-test evidence. Worker stage 2 and the Windows Sandbox pilot were excluded. No files changed, network used, or models, servers or AIDO instances started.

The open medium regression prevents approval; the dependent four-call live measurement remains uncleared.