VERDICT: CHANGES_REQUESTED
REVIEWED_SHA: 5ebe7b7c2f9a125f0497f3ee5211e351ac2870ef
CONTEXT_COMPLETE: true

Fix verification covers `2da2b3f..HEAD`. The overall verdict covers `8b1fdf5..HEAD` against `review-request-1.md` and the refined scrubbing requirements.

| Finding | Status | Evidence |
|---|---|---|
| R2-1 — credential protection | **PARTIALLY FIXED** | Previous examples are removed; the values below still reach the transport. |
| R9-1 — metadata exclusions | **PARTIALLY FIXED** | `ID_TOKEN` and `PASSWORD_RESET_TOKEN` are protected, but the new token-count exception overrides later credential words. See R12-1. |
| R10-1 — plural credential names | **FIXED** | Standalone `API_KEYS`, `PASSWORDS`, `secrets`, `ACCESS_TOKENS` and `auth_tokens` examples are scrubbed. |
| R10-3 — indexed assignments | **FIXED** | Reported single-line and multiline assignments are scrubbed, including whitespace before `]`. |
| R10-4 — `.netrc` default | **FIXED** | Reported default entries are scrubbed, including an intervening `account` field. |
| R11-1 — authentication-token collections | **FIXED** | Both reported collection examples lose their values. |
| R11-2 — indexed-key whitespace | **FIXED** | Both reported assignments lose every value fragment. |
| R11-3 — `.netrc` account field | **FIXED** | The reported entry loses its password. |

The following findings were independently reproduced through `OllamaReviewer.review()`, using the real prompt builder and an injected fake transport. All values are synthetic.

1. **R12-1 — High: the new token-count exception exempts names ending in credentials.**
   [adapter.py:226](/C:/Users/Darts/aorv/src/aido/agents/ollama/adapter.py:226)

   ```python
   MAX_TOKENS_API_KEY = "synthetic-new-metric"
   ```

   The complete value reaches the transport in plain text and an added diff line. `_TOKEN_COUNT.match(name)` accepts the `MAX_TOKENS_` prefix without checking the remaining `API_KEY`. It therefore overrides the last credential word, contrary to the refined exclusion rule.

   This is a regression in `2da2b3f..HEAD`: the previous scrubber removes this value.

   **Fix:** constrain token-count exclusions to complete recognized metric names and prevent them from overriding a later credential marker. Add standalone transport regressions.

2. **R12-2 — High: YAML anchors and tags expose continuation values.**
   [adapter.py:253](/C:/Users/Darts/aorv/src/aido/agents/ollama/adapter.py:253)

   Both valid YAML examples transmit their password:

   ```yaml
   password: &db_password
     synthetic-new-anchor
   ```

   ```yaml
   password: !!str |
     synthetic-new-tag
   ```

   The key line is scrubbed, but `deeper` becomes false because the remainder begins with `&` or `!`. The scanner consequently preserves the indented value. YAML parsing confirmed both values belong to `password`; disclosure reproduces in plain text and added/removed diff lines.

   **Fix:** recognize YAML node properties before determining whether the value continues on subsequent lines. Add isolated anchor/tag and diff regressions.

3. **R12-3 — High: common XML credential fields are transmitted unchanged.**
   [adapter.py:96](/C:/Users/Darts/aorv/src/aido/agents/ollama/adapter.py:96)

   Maven-style and NuGet-style credential fields both escape scrubbing:

   ```xml
   <server><id>repo</id><password>synthetic-new-xml</password></server>
   <add key="ClearTextPassword" value="synthetic-new-nuget" />
   ```

   Neither matcher associates these explicitly credential-named fields with their values. Both values reach the transport unchanged in plain text and added/removed diff lines. XML parsing confirmed the examples are valid.

   **Fix:** add targeted handling for credential-named XML elements and key/value configuration entries, including multiline values.

R12-2 and R12-3 already existed at `2da2b3f`; they remain defects within the overall branch range. No additional blocker was identified outside credential handling.

I checked the required context, adapter/client/edit boundaries, assessment qualification and gate callers, provider waiting/recovery, API/DOM changes, benchmark ledger/GPU/adaptive/storage/export paths, and test replacements/markers. The documented exclusions were not counted as findings.

Validation on Windows, Python **3.13.16**, using the existing main-checkout venv:

- **21 selected provider test functions** and **five extracted pure campaign tests** passed by direct invocation.
- **45 standalone transport checks** of 15 prior-finding examples passed.
- Nine gate probes, six qualification probes and three malformed-assessment rejection checks passed.
- Ruff passed; formatting reported **118 files already formatted**.
- Both range-specific `git diff --check` checks passed.

I did not run full pytest, filesystem mutation tests, actual concurrency/share-failure tests, network requests, models, servers or AIDO. No files or refs were changed; HEAD remained unchanged and the worktree clean.