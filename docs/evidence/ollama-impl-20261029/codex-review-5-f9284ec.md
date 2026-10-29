VERDICT: CHANGES_REQUESTED
REVIEWED_SHA: f9284ecab44da248eeb2b8493779015797bc1e56
CONTEXT_COMPLETE: true

Fix verification covers `606ab85..HEAD`; the overall verdict covers `8b1fdf5..HEAD` against `review-request-1.md`.

| Round-4 finding | Status | Evidence |
|---|---|---|
| R2-1 — High: credential refusal | **PARTIALLY FIXED** | Reported `&&` and inline assignments are detected. Common quoted Windows `set` assignments still reach generation. |
| R4-1 — Medium: send after cancellation | **PARTIALLY FIXED** | Cancellation during pending connection establishment is handled. Cancellation after the check can still cause automatic reconnection and sending after the caller returns. |

1. **R2-1 — High, residual: quoted Windows credential assignments bypass refusal.**
   [adapter.py:105](/C:/Users/Darts/aorv/src/aido/agents/ollama/adapter.py:105)

   `contains_secret('set "DB_PASSWORD=ordinary-private-password"')` returns `False`, including when followed by `&& python app.py`. A probe through `generate()` delivered this unchanged synthetic credential to the fake chat transport. This standard Windows syntax can appear in selected `.bat` files or task text.

   **Fix:** recognize quoted CMD assignment wrappers and their terminators, while preserving variable-reference exclusions. Add regressions through prompt refusal.

2. **R4-1 — Medium, residual: cancellation can close the connection before `request()` automatically reconnects.**
   [client.py:122](/C:/Users/Darts/aorv/src/aido/agents/ollama/client.py:122), [client.py:148](/C:/Users/Darts/aorv/src/aido/agents/ollama/client.py:148)

   The worker can pass the abandonment check, then be delayed before `connection.request()`. Cancellation closes its socket and returns after the bounded join. When the worker resumes, stdlib `HTTPConnection` automatically reconnects and sends.

   An entirely in-memory probe used the real stdlib request/send implementation with fake sockets, delaying `settimeout()`. It observed **caller returned cancelled → second connection → HTTP bytes sent**. The worker’s eventual cleanup does not prevent generation from starting after Stop-now acknowledgement.

   **Fix:** prevent automatic reconnection after cancellation and enforce abandonment at the actual connection/send boundary. Add this interleaving to the regression coverage.

3. **R5-1 — Medium, new: shell detection rejects ordinary Python variable references.**
   [adapter.py:106](/C:/Users/Darts/aorv/src/aido/agents/ollama/adapter.py:106)

   The new pattern treats `(` as an assignment boundary and accepts dotted identifiers as credential values. Both examples returned `False` at `606ab85` and return `True` now:

   ```python
   client = Client(api_key=settings.api_key)
   connect(password=password_value)
   ```

   Selected source or review diffs containing these harmless expressions therefore cause `POLICY_BLOCK`, preventing the Ollama step.

   **Fix:** distinguish shell assignments from programming-language keyword arguments and retain reference-expression exclusions. Add negative regressions for these examples.

Checked the required context, adapter/edit boundaries, assessment qualification and gate callers, waiting/recovery, API/DOM changes, benchmark ledger/GPU/adaptive/storage/export paths, and test replacements/markers. The documented limitations were excluded as findings.

Validation used Windows/Python **3.13.16**, the existing main-checkout venv, and this detached review checkout:

- Ruff lint passed; format check: **118 files already formatted**.
- Both range-specific `git diff --check` commands passed.
- **17 selected test functions passed** by direct invocation, including both transport regressions; five campaign functions were extracted without executing their module initialization.
- In-memory probes reproduced all three findings.

I did not run pytest, filesystem mutation tests, real socket/concurrency/share-failure tests, network requests, models, servers or AIDO. No files or refs were modified; HEAD remained unchanged and the worktree remained clean.