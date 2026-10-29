VERDICT: CHANGES_REQUESTED
REVIEWED_SHA: 4674c97ba745f9ad02d387ef8cc7bd8d0ecae049
CONTEXT_COMPLETE: true

1. **medium — [gpu.py:94](C:/Users/Darts/aorv/benchmarks/ollama/aidobench/gpu.py:94): H accepts an unknown model-file size.**
   `return not file_size ...` accepts `None` or `0`. If `/api/tags` omits the size, even implausibly small `/api/ps` telemetry passes, potentially consuming a one-shot task without proving meaningful hybrid residency. A direct probe confirmed acceptance for `size=1 MB`, `size_vram=0.8 MB`, and unknown file size; supplying the actual `5 GB` rejects it.
   **Fix:** Require a positive integer file size and enforce the 90% threshold; otherwise refuse measurement.

2. **medium — [report.py:119](C:/Users/Darts/aorv/benchmarks/ollama/aidobench/report.py:119): Historical calls receive the latest preparation state and timings.**
   `hybrid_rows()` uses the model’s current `H.json` for every task instead of each call’s stored `metrics.gpu_record`. After interruption and another preparation attempt, an earlier valid hybrid answer can appear as `GPU_FULL`, with missing or incorrect load/warm-up times. A memory-only reproduction confirmed this mismatch.
   **Fix:** Resolve each measured call’s immutable `gpu_record` and use its matching preparation attempt; derive call residency from `residency_before`.

Checked the requested diff and surrounding paths for profile separation, stage decisions, blind packages, export/AIDO import, digest attribution, global claims, interruption/storage/STOP handling, worker execution boundaries, and legacy plans. No additional findings arose from that static inspection.

Validation: **3 existing GPU-gate test functions passed**, executed directly without pytest fixtures; both counterexamples were reproduced; `git diff --check e2f08c0 4674c97` passed. The full suite was not run: `.venv` is absent, available Python 3.13.16 lacks `pytest`/`pydantic`, and filesystem writes are prohibited. Live behavior and storage failures were inspected only. No files, network, models, servers, or AIDO instances were modified or started.