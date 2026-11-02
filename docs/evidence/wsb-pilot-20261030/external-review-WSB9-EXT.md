# External ChatGPT review WSB9-EXT – record and resolution

**Review type:** external ChatGPT review – **not** a Codex approval. No earlier APPROVED
decision carries over to later changes. The result file is kept unchanged outside Git; this
record does not replace it.

| Field | Value |
|---|---|
| Request | [review-request-WSB9-EXT.md](review-request-WSB9-EXT.md) |
| Package | `AIDO_review_WSB9-EXT_768de8a.zip` (sha256 `e4850037a1fdbc4ac8a419cf563a625c98427813ddc1c7f6dc45e3d71e0cac82`) |
| Result file (local, not in Git) | `C:\Users\Darts\Projects\AIDO-Reviews\WSB9-EXT_20261101\REVIEW_RESULT_WSB9-EXT.md`, sha256 `e2e0021822ea3fc2d9d3deaf9299a178535035a184af3eb3ca5b1dac1a8988aa` |
| Reviewed SHA / range | `768de8a` / `27ba008..768de8a` (code `716eaac`) |
| Verdict | **CHANGES_REQUESTED** |
| Context complete | true (Linux reviewer: no Windows host, no `wsb.exe`, no independent telemetry; SHA from manifest) |
| Tests by reviewer | Linux, Python 3.13.5, pytest 9.0.2: `test_wsb_config.py` 168 passed; `test_wsb_sandbox.py` 112 skipped (Windows only); 3 mutation copies fail as stated; manifest 178/178 |
| WSB8-1…4 | all **FIXED** (WSB8-2 for the 8.3 mechanism; remote drives became WSB9-1) |
| NETWORK_EXCEPTION_SAFE | yes-with-conditions |
| VGPU_DETECTION_RELIABLE | yes-with-conditions |
| SUFFICIENT_FOR_24_ANSWERS | **no** |
| Earlier findings reopened | none |

## Findings and resolution (`b84926a`)

| ID | Severity | Finding | Author check | Resolution |
|---|---|---|---|---|
| WSB9-1 | medium | A mapped network drive letter resolves via `realpath` to a UNC path; `drive_type` returns `None` for UNC and `None` was accepted, so the local-fixed-root gate passed | **confirmed** in code (`wsb.py` `716eaac`: `check_pilot_root` checked UNC only on the spelling, the drive type only on the resolved path). New tests reproduce it on `f5fb0ef`: root resolving to UNC and mapped letter → `DID NOT RAISE`; SUBST alias accepted; drive remapped after staging → sandbox would start (`completed`). The host has a real mapped SMB letter; it was **not** used for tests (only its letter metadata was read once while designing the probe). | `drive_facts`/`check_local_drive`/`local_fixed_path`: the **spelled** letter is judged first (before `check_chain`/`realpath` touch anything): `GetDriveTypeW` = fixed, exactly one DOS target `\Device\HarddiskVolumeN`, a volume GUID; otherwise refused (network, SUBST `\??\…`, redirector/MUP, removable, optical, RAM, unknown, unanswered). UNC refused as typed, after `abspath` and after resolving; the resolved path must stay on the same letter. Audit refuses share spellings without resolving them. `stage_run` checks the tools folder; `recheck_staged` repeats root, protected-folder and drive checks right before the launch (`StagedRun.forbidden`). |
| WSB9-2 | low | `live-20261101-diag/01-check-pre-run.json` is not valid JSON | confirmed; only that file of all evidence JSON is invalid; it is a hand-made capture, not raw output | Original unchanged; lossless labelled transcription + [correction note](live-20261101-diag/01-check-pre-run.CORRECTION-WSB9-2.md); report text corrected with a marked note. |
| WSB9-3 | low | Ctrl+C stores no run-internal stop confirmation; "all 10 stops verified" too strong | confirmed for all three Ctrl+C runs (31.10., 31.10. WSB8, 01.11.) | [CORRECTION_WSB9-3_STOP_EVIDENCE.md](CORRECTION_WSB9-3_STOP_EVIDENCE.md): 9/10 run-level verified on 01.11.; claims marked as corrected. `SandboxRun.stop_checks` and `run_staged(on_result=…)`; new live script (not executed) and offline harness in [wsb9-live-plan/](wsb9-live-plan/). |

Tests on `b84926a`: WSB files 324 passed / 2 skipped; 45 new tests fail on `f5fb0ef`;
Suite A 1141 passed / 32 skipped / 214 deselected (11:00 min); offline harness 5/5.
Independent review of `b84926a`: [codex-review-WSB9-CODEX-assessment.md](codex-review-WSB9-CODEX-assessment.md)
(CHANGES_REQUESTED: WSB9-1/2/3 fixed; new WSB10-1/2 medium, WSB10-3 low).
