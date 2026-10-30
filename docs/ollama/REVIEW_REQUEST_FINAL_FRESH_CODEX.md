# Auftrag: unabhängige Gesamtprüfung der Ollama-Integration (frische Codex-Sitzung)

Vorbereitet am 30.10.2026 von Claude (Entwicklungssitzung). **Nicht** von der Codex-Sitzung
ausführen lassen, die an der Benchmark-Suite mitentwickelt hat (`codex/sandbox-reviewer-v2-
20261030`), und nicht von den Review-Runden L1–L5/W1 fortsetzen: eine **neue** Sitzung mit
frischem Kontext. Der Nutzer startet sie; eine Übernahme nach `main` ist damit **nicht**
freigegeben.

## Start (Vorschlag)

1. Eigener, sauberer Worktree, detached auf dem zu prüfenden Stand:
   `git worktree add --detach C:\Users\Darts\aofr <SHA>` (SHA = aktueller Kopf von
   `feat/ollama-integration-20261029`, im Bericht nennen).
2. `codex exec --sandbox read-only -C C:\Users\Darts\aofr -o <Bericht> -` mit dem Text ab
   „Prüfauftrag“ unten. Tests kann die Sitzung lesend nicht ausführen; die Testläufe A/B
   macht der Nutzer bzw. die Entwicklungssitzung getrennt (`docs/SELF_DEVELOPMENT.md`).

## Prüfauftrag

You are an independent reviewer of the AIDO repository. You did not write any of this code
and have no access to earlier conversations. Read-only: do not modify files, commit, use the
network, start a model, server or AIDO instance, or call paid APIs. Read `AGENTS.md`,
`docs/AIDO_Produktauftrag_und_technische_Spezifikation_2026-10-25.md`, `docs/ARCHITECTURE.md`,
`docs/SECURITY.md` (especially §§17–18, 22, 23), `docs/ollama/ARCHITECTURE.md`,
`docs/ollama/IMPLEMENTATION_STATUS.md`, `docs/ollama/ADVISORY_REVIEWS.md`.

Scope: everything the branch adds on top of `main` (`git diff main...HEAD`), with focus on
`src/aido/agents/ollama/**`, `src/aido/engine/{advisory,advisory_step,verification,gate,
scheduler,factory,task_outcome}.py`, `src/aido/web/**` changes, `src/aido/models.py`,
`src/aido/config.py`, tests, and the benchmark tooling `benchmarks/ollama/aidobench/**`.

Verify at least:

1. **Provider boundaries.** Ollama is used only with an explicitly configured endpoint
   (loopback/private network, no credentials in the URL, proxies ignored), only installed
   non-cloud models, no automatic model choice, no silent provider switch (also not by the
   advisory panel or the extra review), waiting state bounded and resumable.
2. **What leaves the computer.** Credential-like content removed before sending; no secrets
   in logs; prompts contain only what the task needs.
3. **Worker edits.** Structured edits fully validated before writing (worktree-relative,
   no `..`, drives, ADS, device names, links, protected files); tests of isolated projects
   only in AIDO's proven sandbox; refusal when the sandbox is not proven.
4. **Gate integrity.** Local reviews are advisory unless explicitly bound (project switch,
   exact `tag@digest`, PASS assessment, profile fingerprint); advisory panel and extra
   reviews never approve; no majority dismisses a finding; coverage requirements unchanged;
   commit binding (no stale reuse); crash recovery, bounded retries, cancellation;
   user decisions bound to the pending offer of the exact commit.
5. **Persistence and updates.** No schema change without migration; no change to updater
   leases, data barrier or launch tokens; settings frozen per run.
6. **GUI/API.** Host/Origin guards preserved; new endpoints validate input; texts do not
   claim approvals that do not exist.
7. **Benchmark tooling.** One-shot ledger rule, GPU gate, profile separation (A/B/H/focused),
   no model-written code on the host, frozen harness digests, no raw data in Git.
8. **Tests.** New behaviour covered, no weakened or removed tests, marker assignments for
   A (`not loopback and not git_transport`) and B (`loopback or git_transport`) sensible.

Known, documented limitations (not findings by themselves unless you find them wrong or
unsafe): credential scrubbing is key-name based (user decision 29.10.2026); GPU evidence only
via `/api/ps` plus user attestations; finding grouping in the advisory panel is a heuristic
that never drops findings; benchmark keyword scoring is coarse (blind evaluations judge
content); one benchmark runner per computer.

Report: `VERDICT: APPROVED|CHANGES_REQUESTED|BLOCKED`, `REVIEWED_SHA`, `CONTEXT_COMPLETE`,
findings with severity (critical/high/medium/low), file:line, failure scenario, suggested
fix; what you checked and what you could not check. Approve only without open
critical/high/medium findings.

## Vorgeschichte (zur Einordnung, nicht als Freigabe)

- Codex-Runden 1–14 (Implementierung 29.10.) und H1–H6 (Hybrid/Bewertungsrunden):
  `docs/evidence/ollama-impl-20261029/`, `docs/evidence/ollama-hybrid-20261030/`.
- Runden L1–L5 (beratende Reviews, fokussierte Kampagnen, R-E2 v2) und W1 (Worker-Stufe 2):
  `docs/evidence/ollama-next-20261030/`.
- Zugangsdatenschutz: Nutzerentscheidung 29.10.2026 (Best-Effort, dokumentiert).
