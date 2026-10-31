# External security re-review WSB8-EXT – Windows Sandbox pilot, WSB7-EXT corrections

**Review type:** external ChatGPT review (temporary replacement for Codex reviews, user
instruction 31.10.2026). Not a Codex approval. AIDO's security and quality requirements are
unchanged.

You are an independent security reviewer. You did not write this code and have no access to
the author's conversation. Everything you need is in this ZIP. If context is missing, say so
and set `CONTEXT_COMPLETE: false`. Do not call `wsb_guest.main()` (it shuts the machine down)
and do not run `wsb_pilot run`.

## Background

`context/WSB7-EXT-result.md` is the previous external review (on `36988e0`): CHANGES_REQUESTED
with WSB7-1/2/3 (medium) and WSB7-4 (low), `SUFFICIENT_FOR_24_ANSWERS: no`. The author's
resolution record is `evidence/external-review-WSB7-EXT.md`. Corrections:

| Commit | Change |
|---|---|
| `78543f8` | `audit_config(xml, *, allowed_root, input_dir, tools_dir, output_dir)` validates the whole XML tree against one approved shape and the exact three mapping tuples of the staged run (WSB7-1/2); `WsbSettings` accepts only 4096 MB; guest fact queries emit `count`, `_structured` requires `names` as a JSON array of strings and `count == len(names)` (applies to network adapters and video); `judge_boundary` requires `video == []` (WSB7-3); `_end_client` bounded kill/wait of the `wsb exec` client, errors recorded, interrupts deferred without replacing an earlier one (WSB7-4); platform-neutral tests in `tests/test_wsb_config.py` |
| `1aba304` | Tests only: simulated vGPU-on and unclear video answers through `_video` → `_structured` → `judge_boundary` |

Live re-check after the corrections (user-approved scope: `check`, `pass-probes`, all 8
synthetic cases, cancel/Ctrl+C; **no live vGPU-on run**):
`evidence/LIVE_RESULTS_WSB8_20261031.md`, raw reports `evidence/live-20261031-wsb8/`.

## Scope

- `diff/36988e0..HEAD-sandbox.patch` (code + tests) – **primary scope**.
- Full files under `repo/` at `REVIEWED_SHA` (`MANIFEST.txt`), especially
  `repo/src/aido/sandbox/wsb.py`, `wsb_guest.py`, `wsb_pilot.py`,
  `repo/tests/test_wsb_config.py`, `repo/tests/test_wsb_sandbox.py`.
- Docs: `repo/docs/WINDOWS_SANDBOX_PILOT.md`, `evidence/*.md`.
- Out of scope: rest of AIDO (included so tests import), Ollama benchmark code.

## Tasks

1. For **each** of WSB7-1, WSB7-2, WSB7-3, WSB7-4 and every negative test the WSB7 review
   asked for (its task 3, items a–f), state FIXED / PARTIALLY FIXED / NOT FIXED / ACCEPTED
   LIMITATION with file:line evidence. Item (f) (hand-opened/concurrent sandbox live) was
   not tested live – classify it.
2. Try to break the new `audit_config`: find any configuration text that passes but weakens
   the approved boundary (network, vGPU, clipboard, audio/video input, printer, protected
   client, exactly 4096 MB, exactly the three mappings with input/tools read-only and the
   run's empty output writable, no `LogonCommand`). Consider XML features (comments,
   processing instructions, CDATA, entities, DOCTYPE, namespaces, whitespace, encoding
   declaration, BOM), path spelling (case, `..`, trailing separators, `\\?\`, 8.3 names,
   forward slashes) and whether `wsb.exe` could interpret the text differently from
   Python's `ElementTree`. Is the audited text exactly the text passed to `wsb start`?
3. `_structured` / `judge_boundary`: any remaining false-success route for "no network
   adapter" or "no video controller"? Is requiring `video == []` sound? Assess the simulated
   vGPU test (`test_a_detected_or_unclear_vgpu_always_fails_the_boundary`) and whether a
   **real live vGPU-on control** is necessary for the safety decision (the user will decide
   separately; give a reasoned recommendation).
4. `_end_client` and `run_staged` cleanup ordering: can any exception path skip the VM stop,
   lose an interrupt, read a result before the verified stop, or leave the client running
   unreported?
5. Regressions against WSB1–WSB7 (`context/previous-reviews/`, `context/WSB7-EXT-result.md`).
6. Tests: if you can run Python 3.13 with pytest (`pip install -e .[dev]` from `repo/`), run
   `python -m pytest tests/test_wsb_config.py -q -p no:cacheprovider` (should run off
   Windows) and `tests/test_wsb_sandbox.py` (Windows only). Author on Windows 11: **160
   passed, 2 skipped** for both files. Report platform and exact result.
7. Evidence plausibility of `LIVE_RESULTS_WSB8_20261031.md` against the raw JSON.
8. Decision question: is the boundary at `REVIEWED_SHA`, as evidenced, sufficient to later
   execute the 24 stored model-generated worker answers (pytest only, one at a time, no
   network, 4096 MB), given that a separate execution driver still has to be written and
   reviewed and the user must approve the execution explicitly? `forged-valid` is accepted
   as a measurement-validity limit.

## Required result file

Write **one** Markdown file named `REVIEW_RESULT_WSB8-EXT.md`:

```
# REVIEW_RESULT_WSB8-EXT
REVIEW_TYPE: external ChatGPT review
VERDICT: APPROVED | CHANGES_REQUESTED
REVIEWED_SHA: <SHA from MANIFEST.txt>
REVIEWED_RANGE: 36988e0..<REVIEWED_SHA>
CONTEXT_COMPLETE: true | false (+ what was missing)
TESTS_EXECUTED: yes/no (+ platform and exact result)

## Status of WSB7 findings
| ID | Status | Evidence |

## New findings
| ID | Severity (critical/high/medium/low/info) | File:line | Scenario | Required fix |
(IDs WSB8-1, …; "none" if none)

## Earlier findings reopened
(list or "none")

## Answers to tasks 1–8
...

## Decision question (task 8)
SUFFICIENT_FOR_24_ANSWERS: yes | yes-with-conditions | no
LIVE_VGPU_ON_CONTROL_NEEDED: yes | no (+ reason)
Conditions / residual risks: ...
```

Approve only if there is no open critical, high or medium finding.
