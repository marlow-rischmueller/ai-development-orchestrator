VERDICT: CHANGES_REQUESTED  
REVIEWED_SHA: 29d4ada5a00f683f4f73042803952683e1306a4a  
CONTEXT_COMPLETE: true

Reviewed `8b1fdf5..29d4ada`. HEAD remained detached at the reviewed SHA; the feature branch advanced during review. Later commits are outside this verdict.

1. **High — Cloud aliases bypass runtime refusal.** [adapter.py:148](/C:/Users/Darts/aorv/src/aido/agents/ollama/adapter.py:148)  
   `resolve_model()` checks only `/api/tags`. A normally named alias whose `/api/show` contains `remote_host` or `remote_model` passes and receives the prompt. The catalog’s cloud check does not protect this path because manual Ollama routing permits unavailable catalog entries. Fetch and validate `/api/show` before generation; fail closed if cloud status cannot be established.

2. **High — Worker context can escape through Windows junctions.** [adapter.py:376](/C:/Users/Darts/aorv/src/aido/agents/ollama/adapter.py:376)  
   `os.walk()` traverses junction directories, while the code filters directory names and checks only each final file’s `is_symlink()`. A junction such as `src/bridge` pointing outside the worktree can therefore expose external text files. Resolve and validate every directory and selected file, reject junction/reparse traversal, and recheck before reading.

3. **High — Common credential text is sent despite the promised refusal.** [adapter.py:88](/C:/Users/Darts/aorv/src/aido/agents/ollama/adapter.py:88)  
   `contains_secret()` recognizes token formats and private-key headers but misses credential assignments and URL passwords already covered by the handoff scrubber. Both `DB_PASSWORD="ordinary-private-password"` and a password-bearing PostgreSQL URL returned `False` in probes. Nested paths such as `src/secrets/credentials.json` also pass [edits.py:90](/C:/Users/Darts/aorv/src/aido/agents/ollama/edits.py:90). Reuse the credential detectors for refusal and exclude secret directories at every depth.

4. **High — The final GPU check does not gate sending.** [campaign.py:583](/C:/Users/Darts/aorv/benchmarks/ollama/aidobench/campaign.py:583)  
   `run_case()` records residency but calls `send_chat()` regardless of its result. If residency changes after `ensure_loaded()`, including through another runner, the scored call proceeds under `HYBRID`, `CONTENDED`, or another invalid state. An in-memory probe confirmed a send with recorded `HYBRID` residency. Enforce the latest result before sending and serialize preparation through generation across runners.

5. **High — Invalid blind evaluations can produce final PASS.** [review.py:118](/C:/Users/Darts/aorv/benchmarks/ollama/aidobench/review.py:118)  
   `_evaluation()` accepts any numeric `overall`, ignoring code, evaluator identity, rubric, score bounds, criteria, and blockers. Records identifying the wrong code and the same evaluator, with `overall: 999` and explicit blockers, produced `PASS` in a probe. Validate complete evaluation records and enforce the rubric’s blocker cap before counting either evaluation.

6. **Medium — Edit application can leave partial changes.** [edits.py:160](/C:/Users/Darts/aorv/src/aido/agents/ollama/edits.py:160)  
   Two individually valid writes to `pkg` and `pkg/file.py` pass planning. The first creates a file; the second fails when creating its parent directory, leaving the first write applied. Disk or encoding failures have similar consequences. A memory-backed probe confirmed the partial application. Detect conflicting targets before mutation and provide rollback or transactional application.

7. **Medium — Malformed imported assessments qualify for binding reviews.** [assessments.py:59](/C:/Users/Darts/aorv/src/aido/agents/ollama/assessments.py:59), [assessments.py:91](/C:/Users/Darts/aorv/src/aido/agents/ollama/assessments.py:91)  
   Validation accepts zero cases and arbitrary evaluation values; qualification tests their truthiness. A `PASS` entry with `cases: 0` and all evaluation values set to the string `"false"` qualified in a probe. Require strict booleans, positive case counts, and consistent completed evidence. This bypasses suitability validation once the project has explicitly activated that version.

