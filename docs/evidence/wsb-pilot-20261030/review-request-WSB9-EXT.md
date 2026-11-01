# External security re-review WSB9-EXT – Windows Sandbox pilot: WSB8-EXT corrections, network adapter exception, live vGPU control

**Review type:** external ChatGPT review (temporary replacement for Codex reviews, user
instruction 31.10.2026). Not a Codex approval. AIDO's security and quality requirements are
unchanged. Nothing in this package is approved yet; do not assume a positive outcome.

You are an independent security reviewer. You did not write this code and have no access to
the author's conversation. Everything you need is in this ZIP. If context is missing, say so
and set `CONTEXT_COMPLETE: false`. Do not call `wsb_guest.main()` (it shuts the machine down),
do not run `wsb_pilot run` and do not run `wsb_vgpu_control.py --i-have-approval`.

## Background

`context/WSB8-EXT-result.md` is the previous external review (on `27ba008`):
CHANGES_REQUESTED with WSB8-1/2 (medium) and WSB8-3/4 (low), `SUFFICIENT_FOR_24_ANSWERS: no`,
`LIVE_VGPU_ON_CONTROL_NEEDED: yes`. The author's resolution record is
`evidence/external-review-WSB8-EXT.md`. Since then:

| Commit | Kind | Change |
|---|---|---|
| `17b8c5c` | code + tests | WSB8-1: the guest queries six fixed facts (visible adapters, **all adapters incl. hidden** as 6-field records, IP addresses, default routes, video controllers, display-class PnP devices), and the raw answers are kept as evidence. `judge_network` has independent checks. WSB8-2: filesystem identity (`canonical`, file ids of ancestors, 8.3 aliases), fixed layout `<root>\tools` and `<root>\runs\<id>\in`/`out`. WSB8-3: lexical XML profile plus byte-exact canonical rendering. WSB8-4: the original body interrupt is kept, and an unconfirmed `wsb exec` client means `stop_failed`. |
| `d543d98` | docs/evidence | Live diagnosis: one `pass-probes` run, **rejected** only because of 4 hidden `Not Present` adapters (allowlist then empty) |
| `716eaac` | code + tests | **Approved narrow exception** (user decision 01.11.2026): `HIDDEN_ADAPTER_ALLOWLIST` = exactly four complete 6-field records. Duplicates, unknown or malformed entries are refused. Addresses, routes and probes stay independent checks. Wording changed to "no usable or unknown network adapters". |
| `e6b6c8c`, `fdf708a` | docs/evidence | Live: one `pass-probes` run with the exception (passed). Then full series: all 8 cases, cancel and Ctrl+C (10/10 passed, every stop verified). |
| `fafddd5` | evidence script | `vgpu-control/wsb_vgpu_control.py` hardened before the approved run. B does not start unless A's stop is verified; stop errors are recorded; integrity hashes are kept; detection requires both graphics channels. |
| HEAD | docs/evidence | Live vGPU control results, offline harness check of the control script, this request, status files |

Live evidence (all on Windows 11 Pro 10.0.26200, Windows Sandbox App 0.8.107.0):
- `evidence/LIVE_DIAGNOSE_20261101.md` and `evidence/live-20261101-diag/`: rejection on hidden adapters; host comparison.
- `evidence/LIVE_RESULTS_ALLOWLIST_20261101.md` and `evidence/live-20261101-allowlist/`: `pass-probes` with the exception.
- `evidence/LIVE_RESULTS_FULL_20261101.md` and `evidence/live-20261101-full/`: 8 cases, cancel and Ctrl+C.
- `evidence/vgpu-control/VGPU_CONTROL_RESULTS_20261101.md` and `evidence/vgpu-control/01-…json`: real vGPU-on/off control.
- Older evidence (31.10.) is kept for comparison.

## Scope

- `diff/27ba008..HEAD-sandbox.patch` (code and tests) – **primary scope**. Code commits:
  `17b8c5c`, `716eaac`.
- `diff/27ba008..HEAD-evidence-scripts.patch`: the live harness scripts (`wsb_cancel_live.py`
  copy with halt, `wsb_vgpu_control.py`, `vgpu_harness_check.py`).
- Full files under `repo/` at `REVIEWED_SHA` (`MANIFEST.txt`), especially
  `repo/src/aido/sandbox/wsb.py`, `wsb_guest.py`, `wsb_pilot.py`,
  `repo/tests/test_wsb_config.py` (platform-neutral) and `repo/tests/test_wsb_sandbox.py`
  (Windows only – review it statically if you cannot run it).
- Docs: `repo/docs/WINDOWS_SANDBOX_PILOT.md`, `diff/docs-pilot.patch`, `evidence/*.md`.
- Out of scope: the rest of AIDO (included so that the tests import) and the Ollama
  benchmark code.

## Tasks

1. For **each** of WSB8-1, WSB8-2, WSB8-3 and WSB8-4, and for every additional test gap
   named in the WSB8 review, state FIXED / PARTIALLY FIXED / NOT FIXED / ACCEPTED LIMITATION
   with file:line evidence.
