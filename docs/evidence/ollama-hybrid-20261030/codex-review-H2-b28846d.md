VERDICT: APPROVED
REVIEWED_SHA: b28846de9d55fade7873b11a342dfbb7c3cb1d14
CONTEXT_COMPLETE: true

| H1 finding | Status | Evidence |
|---|---|---|
| H1-1: Unknown model-file size accepted | FIXED | [gpu.py:95](/C:/Users/Darts/aorv/benchmarks/ollama/aidobench/gpu.py:95) requires a positive integer file size, excluding booleans, and retains the 90% threshold. Direct probes rejected unknown, zero and invalid sizes while accepting plausible hybrid placement. |
| H1-2: Historical calls use latest preparation | FIXED | [report.py:132](/C:/Users/Darts/aorv/benchmarks/ollama/aidobench/report.py:132) resolves each call’s immutable `gpu_record`, selects its matching context attempt, and derives status from `residency_before`. Memory-only probes preserved historical values after preparation changes; the same scenario reproduced the defect at `4674c97`. |

**New findings:** None. No open critical, high or medium findings in the reviewed scope.

Reviewed `4674c97..HEAD` for regressions and `e2f08c0..HEAD` against all eight H1 review points: profile separation; report, stage, blind-package and export isolation; GPU telemetry and gates; digest attribution; global one-shot claims; interruption/storage/STOP handling; worker execution boundaries; and legacy plans. This included the surrounding store code and AIDO assessment import, binding-review and recommendation paths.

Validation on Windows, Python 3.13.16:

- Three existing GPU-gate test functions passed directly, without pytest fixtures.
- Additional memory-only source probes passed for both fixes, mode separation, stage decisions, legacy defaults, interrupted claims and `aido_profile` exclusion.
- Both requested ranges passed `git diff --check`.

The full pytest suite and Ruff checks could not run: `.venv`, pytest, pydantic and Ruff are unavailable. Live behavior, storage outages and worker sandbox execution were inspected statically only. No files were modified, and no network, model, server, AIDO instance or paid API was used.

Approval covers profile H and the four-call use described; it is not a release or whole-repository approval.