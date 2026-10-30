# Independent re-review request L12 (30.10.2026)

You are an independent reviewer for the AIDO repository. You did not write these changes and
have no access to the author's conversation. Read-only: do not modify files, commit, use the
network, start any model, server or AIDO instance, or call paid APIs.

Context: `review-request-L11.md` (incl. addendum) and your predecessor's report
`codex-review-L11-473a5d9.md` (CHANGES_REQUESTED: 2 medium, 2 low). The fixes are in
`git diff 473a5d9 HEAD -- benchmarks/ollama/aidobench tests/test_ollama_reviewer_order_v2.py
docs/ollama/RUBRICS.md`.

1. For each L11 finding state FIXED, PARTIALLY FIXED, NOT FIXED or ACCEPTED LIMITATION with
   evidence. Design of the fix: `score_reviewer` adds a keyword-independent `structural_ok`
   (verdict, location/line tolerance and severity per required defect, no blocking findings
   outside the reference locations, approval context rule). For reviewer runs,
   `aggregate.combine_run` and `review.export` accept a keyword miss only when
   `structural_ok` holds **and** both validated blind ratings are >= 70 and differ by < 25; a
   keyword hit never suffices without them. `runner._evaluation` now uses
   `review.valid_evaluation`.
2. Check that no path lets keyword matching alone, or `structural_ok` alone, produce a
   reviewer or security-relevant success, a "geeignet" cell, a fastest-suitable entry or an
   assessment `PASS`; and that the structural gate cannot be satisfied by an answer that
   flags everything (e.g. many blocking findings) or by a wrong verdict. Check that
   truncated/pending/schema-failure cases keep `structural_ok` false/None. Check suite 1.0
   scores/passed are unchanged (only the additive key `structural_ok`).
3. Review the new code for defects; `git diff --check 473a5d9..HEAD`. Worker stage 2 and the
   Windows Sandbox pilot (`src/aido/sandbox/wsb*.py`) are out of scope.

Weighting as in the L11 addendum: further phrasings passing/failing the keyword pre-filter
are low unless they yield success without both content ratings. Name `git rev-parse HEAD`.

Report format: `VERDICT: …`, `REVIEWED_SHA: …`, `CONTEXT_COMPLETE: …`, per-finding table,
new findings with severity, file:line, scenario and fix. Approve only without open
critical/high/medium findings.