2. **Network adapter exception** (`wsb_pilot.py`: `HIDDEN_ADAPTER_ALLOWLIST`,
   `_allowed_hidden`, `judge_adapters`, `judge_network`). Try to break it:
   - Is there any guest answer that passes while a usable or unknown adapter exists? Consider
     record construction in `wsb_guest.QUERIES["adapters_all"]` (`-f` formatting, `|` inside
     fields, empty fields, `$null`, localisation), duplicates, subsets, types, whitespace,
     ordering, and the interaction between the visible and the hidden enumeration.
   - Are the four records (Kernel Debug Network Adapter, Teredo, IP-HTTPS, 6to4, all
     `Not Present|True|True|False`) safe to accept? Could any of them carry traffic without
     an IP address or default route appearing?
   - Does accepting them weaken the boundary, given that addresses (only loopback, including
     `127.0.0.1`), default routes (none) and the active TCP/DNS/child probes and the
     host-side canary listener remain independent conditions?
   - Is "subset allowed" acceptable?
   - Is the user-required wording ("no usable or unknown network adapters demonstrated;
     four exactly defined, not-present virtual base devices accepted") used consistently?
3. **vGPU detection.** Assess the real live control (`evidence/vgpu-control/`). Run A
   (`<vGPU>Enable</vGPU>`) reported `Intel(R) UHD Graphics 630` on both channels, with
   `count` 1 and rc 0. Run B reported none, and its final configuration audit was `[]`.
   - Is the detection reliable enough for the safety decision?
   - Does any route remain where an enabled vGPU passes `judge_boundary`?
   - Is the hardened control script sound? Does run A's configuration differ only in
     `<vGPU>`? Is the result read only after a verified stop? Is the halt before B correct?
4. **WSB8-2 filesystem identity**: remaining routes through 8.3 aliases, junctions,
   symlinks, case, `..`, device prefixes, network paths, or TOCTOU between check and
   `wsb start`.
5. **WSB8-3 XML**: can any text pass `_lexical_problems` + canonical comparison and be read
   differently by `wsb.exe`? Is the audited text exactly the text given to `wsb start`?
6. **WSB8-4 cleanup**: can any exception or interrupt path skip the VM stop, replace the
   original interrupt, read a result before the verified stop, or leave the `wsb exec`
   client running unreported?
7. **Windows-specific negative tests**: is the coverage adequate for WSB8-1…4 and the
   adapter exception? Check for tests that pass trivially, hidden coverage loss
   (Windows-only skips, markers) and mutation strength. The author reports that a
   description-based, a property-based and a duplicate-blind variant of the exception each
   fail the new tests.
8. Regressions against WSB1–WSB8 (`context/previous-reviews/`, `context/WSB7-EXT-result.md`,
   `context/WSB8-EXT-result.md`).
9. **Tests.** If you can run Python 3.13 with pytest (`pip install -e .[dev]` from `repo/`),
   run `python -m pytest tests/test_wsb_config.py -q -p no:cacheprovider` (runs off Windows)
   and `tests/test_wsb_sandbox.py` (Windows only). Report platform and exact result.
   Author's results on Windows 11 (`.venv` Python 3.13.16):
   - `test_wsb_config.py` 168 passed;
   - `test_wsb_sandbox.py` 110 passed, 2 skipped (symlink rights);
   - Suite A (`not loopback and not git_transport`) on code `716eaac`: 1094 passed,
     32 skipped, 214 deselected;
   - Ruff, format and `git diff --check` clean;
   - Suite B not run (only `wsb_pilot.py` changed in `716eaac`).
10. **Evidence plausibility.** Check every `LIVE_*_20261101.md` and
    `VGPU_CONTROL_RESULTS_20261101.md` against its raw JSON. Do any claims overstate the
    evidence? Pay particular attention to stop guarantees and to statements about
    "no network adapter".
11. **Decision question.** Is the boundary at `REVIEWED_SHA`, as evidenced, sufficient to
    later execute the 24 stored model-generated worker answers (pytest only, one at a time,
    no network, 4096 MB)? Take into account that:
    - a separate execution driver still has to be written, tested and reviewed;
    - the user must approve the execution explicitly;
    - `forged-valid` is accepted as a measurement-validity limit;
    - hand-opened or concurrent sandboxes are an accepted limitation (operate exclusively).

## Required result file

Write **one** Markdown file named `REVIEW_RESULT_WSB9-EXT.md`:

```
# REVIEW_RESULT_WSB9-EXT
REVIEW_TYPE: external ChatGPT review
VERDICT: APPROVED | CHANGES_REQUESTED
REVIEWED_SHA: <SHA from MANIFEST.txt>
REVIEWED_RANGE: 27ba008..<REVIEWED_SHA>
CONTEXT_COMPLETE: true | false (+ what was missing)
TESTS_EXECUTED: yes/no (+ platform and exact result)

## Status of WSB8 findings
| ID | Status | Evidence |

## New findings
| ID | Severity (critical/high/medium/low/info) | File:line | Scenario | Required fix |
(IDs WSB9-1, …; "none" if none)

## Earlier findings reopened
(list or "none")

## Answers to tasks 1–11
...

## Decision question (task 11)
NETWORK_EXCEPTION_SAFE: yes | yes-with-conditions | no
VGPU_DETECTION_RELIABLE: yes | yes-with-conditions | no
SUFFICIENT_FOR_24_ANSWERS: yes | yes-with-conditions | no
Conditions / residual risks: ...
```

Approve only if there is no open critical, high or medium finding.
