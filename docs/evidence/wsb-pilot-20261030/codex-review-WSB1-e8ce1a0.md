VERDICT: CHANGES_REQUESTED
REVIEWED_SHA: e8ce1a047088476d2a84ee0075a762c03945fd33
CONTEXT_COMPLETE: true

Checkout HEAD is `dfb239a4920f6bd67d818e4842654d9926ef9225`, detached. Its only difference from the reviewed commit is the review-request document. All five scoped files are unchanged.

1. **High — Mapped paths can traverse unchecked junctions.** [wsb.py:270](C:/Users/Darts/aot7/src/aido/sandbox/wsb.py:270), [wsb.py:275](C:/Users/Darts/aot7/src/aido/sandbox/wsb.py:275).
   `check_pilot_root` checks ancestors of the root, but staging subsequently trusts `root/runs`. An existing junction there redirects staging and mappings outside the validated root. Tools validation checks only the supplied directory itself, overlooking intermediate ancestors and junctions within its tree. `audit_config` checks lexical containment. A mocked check confirmed staging accepts these unchecked paths.
   **Fix:** Validate every mapping’s ancestry and contents, including staging parents; prevent replacement between validation and use through suitable Windows handles/access controls. Revalidate before launch.

2. **High — Source copying is vulnerable to replacement races.** [wsb.py:148](C:/Users/Darts/aot7/src/aido/sandbox/wsb.py:148), [wsb.py:159](C:/Users/Darts/aot7/src/aido/sandbox/wsb.py:159).
   Link checks, traversal, size checks and copying are separate operations. A concurrently modified source can replace an inspected directory with a junction or a regular file with a symlink. `copyfile(..., follow_symlinks=False)` can then recreate that symlink in the mapped input. File growth also bypasses the previously measured byte limit. Empty directories have no count limit; a mocked copy accepted three directories with `max_files=1`.
   **Fix:** Copy from verified, non-following handles with bounded reads; protect directory traversal against replacement, count directories, and validate the completed staging tree.

3. **High — Uncertain startup and cleanup errors can leave a VM running.** [wsb.py:458](C:/Users/Darts/aot7/src/aido/sandbox/wsb.py:458), [wsb.py:549](C:/Users/Darts/aot7/src/aido/sandbox/wsb.py:549), [wsb.py:606](C:/Users/Darts/aot7/src/aido/sandbox/wsb.py:606).
   If `wsb start` creates a VM but times out or returns unexpected output without a GUID, `handle` remains `None`, so cleanup is skipped. Mocked startup reproduced zero stop calls after simulated VM creation. During cleanup, exceptions from `launcher.running()` escape before stopping. Process-list command failures are also not distinguished reliably from an empty listing.
   **Fix:** Establish recoverable ownership across startup, handle ambiguous outcomes, and treat failed status queries as unknown. Cleanup must survive query failures and verify termination.

4. **High — Fallback cleanup can terminate somebody else’s sandbox.** [wsb.py:463](C:/Users/Darts/aot7/src/aido/sandbox/wsb.py:463), [wsb.py:476](C:/Users/Darts/aot7/src/aido/sandbox/wsb.py:476).
   The fallback discards the launched process handle and stops all matching sandbox process images using `/IM`. The earlier “none running” check is not an ownership guarantee: another launch can race it, or another sandbox can appear after this run ends. The mocked stop path confirmed all four global image-name kills.
   **Fix:** Require verifiable ownership and terminate only the owned instance. Refuse the fallback if reliable ownership cannot be established.

5. **High — Output traversal can defeat the host watchdog.** [wsb.py:309](C:/Users/Darts/aot7/src/aido/sandbox/wsb.py:309), [wsb.py:555](C:/Users/Darts/aot7/src/aido/sandbox/wsb.py:555).
   `output_usage` traverses the entire live tree before enforcing limits or checking cancellation/deadlines. Directory floods can consume unbounded traversal time and stack storage. It also checks a directory and later opens it by pathname, allowing replacement with a junction between operations. The output root itself is not checked before `scandir`.
   **Fix:** Enforce entry, byte, depth and time budgets during traversal; check cancellation within it; use traversal that cannot follow replaced reparse points. Require verified shutdown before consuming results.

