# Codex review WSB9-CODEX – record and author assessment (02.11.2026)

One review round, user approval 02.11.2026 (Codex pause lifted for exactly this round). No
fixes applied after the review; further rounds need a new approval.

| Field | Value |
|---|---|
| Request | [review-request-WSB9-CODEX.md](review-request-WSB9-CODEX.md) (sha256 `dc4a50a9…051a`) |
| Result (verbatim copy) | [codex-review-WSB9-CODEX-b84926a.md](codex-review-WSB9-CODEX-b84926a.md), sha256 `6f1f518a4945314d41b9d0fb615c35a2b16ff83788685ecc5d7b91ed0882e44f` = original in `C:\Users\Darts\Projects\AIDO-Reviews\WSB9-CODEX_20261102\` |
| Transcript (local, not in Git, 809 KB) | `…\WSB9-CODEX_20261102\codex-transcript.txt`, sha256 `63504b9f2479c8386878e460ec2ada744b674b4f5be2f9ca2b4ae0e8b4924ddd` |
| Invocation | Codex CLI 0.166.0, `codex exec -s read-only --ephemeral -C C:\Users\Darts\Projects\aw9c` (detached worktree at `b84926a`, clean before/after), prompt via stdin, 16:05–16:18 UTC, exit 0 |
| Reviewed SHA / range | `b84926a74319dd5f164ecf356822694a7fdb29ae` / `f5fb0ef..b84926a` + full current sandbox files |
| Verdict | **CHANGES_REQUESTED**, `CONTEXT_COMPLETE: true` |
| Reviewer tests | Windows, Python 3.13.16 (author's venv, in memory): 233 selected test invocations passed, 6 fake lifecycle scenarios, mutation (drive gate disabled → 16/22 drive checks fail), ruff/format/`git diff --check` clean; full suites and the harness not run |
| Transcript audit (author) | only reads, `git`, ruff, in-memory fakes; the only real drive query was `drive_facts('C:')`; no sandbox, `wsb.exe`, share, mapping or network access |

## Findings and author assessment (verified against `b84926a`, not fixed)

| ID | Codex severity | Author check | Assessment |
|---|---|---|---|
| WSB9-1/2/3 | – | – | Codex: **FIXED** (WSB9-1 for the reported bypass, WSB9-3 for the evidence gap). |
| WSB10-1 | medium | **Confirmed.** `check_chain` probes from the deepest component upward, so `lexists(…\link\child)` traverses a directory symlink before the link itself is refused (older behaviour, since WSB1/WSB8). In `b84926a` `stage_run` additionally calls `local_fixed_path` (→ `realpath`) on the tools folder **before** `check_chain` – that ordering was introduced by the WSB9 fix. | Real ordering defect: the host may contact an SMB target (possible credential exchange) before refusing. Precondition: a directory symlink on the operator-chosen pilot/tools path (needs symlink privilege; under the trust model only a trusted same-user/admin action). Outcome stays "refused". Agree to fix (top-down chain check before any resolution); severity medium accepted per review policy. |
| WSB10-2 | medium (conditional) | **Confirmed in code.** `(output_dir / "done").exists()` (two places in `_run_staged`) follows links while the untrusted guest still runs; `output_usage` only catches a link on the next poll. Older code. | The more relevant finding (untrusted guest → host-side dereference with host credentials). Whether the guest can create host-visible reparse points through the writable Sandbox mapping is **untested**. Fix: non-following marker check (`lstat`, regular file only). A live check of reparse creation in the mapping would need a new synthetic guest case and separate approval. |
| WSB10-3 | low | **Confirmed.** In the failed-list branch of `_reconcile`, suppressed stop errors are not counted and successful stops do not update `stopped_ids` (counters added in `b84926a`). | Evidence accuracy only; `verified` correctly stays false. Fix with the others. |

**Status:** no critical/high; two open medium findings → not approvable; no approval for
live execution of the 24 answers. Next step needs the user's decision (bounded correction
round WSB10-1…3 + tests, then a renewed review).