8. **Medium — Binding qualification discards assessment scope.** [assessments.py:106](/C:/Users/Darts/aorv/src/aido/agents/ollama/assessments.py:106)  
   Any reviewer PASS qualifies the entire model version, regardless of assessed difficulty or profile. A model measured successfully with reasoning enabled can therefore approve reviews using an unmeasured standard profile; changing profile options does not invalidate qualification. Match reviews against the assessed profile/options and supported difficulty, retaining the required environment provenance.

9. **Medium — Unknown GPU context is treated as proven.** [gpu.py:63](/C:/Users/Darts/aorv/benchmarks/ollama/aidobench/gpu.py:63)  
   A missing/noninteger `context_length` bypasses comparison, and `size_vram > size` also reaches `GPU_FULL`. A probe confirmed both together produce `GPU_FULL`. Require known matching context, positive valid sizes, and exact VRAM equality; incomplete telemetry must remain unverifiable.

10. **Medium — Adaptive progression ignores unexecuted stage tasks.** [campaign.py:720](/C:/Users/Darts/aorv/benchmarks/ollama/aidobench/campaign.py:720)  
    `decide()` removes `NOT_RUN` tasks before checking completeness. One passed task plus its unexecuted pair returns `advance` and reports `1/1`, although the registered stage remains incomplete. Keep all real tasks in the denominator and return `undecided` until each has an objective result.

11. **Medium — Long runs can lose the maximum provider wait.** [task_outcome.py:457](/C:/Users/Darts/aorv/src/aido/engine/task_outcome.py:457)  
    `events(limit=5000)` returns the oldest events. If an outage starts after those entries, no matching wait event is found, so every failure resets `since` to now. A continued outage can then wait indefinitely under the default bounded configuration. Persist the outage start directly or query the latest matching event.

12. **Medium — Numeric public hosts bypass the HTTP restriction.** [client.py:78](/C:/Users/Darts/aorv/src/aido/agents/ollama/client.py:78)  
    Failed IP parsing falls back to accepting any dotless hostname. `http://134744072:11434` is accepted, while Windows IPv4 parsing identifies that host as `8.8.8.8`. Reject alternate numeric address forms and enforce the intended local-address boundary.

13. **Medium — Request timeout is an inactivity timeout, not a deadline.** [client.py:117](/C:/Users/Darts/aorv/src/aido/agents/ollama/client.py:117)  
    The controlling thread waits without an elapsed-time limit. A server delivering response bytes intermittently can keep `response.read()` alive beyond both configured and role timeouts. Lock acquisition is also outside the timeout. Enforce one monotonic deadline across waiting, connection, and response handling.

14. **Medium — Spool recovery depends on a non-atomic index append.** [store.py:142](/C:/Users/Darts/aorv/benchmarks/ollama/aidobench/store.py:142), [store.py:255](/C:/Users/Darts/aorv/benchmarks/ollama/aidobench/store.py:255)  
    A crash after publishing a spooled raw file but before appending `pending.jsonl` leaves an orphan that `sync()` never discovers. The append is not fsynced either. Recover pending files by scanning the spool or use a durable per-record manifest committed atomically with publication.

I checked the required context, changed code and tests, gate callers, scheduler recovery/lease paths, API/DOM handling, ledger publication, spool synchronization, A/B assignment, adaptive rules, and assessment export. In-memory probes confirmed the cases noted above. Separate gate probes confirmed that advisory approvals, mock-mode local approvals, and missing/incomplete review context remain blocked.

Validation passed:

- Ruff lint with `--no-cache`.
- Ruff format check: **118 files already formatted**.
- `git diff --check 8b1fdf5 29d4ada`.

The new tests exercise useful end-to-end and failure paths; loopback tests are correctly marked for environment B. Several boundary cases above lack coverage, and the removed post-answer telemetry regression has no equivalent campaign test.

I did not run pytest, filesystem mutation tests, socket tests, actual concurrency/share-failure tests, models, servers, or AIDO. No network was used and no files were modified. The documented sandbox failure and frozen live campaign are limitations, not findings.