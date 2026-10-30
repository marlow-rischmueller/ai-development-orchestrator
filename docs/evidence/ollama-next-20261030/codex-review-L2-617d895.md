VERDICT: CHANGES_REQUESTED  
REVIEWED_SHA: 617d895f62f454938bfa298e735c3baffd69a8f2  
CONTEXT_COMPLETE: true

| L1 finding | Status | Evidence |
|---|---|---|
| 1. Incomplete extra reviews clear the hold | FIXED | [advisory_step.py:551](/C:/Users/Darts/aorv/src/aido/engine/advisory_step.py:551) requires `fully_covered` and offers another decision otherwise. Incomplete material is rejected before invocation at line 685. Synthetic probes confirmed both guards. |
| 2. Vague criticism receives full credit | PARTIALLY FIXED | The original “both ordering and failures” example now fails. However, generic criticism containing “ordering and dependencies” still receives **100 points, `passed=true`**. |
| 3. Incorrect model independence counts | FIXED | [advisory.py:106](/C:/Users/Darts/aorv/src/aido/engine/advisory.py:106) preserves namespaced tags and derives identity from the digest. Probes confirmed distinct weights count separately and aliases sharing weights count once. |
| 4. Completed calls without saved reviews escape retry bounds | FIXED | [advisory_step.py:108](/C:/Users/Darts/aorv/src/aido/engine/advisory_step.py:108) counts orphaned `done` calls as failed attempts and applies the overall call limit unconditionally. Recovery probes confirmed bounded behavior. |

New findings: none in the corrective range. One existing medium finding remains open:

**medium — [known_defects.json:30](/C:/Users/Darts/aorv/benchmarks/ollama/suites/reviewer-order-v2/tasks/R-E2-negative-id-order-v2/reference/known_defects.json:30): Generic dependency criticism still passes.** Using the reference finding’s severity and location (`medium`, `tests/test_order.py:9`), title “Test coverage” and explanation “The tests should cover ordering and dependencies more thoroughly.” produces **score=100, required_recall=1, passed=true**. The sentence identifies neither the blocked task nor the ineffective tie-breaking test. The substring `depend` satisfies the final keyword group.

Fix: require concrete defect relationships, such as tasks never being simultaneously ready or the test passing without ID sorting. Add this sentence as a negative regression case while preserving the concrete German and English positives.

Checked the five-file correction range and the surrounding L1 scope: context separation, gate/evidence filtering, escalation decisions and recovery, focused selection, profile enforcement, ledger claims, digest binding, export refusal and public reporting.

Validation under Windows/Python 3.13.16:

- All **21 scoped Python files** parsed successfully.
- `git diff --check` passed for both `f9e34cd..HEAD` and `ee0f7c2..HEAD`.
- In-memory probes using extracted production functions confirmed the three fixed findings and reproduced the remaining scoring defect.
- Focused-campaign probes confirmed exactly four profile-A cells, invalid-selection rejection, suite-change refusal and export refusal.

Full pytest and Ruff checks could not run: this checkout has no `.venv`, and installed Python lacks pytest, Ruff and Pydantic. These probes do not establish integration or A/B test success. No files were modified; no network, models, servers or AIDO instances were started.