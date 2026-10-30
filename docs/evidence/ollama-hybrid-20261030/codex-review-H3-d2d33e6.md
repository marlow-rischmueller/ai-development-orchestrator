VERDICT: CHANGES_REQUESTED
REVIEWED_SHA: d2d33e698143ba36b085c4f4a9a4cfa7b95f8bb3
CONTEXT_COMPLETE: true

1. **High — Campaign identities leak into the round.** [evalround.py:313](/C:/Users/Darts/aorv/benchmarks/ollama/aidobench/evalround.py:313)
   `round.json` contains the named campaigns. Evaluators can read it without leaving the permitted folder, violating anonymity. Keep campaign identifiers exclusively in the private mapping outside the round.

2. **High — Claude can read Codex’s evaluations through raw output.** [evalround.py:188](/C:/Users/Darts/aorv/benchmarks/ollama/aidobench/evalround.py:188)
   Codex output, including scores and rationale, is saved under `codex-ausgaben/` inside the round. Claude’s start text forbids `evaluations/codex/` but permits this alternative location. Move raw output outside the shared round and explicitly restrict each evaluator to its permitted inputs. Shared progress also exposes the other evaluator’s completion state.

3. **High — Retrying ingest can supersede an existing spooled evaluation.** [evalround.py:433](/C:/Users/Darts/aorv/benchmarks/ollama/aidobench/evalround.py:433)
   If an evaluation was spooled during a storage outage, a retry after primary storage recovers writes a different primary record. `ResultStore.put()` checks only the destination it writes; subsequent reads prefer primary storage. A production-method probe changed the visible score from **75 to 0**, while preserving the hidden spool record. Refuse existing evaluations across both locations before publishing another record, preserving exclusive creation.

4. **Medium — The generated Codex command fails outside a trusted Git directory.** [evalround.py:188](/C:/Users/Darts/aorv/benchmarks/ollama/aidobench/evalround.py:188)
   Results are intentionally stored outside the repository, but the command omits `--skip-git-repo-check`. For an ordinary untrusted external results directory, Codex refuses execution. The installed binary contains the corresponding refusal message. Add the flag for this intended non-Git workflow.

5. **Medium — Malformed JSON can promote nested examples into evaluations.** [evalround.py:409](/C:/Users/Darts/aorv/benchmarks/ollama/aidobench/evalround.py:409)
   After decoding fails, parsing resumes at the next brace. Input such as `{"wrapper": INVALID, "example": <valid evaluation>}` stores the nested evaluation with no rejection. Parse complete top-level records or fenced payloads; do not recover inside a malformed enclosing object.

6. **Medium — Incomplete evaluations can become export evidence.** [evalround.py:429](/C:/Users/Darts/aorv/benchmarks/ollama/aidobench/evalround.py:429)
   The reused validator accepts records lacking both `rationale` and `confidence`. In-memory probes confirmed ingestion and subsequent `PASS` export when both evaluators supplied such records. Validate the complete required evaluation schema consistently during ingest, progress, collection and export.

7. **Medium — Missing mandatory package files are silently accepted.** [evalround.py:124](/C:/Users/Darts/aorv/benchmarks/ollama/aidobench/evalround.py:124)
   `_copy()` skips every missing file, including `output.md`, `prompt.md` and `task.md`. A package missing its answer still initializes successfully and appears in a block. Require mandatory files before publishing the round; only genuinely optional files should be skipped.

8. **Low — The copy verification does not establish byte equality.** [evalround.py:123](/C:/Users/Darts/aorv/benchmarks/ollama/aidobench/evalround.py:123)
   Text reads normalize line endings before copying and hashing. A CRLF source becomes LF while verification succeeds. Copy bytes and compare hashes of the original and copied bytes.

Checked the complete scoped diff, required context, deduplication, collision refusal, existing-record handling, calibration exclusion, collection/export and GPU fallback. In-memory probes confirmed rejection of unknown/path-like codes and wrong evaluators, collection conflicts without replacement, and separation of A/B/hybrid GPU evidence.

Validation: four syntax checks and `git diff --check` passed. Full pytest/Ruff and live evaluator execution were not performed: the prescribed venv is absent, system Python lacks `pydantic`, and the review forbids filesystem writes and model starts. Probes used extracted production functions with in-memory storage; calibration rendering was stubbed. No files changed, network used, or models, servers or AIDO instances started.