6. **High — The baseline can contact the explicitly forbidden DevShare server.** [wsb_pilot.py:289](C:/Users/Darts/aot7/src/aido/sandbox/wsb_pilot.py:289), [wsb_pilot.py:306](C:/Users/Darts/aot7/src/aido/sandbox/wsb_pilot.py:306).
   `host_paths` includes `Z:\`, and `host_baseline` calls `os.path.exists` on it. Accessing that mapped drive can generate SMB traffic or reconnect to `192.168.178.41`. `NEVER_CONTACT` checks only explicit TCP targets. Mocked execution confirmed the `Z:\` filesystem access; no actual network access was performed.
   **Fix:** Remove network-drive/UNC filesystem probes from host and guest specifications. Enforce the exclusion across every operation capable of contacting a remote filesystem.

7. **Medium — Malformed results raise uncaught host exceptions.** [wsb.py:354](C:/Users/Darts/aot7/src/aido/sandbox/wsb.py:354), [wsb.py:364](C:/Users/Darts/aot7/src/aido/sandbox/wsb.py:364).
   In-memory checks reproduced `KeyError` for missing `exit_code`, `TypeError` for a list-valued status or null `stale_markers`, and `RecursionError` for 5,000 nested arrays in a 10,001-byte result. These escape instead of producing `invalid_result`.
   **Fix:** Validate required keys and all field shapes before accessing them, impose nesting limits, and convert decoding/validation failures into bounded infrastructure errors.

8. **Medium — Boundary judgment approves incomplete or inconclusive evidence.** [wsb_pilot.py:323](C:/Users/Darts/aot7/src/aido/sandbox/wsb_pilot.py:323), [wsb_guest.py:89](C:/Users/Darts/aot7/src/aido/sandbox/wsb_guest.py:89).
   Mocked calls returned `ok=true` with missing probes, blocked host baselines, and a non-JSON child report. Mandatory probe names/outcomes are not enforced; child output is searched for a substring instead of parsed. Adapter enumeration ignores the command’s return code, so command failure with empty stdout can resemble “no adapters.”
   **Fix:** Require complete expected probe coverage, conclusive positive host baselines, validated child results and successful fact collection. Missing, malformed or inconclusive evidence must prevent success.

9. **Medium — Pilot success ignores failed shutdown and integrity checks.** [wsb_pilot.py:394](C:/Users/Darts/aot7/src/aido/sandbox/wsb_pilot.py:394), [wsb_pilot.py:444](C:/Users/Darts/aot7/src/aido/sandbox/wsb_pilot.py:444), [wsb_pilot.py:464](C:/Users/Darts/aot7/src/aido/sandbox/wsb_pilot.py:464).
   `input_unchanged`, `source_unchanged`, `tools_unchanged` and successful shutdown do not participate in `as_expected`. After an expected result but failed stop, the loop aborts and `all_as_expected` can still be true despite unexecuted requested cases. Empty case selections also satisfy `all(...)`. Moreover, `tools_unchanged` compares manifest text rather than current tool contents.
   **Fix:** Require shutdown, integrity and completion of every requested case; reject empty selections. Recompute tool integrity and return a failing CLI status for unsuccessful reports.

10. **Medium — Canary creation can overwrite existing host files.** [wsb_pilot.py:249](C:/Users/Darts/aot7/src/aido/sandbox/wsb_pilot.py:249).
    The fixed `host-canary/canary.txt` is created with truncating `write_text`, without exclusive creation or junction checks. An existing file is overwritten and subsequently deleted; a linked parent can redirect the write outside the pilot root. Creation occurs before the cleanup `try`, so partial setup failures leave artifacts.
    **Fix:** Use unique names and exclusive, non-following creation within verified directories. Track ownership and remove only files successfully created by this invocation.

**Checks performed:** Read the complete scoped files and required repository context. Inspected rendered settings, XML escaping, argument-list subprocess calls, staging, lifecycle handling, result validation, probes and documentation. No direct shell/XML injection path was identified through the normal renderer. Four Python files compiled in memory; `git diff --check 915f7f6..HEAD` passed. Behavioral checks used mocked filesystem/process/network operations on Windows 11 build 26200, Python 3.13.16.

**Limitations:** The checkout has no `.venv`; available Python has neither pytest nor Ruff, so their suites/checks were not rerun. The documented `32 passed, 2 skipped` remains historical evidence. No files were modified, network used, Sandbox started, model/server/AIDO instance launched, or prohibited entry point called.

Real Windows Sandbox testing remains necessary for configuration enforcement, mapping/reparse behavior, actual CLI output and ownership, shutdown, fresh-instance isolation, guest privileges and resource limits. Section 5’s result-forgery, guest-admin, between-poll flooding and configuration-only clipboard limitations remain relevant, but omit the findings above. Its fallback description also needs correction: the implementation falls back when `wsb.exe` is absent, not when its invocation or output is incompatible.