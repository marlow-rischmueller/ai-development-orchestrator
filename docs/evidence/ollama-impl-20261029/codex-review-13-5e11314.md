VERDICT: CHANGES_REQUESTED
REVIEWED_SHA: 5e11314c6db58bf1da33ef2fe3539dcc370cc2a2
CONTEXT_COMPLETE: true

Fix verification covers `5ebe7b7..HEAD`; the overall verdict covers `8b1fdf5..HEAD` against `review-request-1.md` and the refined scrubbing requirements.

| Finding | Status | Evidence |
|---|---|---|
| R2-1 — credential protection | **PARTIALLY FIXED** | Original examples are scrubbed. The YAML/XML values below still reach the transport. |
| R9-1 — metadata exclusions | **FIXED** | `ID_TOKEN` and `PASSWORD_RESET_TOKEN` are scrubbed; the token-count exception no longer exempts `MAX_TOKENS_API_KEY`. |
| R12-1 — token-count exception | **FIXED** | Counter recognition now requires the complete name. The reported value is removed in plain text and added/removed diff lines. |
| R12-2 — YAML properties | **PARTIALLY FIXED** | Reported anchor and tagged-block examples are removed. Quoted continuations after properties still leak; R13-1. |
| R12-3 — XML credentials | **PARTIALLY FIXED** | Reported Maven/NuGet examples are removed. Attribute ordering and multiline layouts still expose values; R13-2. |

All reproductions below used `OllamaReviewer.review()`, the real prompt builder and an injected fake transport. Values are synthetic. Each example was tested independently in plain text and added/removed diff lines.

1. **R13-1 — High: YAML properties still hide quoted continuations from the scanner.**
   [adapter.py:262](/C:/Users/Darts/aorv/src/aido/agents/ollama/adapter.py:262), [adapter.py:267](/C:/Users/Darts/aorv/src/aido/agents/ollama/adapter.py:267)

   Both valid YAML forms transmit the continuation fragment:

   ```yaml
   password: &db_password "first
     synthetic-quoted"
   ```

   ```yaml
   password: !!str "first
     synthetic-tagged"
   ```

   `_scan()` receives the original remainder containing the anchor/tag, so it misses the opening quote. Property removal happens afterward and affects only `deeper`, which is false for the quoted value. The following secret fragment is preserved. YAML parsing confirmed both fragments belong to `password`.

   **Fix:** recognize/remove YAML node properties before initializing quote and continuation tracking. Add separate transport regressions for anchored/tagged quoted values.

2. **R13-2 — High: XML scrubbing depends on attribute order and line layout.**
   [adapter.py:144](/C:/Users/Darts/aorv/src/aido/agents/ollama/adapter.py:144), [adapter.py:149](/C:/Users/Darts/aorv/src/aido/agents/ollama/adapter.py:149)

   These valid XML forms transmit their credential values:

   ```xml
   <add value="synthetic-reordered" key="ClearTextPassword" />
   ```

   ```xml
   <add
     key="ClearTextPassword"
     value="synthetic-multiline" />
   ```

   ```xml
   <password
     xmlns="urn:config">
   synthetic-element
   </password>
   ```

   In the first form, scrubbing starts after the already-emitted value. In the second, the equally indented `value` attribute escapes continuation removal. In the third, the split opening tag is not recognized, so the entire element survives. XML parsing confirmed all three examples are valid.

   **Fix:** track complete XML start tags/elements across lines and associate credential names with their values regardless of attribute order or indentation. Add isolated transport regressions.

I checked the required context, adapter/client/edit boundaries, worker context selection, assessment qualification and gate callers, provider waiting/recovery, API/DOM changes, benchmark ledger/GPU/adaptive/storage/export paths, and test replacements/markers. No additional blocker was identified outside credential handling. Documented exclusions were not counted as findings.

Validation on Windows, Python **3.13.16**, using the existing main-checkout venv:

- **23 selected provider test functions** and **five extracted pure campaign tests** passed by direct invocation.
- Original round-12 reproductions passed standalone transport checks.
- Ten gate probes and six qualification probes passed; three malformed assessments were rejected.
- Ruff passed; formatting reported **118 files already formatted**.
- Both range-specific `git diff --check` checks passed.

I did not run full pytest/A/B suites, filesystem mutation tests, actual concurrency/share-failure tests, network requests, models, servers or AIDO. No files or refs were changed; HEAD remained unchanged and the worktree clean.