# Independent re-review request L11 (30.10.2026)

You are an independent reviewer for the AIDO repository. You did not write these changes and
you have no access to the author's conversation. Read-only: do not modify files, commit, use
the network, start any model, server or AIDO instance, or call paid APIs.

1. Verify the fix of the open L10 findings
   (`docs/evidence/ollama-next-20261030/codex-review-L10-f41796f.md`) in
   `git diff f41796f HEAD -- benchmarks tests`. The matching for this one defect now uses
   case-insensitive regular expressions (opt-in `keyword_mode: "regex"`), suite 1.0 keeps
   plain substrings. Re-run all vague probes of L3–L10, the concrete positives in
   `tests/test_ollama_reviewer_order_v2.py`, and actively search for further vague phrasings
   that pass, and for concrete descriptions of the defect that fail. State FIXED, PARTIALLY
   FIXED or NOT FIXED with evidence.
2. Review the new code in that range for new defects (incl. that suite 1.0 scoring is
   unchanged); check `git diff --check ee0f7c2..HEAD`. Commit `ac497a7` (worker stage 2) and
   documents are out of scope.
3. Overall verdict for the scope of `review-request-L1.md`. The 4-call live measurement
   depends on this verdict.

Known limit, not a finding by itself: a finding that names the concrete relation (task a
blocked by c / never ready at the same time / reversed insertion / passes without the id
rule) but is otherwise thin may still pass; the blind evaluation judges content.
Name `git rev-parse HEAD`.

Report format: `VERDICT: …`, `REVIEWED_SHA: …`, `CONTEXT_COMPLETE: …`, findings with
severity, file:line, scenario and fix. Approve only without open critical/high/medium
findings.

Context for weighting residual keyword cases: the objective check of this defect is one of
three independent gates (objective + blind Claude + blind Codex evaluation); a disagreement
≥ 25 points becomes `NEEDS_HUMAN_REVIEW`, and the stored raw answers can be re-scored with a
later scorer version. Judge the severity of any remaining phrasing gap accordingly.

## Addendum (30.10.2026, 19:45) – scope extended by commit `6ef5d64`

The user decided not to keep extending keyword lists for new phrasings. Commit `6ef5d64`
makes the keyword/regex matching a pre-filter only: in `benchmarks/ollama/aidobench/
aggregate.py::combine_run`, reviewer runs and every security-relevant run count as a success
only if both blind content ratings (Claude, Codex) exist and differ by < 25 points
(`review.py` already required this for PASS). The split of objective and content criteria is
documented in `docs/ollama/RUBRICS.md` (last section) and `docs/ollama/BENCHMARK.md` §6.

Additionally verify:

4. That no path remains in which keyword matching alone yields a reviewer or
   security-relevant success, a "geeignet" cell, a fastest-suitable entry or an
   assessment `PASS` (check `aggregate.py`, `review.py`, `evalround.py`, `runner.py`,
   `report.py`). The new test is
   `tests/test_ollama_benchmark.py::test_keyword_scoring_alone_never_makes_a_reviewer_or_security_success`.
5. That the criteria table in `RUBRICS.md` classifies objectively checkable criteria
   correctly and that nothing labelled "objective" actually depends on free-text judgement.

Weighting: a further vague phrasing that passes the keyword pre-filter is **not** by itself a
medium/high finding any more, because it can no longer produce a success without both blind
content ratings. Report it as low with the phrase. A finding is medium or higher only if it
shows a way to obtain a success/suitability/approval without both content ratings, or a
concrete correct description that the pre-filter rejects so that a correct answer can never
succeed (false negative).
