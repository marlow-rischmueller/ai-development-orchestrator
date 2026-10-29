VERDICT: CHANGES_REQUESTED
REVIEWED_SHA: 96c081ca1eddda013937ff20bf42f2ce1866801f
CONTEXT_COMPLETE: true

Fix verification covers `fb5c35f..HEAD`; the overall verdict covers `8b1fdf5..HEAD` against `review-request-1.md`, incorporating this round’s scrubbing design.

| Round-7 finding | Status | Evidence |
|---|---|---|
| R2-1 — High: credential protection | **PARTIALLY FIXED** | The reported dotted shell/CMD passwords and plain YAML block now lose their values. Other common forms still reach the fake transport; see below. |
| R7-1 — High: escaped-quote partial disclosure | **FIXED** | Both the reported escaped-quote assignment and same-line YAML passphrase are removed completely. Neither complete values nor secret fragments reached the fake transport. |

The following findings were reproduced through `OllamaReviewer.review()` with the real prompt builder and an injected fake transport.

1. **R8-1 — High: the new key matcher regresses previously protected credential names.**
   [adapter.py:94](/C:/Users/Darts/aorv/src/aido/agents/ollama/adapter.py:94)

   Both assignments reach the transport unchanged:

   ```text
   DB_PWD=ordinary-private-password
   API_KEY_PROD=ordinary-private-password
   ```

   The replacement regex drops `PWD` and requires the credential marker to end the key, losing common environment suffixes. Executing the previous scrubber extracted from `fb5c35f` confirmed that it removed both values.

   **Fix:** restore `PWD` and recognize common credential-name suffixes while retaining explicit exclusions for metrics such as `tokens_per_second`. Add transport-level regressions.

2. **R8-2 — High: an empty line remainder incorrectly exempts a multiline credential value.**
   [adapter.py:125](/C:/Users/Darts/aorv/src/aido/agents/ollama/adapter.py:125)

   These common YAML and JSON forms are transmitted unchanged:

   ```yaml
   password:
     ordinary-private-password
   ```

   ```json
   "password":
     "ordinary-private-password",
   ```

   `rest.strip() or "$X"` turns an empty remainder into an exempt variable reference. Consequently, the later `value == ""` continuation handling is unreachable.

   **Fix:** exempt only an actual, nonempty pure reference. Inspect and remove subsequent value lines when the key’s line has no value.

3. **R8-3 — High: unified-diff prefixes defeat indentation-based continuation removal.**
   [adapter.py:136](/C:/Users/Darts/aorv/src/aido/agents/ollama/adapter.py:136), [adapter.py:144](/C:/Users/Darts/aorv/src/aido/agents/ollama/adapter.py:144)

   Actual review material can contain:

   ```diff
   +password: |
   +  ordinary-private-password
   +next: 1
   ```

   The outgoing prompt contains:

   ```diff
   +password: [ENTFERNT]
   +  ordinary-private-password
   +next: 1
   ```

   `_indent()` sees zero indentation on both lines because they start with `+`. The same failure occurs for an added multiline bracketed value. The new regression test supplies plain text without diff prefixes.

   **Fix:** account for unified-diff line prefixes when determining value continuations. Test complete outgoing review prompts containing realistic diff hunks.

4. **R8-4 — High: ordinary quoted and partially populated bracketed continuations expose secret fragments.**
   [adapter.py:133](/C:/Users/Darts/aorv/src/aido/agents/ollama/adapter.py:133)

   These valid shell and Python assignments retain their second secret fragment:

   ```sh
   DB_PASSWORD="first-private-fragment
   second-private-fragment"
   ```

   ```python
   password = ("first-private-fragment"
       "second-private-fragment")
   ```

   The scanner tracks only triple quotes and recognizes bracketed continuation only when the first line ends with an opening bracket. Both outgoing prompts report a replacement while still containing `second-private-fragment`.

   **Fix:** track unclosed ordinary quotes and brackets even when content follows the opening delimiter. Assert absence of every secret fragment in transport-level tests.

I checked the required documents, adapter/client/edit/context boundaries, assessment qualification and gate callers, provider waiting/recovery, API/GUI changes, benchmark ledger/GPU/adaptive/storage/export paths, and test replacements/markers. The documented exclusions were not counted as findings.

Validation used Windows, Python **3.13.16**, and the existing main-checkout venv:

- **24 selected test functions passed** by direct invocation, including five extracted pure campaign tests.
- **11 additional in-memory gate checks passed**; three incomplete assessment variants were rejected.
- Ruff lint passed; formatting reported **118 files already formatted**.
- Both range-specific `git diff --check` checks passed.

I did not run full pytest, filesystem mutation tests, real concurrency/share-failure tests, network requests, models, servers or AIDO. HEAD remained unchanged and the worktree remained clean.