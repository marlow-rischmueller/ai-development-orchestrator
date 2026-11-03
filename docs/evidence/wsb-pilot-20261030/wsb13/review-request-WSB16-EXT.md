# External review WSB16-EXT – WSB13/14/15 fixes and the minimal answer driver

You are an independent security and functional reviewer (external ChatGPT review). You did
not write this code and have no access to the author's conversation. The package is
self-contained; nothing runs on the author's machine. Your previous result (WSB10-EXT) is in
`context/`.

## Package

- `MANIFEST.json`: sha256 of every file; `reviewed_sha` = the exact commit (`git archive`).
- `repo/`: `src/aido` (complete), `benchmarks/ollama` (harness incl. `aidobench/wsbdriver.py`,
  suites, tasks), tests (`test_wsb_sandbox.py`, `test_wsb_config.py`, `test_wsb_nofollow.py`,
  `test_wsb13.py`, `test_wsb_answer_driver.py`, `test_ollama_worker_v2_campaign.py`,
  `test_ollama_campaign.py`, `conftest.py`), `pyproject.toml`, `AGENTS.md`, `docs/SECURITY.md`,
  `docs/WINDOWS_SANDBOX_PILOT.md`, `docs/WSB_ANSWER_DRIVER_DESIGN_2026-11-02.md` (corrected),
  `docs/ollama/CAMPAIGN_PREP_20261103.md`, `docs/evidence/wsb-pilot-20261030/wsb13/` (record,
  three Codex reports verbatim, review requests, prepared live plan).
- `diff/`: `3c13416..HEAD` for `src`, `tests`, `benchmarks` and the log.

## History

WSB10-EXT (yours, on `4455537`/code `3c13416`) requested WSB13-1…6. The author fixed them
(`3722f5a`), then three read-only Codex rounds followed (WSB13-CODEX → WSB14-1…7, WSB14-CODEX →
WSB15-1…8, WSB15-CODEX on `02038e6`); all fixes are in this commit. Codex rounds are internal
checks, not an external release. **No live Windows Sandbox run and no stored worker answer were
executed for this code**; Windows tests ran on the author's machine only (numbers in the record).

## Tasks

1. WSB13-1…6: FIXED / PARTIALLY / NOT FIXED with file:line evidence; same for the Codex
   findings WSB14-1…7 and WSB15-1…8 (verify, do not trust the record).
2. WSB13-2 in particular: is the separation "watchdog thread never touches the output; every
   output call on the Inspector thread, bounded wait; stop via `wsb.exe` subprocesses" sound?
   Every path where a blocked/unresolved inspection could still allow a read, a `completed`
   status, a `settled` run or a further sandbox start. The author claims **no** hard timeout of
   native calls (abandoned, not cancelled) – is that disclosed correctly everywhere?
3. Driver (`aidobench/wsbdriver.py`, CLI `answers …` in `runner.py`): untrusted answer import
   (text only, chain/link/hard-link/size/hash binding), host never executes answer code,
   staging, settled-only outcomes, integrity rechecks, restart gate (`unresolved`), journal,
   `Unscored` vs. failure, approval + `--execute`, provenance per run, `export_campaign`.
4. Result integrity: is every result clearly `guest_reported`/`provisional`/`accepted=false`?
   Is the plausibility check (`expected_hidden_total`) presented honestly?
5. Campaign wiring for `worker-v2` (profile W, frozen wording, one-shot ledger).
6. Is the prepared live plan (`WSB13_LIVE_PLAN.md`, incl. the oplock probe) safe and
   sufficient as the next supervised step? What must be added before the 24 stored answers?

## Report format

```
VERDICT: APPROVED | CHANGES_REQUESTED
REVIEWED_SHA: <from MANIFEST.json>
CONTEXT_COMPLETE: true|false (+ what is missing)
FINDINGS: id WSB17-<n>, severity, file:line, description, scenario, required fix
STATUS_OF_PREVIOUS: WSB13-1..6, WSB14-1..7, WSB15-1..8
SUFFICIENT_FOR_REFERENCE_TRIAL: yes|no (+ conditions)    # trusted reference answers
SUFFICIENT_FOR_24_STORED_ANSWERS: yes|no (+ conditions)
TESTS_EXECUTED: what you ran and where
```

Write the result as `REVIEW_RESULT_WSB16-EXT.md` (the user puts it next to the ZIP).
