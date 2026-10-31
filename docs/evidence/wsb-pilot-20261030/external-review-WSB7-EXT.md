# External ChatGPT review WSB7-EXT – record and resolution

**Review type:** external ChatGPT review (user instruction 31.10.2026, Codex suspended) –
**not** a Codex approval.

| Field | Value |
|---|---|
| Request | [review-request-WSB7-EXT.md](review-request-WSB7-EXT.md) |
| Package | `AIDO_review_WSB7-EXT_36988e0.zip` (sha256 `1a9a91c6…62c2`) |
| Result file (local, not in Git) | `C:\Users\Darts\Projects\AIDO-Reviews\WSB7-EXT_20261031\CustomDartSoftware_Unabhaengiger_Pruefbericht_2026-10-25.md`, sha256 `6abdd461f599c3d149a9e5260d5ced8f844241b192f1ec11dfaafda81b1d3554` (file name chosen by the reviewer; content header `REVIEW_RESULT_WSB7-EXT`) |
| Reviewed SHA / range | `36988e0` / `bcdb728..36988e0` (code `bcdb728..0ba4b53`) |
| Verdict | **CHANGES_REQUESTED** |
| Context complete | true (no Windows machine / independent telemetry) |
| Tests by reviewer | Linux, Python 3.13.5, pytest 9.0.2: 81 skipped (module-level Windows skip); own in-memory checks reproduced WSB7-1/2/3/4 |
| SUFFICIENT_FOR_24_ANSWERS | **no** (after fixes and re-review: possible yes-with-conditions) |
| Earlier findings reopened | none |

## Findings and resolution

| ID | Severity | Finding (short) | Author check | Resolution (`78543f8`) |
|---|---|---|---|---|
| WSB7-1 | medium | Audit checked mapping count/containment/writable count, not identity of host folder, guest destination and mode | confirmed | `audit_config(…, input_dir, tools_dir, output_dir)` validates exactly the three `(HostFolder, SandboxFolder, ReadOnly)` tuples of the staged run in order, one `MappedFolders` with exactly three `MappedFolder` with exactly three leaf fields; output must be the empty `out` of the same run below `runs/`; tests for canary mapping, swapped/writable modes, duplicate/empty/moved destinations, `TRUE`, fourth/missing mapping, order, outside root, missing/duplicate/extra field, attribute, unknown child, second container, top-level `MappedFolder`, non-empty/foreign output |
| WSB7-2 | medium | `MemoryInMB` only digits; settings allowed 2048–8192; nested elements/attributes not rejected | confirmed | `WsbSettings` accepts only `4096` (`APPROVED_MEMORY_MB`); audit validates the whole tree (root, attributes, text/tail, leaf-only settings, cardinality, exact `4096`), returns parse errors as problems; tests for 1024/2048/8192/12288, full-width digits, huge value, nested child, attributes, namespace, root text/tail, `LogonCommand` top-level and nested, malformed XML |
| WSB7-3 | medium | `_structured` turned missing/`null` names into `[]`; video rule accepted any `Microsoft ` prefix | confirmed; **also affects the network-adapter fact** (same function) | Guest queries emit `count`; `_structured` requires `names` as a JSON array of strings and `count == len(names)`; missing/null/string/inconsistent = error (inconclusive). `judge_boundary` requires `video == []`. Windows PowerShell 5.1.26100.9711 checked: `@()` → `[]`, one element → `["a"]`. Live vGPU-off control after the fix still pending |
| WSB7-4 | low | Client `kill()` suppressed only `OSError`; no reaping; could mask a deferred interrupt | confirmed | `_end_client`: kill only if running, bounded `wait(10 s)`, other exceptions recorded as events, `BaseException` returned and raised only after cleanup, never replacing an earlier pending one; tests for `RuntimeError`/`ValueError`/`OSError`, interrupt during client end, pending cleanup interrupt kept, failing `poll`, `launch_guest` failing after start, client exit 0 without result |

Also addressed: platform-neutral tests split into `tests/test_wsb_config.py` (no Windows
skip; verified on Windows only), and two overstated evidence claims in
`LIVE_RESULTS_20261031.md` / `SECURITY_REPORT_20261031.md` (DevShare contact, residual
processes) were qualified as requested in task 4.

## Next

Live re-check with synthetic cases (scope to be confirmed by the user), then package
**WSB8-EXT** under `C:\Users\Darts\Projects\AIDO-Reviews\`.
