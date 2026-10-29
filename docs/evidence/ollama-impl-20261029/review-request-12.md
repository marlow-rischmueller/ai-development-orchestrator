# Independent re-review request – Ollama integration, round 12 (29.10.2026)

You are an independent reviewer for the AIDO repository. You did not write these changes and
you have no access to the author's conversation. Read-only: do not modify files, commit, use
the network, start any model, server or AIDO instance, or call paid APIs.

## Scope

1. Verify the fixes of the open round-11 findings
   (`docs/evidence/ollama-impl-20261029/codex-review-11-2da2b3f.md`: R2-1, R9-1, R10-1, R10-3, R10-4, R11-1 … R11-3 high) in
   `2da2b3f..HEAD` (`git diff 2da2b3f HEAD`). For each state FIXED,
   PARTIALLY FIXED or NOT FIXED with evidence.
2. Review the new code in that range for new defects.
3. Overall verdict for the whole branch range `8b1fdf5..HEAD` against the requirements in
   `review-request-1.md` (same directory).

Name `git rev-parse HEAD`. Known and documented, not findings by themselves: AIDO's sandbox
verification fails with Codex CLI 0.165.0; a live campaign runs from a frozen worktree on an
older harness (its cases are audited separately); no manual confirmation path for advisory
local approvals; runner serialization covers one computer only; credential detection is a
pattern-based safeguard, not a complete secret scanner (report concrete missed common
forms, as before); review reports had only trailing whitespace removed.

## Report format

`VERDICT: APPROVED` or `VERDICT: CHANGES_REQUESTED`, `REVIEWED_SHA: <sha>`,
`CONTEXT_COMPLETE: true|false`, the per-finding table, then new findings with severity,
file:line, scenario and fix. Approve only without open critical/high/medium findings. State
what you checked and could not check.

Design (unchanged since round 7, refined now): instead of refusing prompts with
credential-like text, every credential-like value is replaced by `[ENTFERNT]` before
sending (`scrub()` in `src/aido/agents/ollama/adapter.py`). The safety property is that no
such value leaves the computer; a false positive only hides one value. Report concrete
common forms whose value would still be sent.
Refinement in this round: after a credential-named key with `=`/`:` the whole rest of the
line is replaced (plus YAML block lines, bracketed/triple-quoted and backslash
continuations); only pure `$X`/`${X}`/`%X%` references stay. Detection is by key name
(documented limitation: a secret stored under an unrelated name such as `x` is not found).
Refinement in round 9: continuation lines are followed with a small scanner (ordinary and
triple quotes with escapes, bracket depth, backslash continuations, YAML blocks and deeper
indented values, unified-diff +/- markers ignored for indentation); key names may carry
suffixes, while names of counts, limits, files, paths etc. are excluded explicitly.
Additions in round 10: metadata exclusions apply only to the suffix after the last
credential word; JWTs anywhere; Python/C# string prefixes and PowerShell here-strings;
comment-only remainders; forms without "=" (Dockerfile ENV/ARG, `--password value`,
`-Password value`, `.netrc`). Round 9 found no blocker outside credential handling.
Rounds 9-11 found no blocker outside credential handling.
