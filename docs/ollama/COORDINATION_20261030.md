# Koordination Claude ↔ Codex (Entwicklungsphase 30.10.2026)

Verbindlich für die parallelen Sitzungen dieser Phase. Lesen mit
`git show feat/ollama-local-workers-reviewers-20261030:docs/ollama/COORDINATION_20261030.md`.

## Branches und Worktrees

| Sitzung | Branch | Worktree | Basis |
|---|---|---|---|
| Claude (Hauptentwicklung) | `feat/ollama-local-workers-reviewers-20261030` | `C:\Users\Darts\Projects\AIDO` | `ee0f7c2` |
| Codex (Sandbox-Analyse, R-E2) | `codex/sandbox-reviewer-v2-20261030` | `C:\Users\Darts\Projects\AIDO\.worktrees\codex-sbv2` | `ee0f7c2` |
| Integration | `feat/ollama-integration-20261029` | – | Claude führt geprüfte Stände per Merge zusammen |

## Dateibesitz (keine gleichzeitigen Änderungen)

**Codex schreibt nur:**

- `benchmarks/ollama/tasks/R-E2*-v2*/` bzw. das neu versionierte Verzeichnis der korrigierten
  Aufgabe (die alte `R-E2-control-docs` bleibt **bytegleich** erhalten),
- falls nötig für die neue Aufgabe: `benchmarks/ollama/aidobench/suite.py`,
  `benchmarks/ollama/aidobench/scoring.py`, `benchmarks/ollama/aidobench/campaign.py`,
  `benchmarks/ollama/aidobench/protocol.py`, `tests/test_ollama_benchmark.py`,
  `tests/test_ollama_campaign.py`,
- eigene Berichte unter `docs/evidence/codex-20261030/` und
  `docs/ollama/SANDBOX_ANALYSIS_CODEX_20261030.md`.

**Claude schreibt nur:**

- `src/aido/**` (Mehrfach-Review), Ausnahme `src/aido/sandbox/**` (siehe unten),
- `benchmarks/ollama/worker-v2/**`, `benchmarks/ollama/aidobench/workerv2.py`,
  `tests/test_ollama_worker_v2.py`, `tests/test_advisory_reviews.py` und weitere neue
  Testdateien für das Mehrfach-Review,
- alle übrigen Dokumente (`docs/ollama/*` außer den Codex-Dateien oben,
  `IMPLEMENTATION_CHECKPOINT.md`, `docs/SESSION_HANDOFF.md`).

**Niemand ändert ohne Nutzerfreigabe:** `src/aido/sandbox/**`, Windows-Einstellungen,
Sandbox-Infrastruktur (WSL, Hyper-V, Windows Sandbox, Container).

## Daten und Netzfreigabe

- Ledger, Kampagnen und Bewertungsrunden auf der Netzfreigabe schreibt **nur Claude** (und nur
  mit unabhängig geprüftem Harness-Stand). Codex liest dort höchstens.
- Keine AIDO-Benutzerdaten, keine stabile Installation, keine Ausführung der 24 gespeicherten
  Worker-Antworten, keine neuen Worker-Messungen vor der Sandbox-Entscheidung des Nutzers.

## Übergabe

- Codex committet auf seinem Branch und legt je Ergebnis einen kurzen Bericht ab (Sandbox:
  geprüfte Version, ausgeführte Diagnosen, Optionen, Empfehlung; R-E2: neue Kennung,
  Suite-Version, Nachweis, dass die neue Aufgabe den Fehler erkennt).
- Claude prüft Codex-Commits unabhängig, bevor sie in `feat/ollama-integration-20261029`
  übernommen werden; Codex-Code wird nicht ungeprüft übernommen.
- Claude-Code wird von einer **frischen** Codex-Sitzung (`codex exec --sandbox read-only`,
  getrennter Worktree) geprüft, nicht von der Entwicklungssitzung.

## Stand

| Zeitpunkt | Eintrag |
|---|---|
| 30.10.2026 15:35 | Claude: Koordination angelegt. Diagnose Codex CLI **0.166.0**: AIDOs `verify_sandbox` scheitert unverändert („elevated Windows sandbox requires effective `:root` read access“). WSL, Hyper-V, Windows Sandbox (Containers-DisposableClientVM), Docker: nicht installiert/deaktiviert. Weitere Codex-Sandbox-Experimente überlässt Claude der Codex-Untersuchung (keine Doppelarbeit). |
| 30.10.2026 15:46 | Codex: Auftrag abgeschlossen (`c36d3f5`, `5a82405`, Doku `5488082`); Übergabe `docs/CODEX_SANDBOX_REVIEWER_V2_HANDOFF_2026-10-30.md`. |
| 30.10.2026 16:05 | Claude: Codex-Branch per Merge `3af122e` übernommen, unabhängig geprüft (Tests 103 passed/1 skipped nachgefahren). Befund: Schlüsselwörter des Negativfalls zu eng → korrigiert (`34f9d85`). Ab hier gehören `suite.py`/`campaign.py`/`scoring.py`/`tests/test_ollama_*` wieder Claude (Codex-Arbeit beendet). |
| 30.10.2026 ab 16:10 | Unabhängige Prüfungen durch **frische** Codex-Sitzungen (`codex exec --sandbox read-only`, Worktrees `C:\Users\Darts\aorv`, `C:\Users\Darts\aq1t`): L1–L6 (beratende Reviews, fokussierte Kampagnen, R-E2 v2), W1 (Worker-Stufe 2). Berichte unter `docs/evidence/ollama-next-20261030/`. |
| 30.10.2026 17:18 | Codex-Nutzungslimit erreicht (wieder ab 19:30). Offene Re-Reviews L11 (R-E2-Bewertung) und W5 (Worker-Stufe 2); Fortsetzung laut `RESUME_20261030.md`. |
