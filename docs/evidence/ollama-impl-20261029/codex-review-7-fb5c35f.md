VERDICT: CHANGES_REQUESTED
REVIEWED_SHA: fb5c35fdc366e7b7109984469bc19b97cf95b67c
CONTEXT_COMPLETE: true

Fix verification covers `de7056d..HEAD`; the overall verdict covers `8b1fdf5..HEAD` against `review-request-1.md`.

| Round-6 finding | Status | Evidence |
|---|---|---|
| R2-1 — High: credential protection | **PARTIALLY FIXED** | Both reported `@set "DB_PASSWORD=ordinary-private-password"` forms are scrubbed before sending. Other common credential forms still pass through; see below. |
| R6-1 — High: shell-assignment regression | **FIXED** | Both `db_password=ordinary-private-password python app.py` and `(DB_PASSWORD=ordinary-private-password python app.py)` lose the password before reaching the fake transport. |

1. **R2-1 — High, residual: common credential values are sent unchanged.**
   [adapter.py:97](/C:/Users/Darts/aorv/src/aido/agents/ollama/adapter.py:97)

   Fake-transport probes confirmed unchanged transmission of:

   ```sh
   DB_PASSWORD=correct.horse.battery.staple python app.py
   ```

   ```bat
   @set "DB_PASSWORD=correct.horse.battery.staple"
   ```

   ```yaml
   password: |
     correct horse battery staple
   ```

   The dotted-identifier exclusion treats literal shell/CMD passwords as programming references. YAML block values are also missed. These forms can occur in task text, review material or selected source files.

   **Fix:** make reference exemptions depend on syntax/context; scrub literal shell/CMD values regardless of dots, and recognize YAML block scalars. Add transport-level regressions.

2. **R7-1 — High, new: partial scrubbing exposes the remainder of an escaped quoted password.**
   [adapter.py:94](/C:/Users/Darts/aorv/src/aido/agents/ollama/adapter.py:94), [adapter.py:123](/C:/Users/Darts/aorv/src/aido/agents/ollama/adapter.py:123)

   This valid shell assignment:

   ```sh
   DB_PASSWORD="first\"second-private-password"
   ```

   reaches the fake chat transport as:

   ```text
   DB_PASSWORD="[ENTFERNT]"second-private-password"
   ```

   The matcher treats the escaped quote as the closing delimiter and removes only the prefix. At `de7056d`, the same input triggered refusal of the entire prompt; HEAD therefore introduces an actual disclosure regression.

   Unquoted YAML passphrases have a related partial-removal problem: `password: correct horse battery staple` becomes `password: [ENTFERNT] horse battery staple`.

   **Fix:** identify and replace the complete value, handling escaped delimiters and YAML scalar boundaries. Test the outgoing prompt for retained secret fragments, including when `values_removed` is positive.

Replacing credentials instead of refusing prompts is a reasonable design choice. The current implementation does **not** establish the intended safety property: some complete values and significant secret fragments still leave the computer. These are concrete misses, independent of the documented limitation that detection is pattern-based.

Checked the binding documents, adapter/edit boundaries, assessment qualification and gate callers, waiting/recovery, API/DOM changes, benchmark ledger/GPU/adaptive/storage/export paths, and test replacements/markers.

Validation used Windows/Python **3.13.16**, the existing main-checkout venv, and this detached review checkout:

- **23 selected test functions passed** by direct invocation, including five extracted pure campaign tests.
- Additional in-memory gate probes passed.
- Ruff lint passed; formatting: **118 files already formatted**.
- Both range-specific `git diff --check` commands passed.
- Fake-transport probes reproduced both findings.

I did not run pytest, filesystem mutation tests, real concurrency/share-failure tests, network requests, models, servers or AIDO. The documented limitations were excluded as findings. HEAD and the clean worktree remained unchanged.