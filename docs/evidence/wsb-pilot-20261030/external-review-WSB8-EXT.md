# External ChatGPT review WSB8-EXT – record and resolution

**Review type:** external ChatGPT review (user instruction 31.10.2026, Codex suspended) –
**not** a Codex approval. No earlier APPROVED decision carries over to later changes.

| Field | Value |
|---|---|
| Request | [review-request-WSB8-EXT.md](review-request-WSB8-EXT.md) |
| Package | `AIDO_review_WSB8-EXT_27ba008.zip` (sha256 `a059d0075e195a14965e1d7b6be2cef0bbdc28b10d28f4fdae95ae013ea4626d`) |
| Result file (local, not in Git) | `C:\Users\Darts\Projects\AIDO-Reviews\WSB8-EXT_20261031\REVIEW_RESULT_WSB8-EXT.md`, sha256 `726e3a8d90a0eb887f3df218380a7df01aa570266ea67c7fafca3f4972492ff7` |
| Reviewed SHA / range | `27ba008` / `36988e0..27ba008` (code `78543f8`, tests `1aba304`) |
| Verdict | **CHANGES_REQUESTED** |
| Context complete | true (no Windows host / `wsb.exe` / independent telemetry; SHA from manifest) |
| Tests by reviewer | Linux, Python 3.13.5, pytest 9.0.2: `test_wsb_config.py` 70 passed; `test_wsb_sandbox.py` 92 skipped (Windows only); manifest 149/149 |
| WSB7-1…4 | all **FIXED** for the original issues |
| WSB7 task-3 groups | (a) partially (test matrix), (b) fixed, (c) partially, (d) partially, (e) partially, (f) accepted limitation (no concurrent/hand-opened live test; operate exclusively) |
| SUFFICIENT_FOR_24_ANSWERS | **no** |
| LIVE_VGPU_ON_CONTROL_NEEDED | **yes** (recommended; only with separate user approval) |
| Earlier findings reopened | none |

## Findings and resolution (`17b8c5c`)

| ID | Severity | Finding | Author check | Resolution |
|---|---|---|---|---|
| WSB8-1 | medium | `Get-NetAdapter` without `-IncludeHidden` – hidden adapters not enumerated; `count` only counts the filtered list | confirmed (host lists 15 hidden adapters with `-IncludeHidden`) | Guest queries six fixed facts: visible adapters, **all adapters incl. hidden** (name, description, status, hidden, virtual, hardware), **IP addresses**, **default routes**, video controllers, display-class PnP devices; raw answers kept as evidence. `judge_network`: no visible adapter, every hidden adapter must be in `HIDDEN_ADAPTER_ALLOWLIST` (**empty** – no exception without user approval; even then only hidden+virtual+no hardware), only loopback addresses **and** `127.0.0.1` present (enumeration ran), no default route. Any failed/missing/malformed answer fails. |
| WSB8-2 | medium | Protected-folder overlap by spelling (`abspath`), not identity; 8.3 alias could pass | confirmed: real alias `C:\Users\Darts\DOCUME~1`; old code accepted an alias of a protected folder (test fails on `27ba008`) | `canonical()` (realpath, long names; device/`\\?\`/`\??\` refused), `is_within`/`same_location`/`overlaps` by canonical spelling **and** file ids of all existing ancestors; unresolvable identity = `WsbError`. `check_pilot_root` checks links on the spelled path first, then identity. Fixed layout enforced at staging and in the audit: tools exactly `<root>\tools`, input/output exactly `<root>\runs\<id>\in`/`out`. Tests with a real 8.3 alias, case, slashes, trailing separator, `..`, device prefixes, junction ancestor, the user's real `DOCUME~1`. |
| WSB8-3 | low | Audit accepted comments, PIs, CDATA, entities, char refs, BOM, XML declaration, external DOCTYPE | confirmed (11 variants pass on `27ba008`) | Lexical profile before parsing: no `<!`, no `<?`, only the five predefined entities, no control characters/BOM – DTDs never reach the parser; plus the text must equal the one canonical rendering for the run (byte-for-byte). |
| WSB8-4 | low | An interrupt in the start/watch body could be replaced by a later cleanup exception | confirmed (repro test fails on `27ba008`) | `run_staged` records the body's `BaseException`, always runs cleanup and client end, then re-raises the **original**; later ones are recorded as events. Also (task 1e): a `wsb exec` client not confirmed as ended after kill/wait makes the run `stop_failed` (result not read). |

Additional test gaps closed: every field of every mapping missing/duplicate/empty (27 cases),
non-Microsoft software video adapter, display-device channel, `KeyboardInterrupt` inside
`launch_guest`, hanging `wait()`, client exiting normally after the kill.

Counter-check: the new negative tests were run against the old code `27ba008` (extracted to
the ignored `.pt` folder, then deleted) and fail there for WSB8-1, -2, -3 and -4.

## Not done (needs the user)

- Live re-check (scope to be approved). Expected: `pass-probes` probably **fails** on hidden
  adapters (host has WAN miniports etc.); the live data then decides on an exact allowlist.
- Live vGPU control: plan [vgpu-control/VGPU_CONTROL_PLAN.md](vgpu-control/VGPU_CONTROL_PLAN.md),
  not approved, not executed.
- Hand-opened/concurrent sandbox: accepted limitation – operate exclusively and sequentially.
