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
