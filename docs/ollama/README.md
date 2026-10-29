# Lokale Modelle über Ollama

**Status (29.10.2026): implementiert auf `feat/ollama-integration-20261029`, mit Fake-Servern
getestet; Live-Benchmark läuft.** Aktueller Stand, Nachweise und offene Punkte:
[IMPLEMENTATION_STATUS.md](IMPLEMENTATION_STATUS.md); Live-Übersicht:
[LIVE_BENCHMARK_STATUS.md](LIVE_BENCHMARK_STATUS.md).

## Lesereihenfolge

1. [IMPLEMENTATION_STATUS.md](IMPLEMENTATION_STATUS.md) – Branch, Commits, Tests, Reviews, Live-Stand.
2. [RUNBOOK.md](RUNBOOK.md) – Netzwerk, Konfiguration, Benchmark starten/stoppen/fortsetzen,
   GPU-Nachweis, Bewertung, Übernahme in AIDO.
3. [BENCHMARK_PROTOCOL.md](BENCHMARK_PROTOCOL.md) – vorregistrierte Regeln 2.0 (Einmal-Regel,
   Profile A/B, GPU-Gate, adaptive Stufen). Ersetzt die Wiederholungs-/Wilson-Teile von
   [BENCHMARK.md](BENCHMARK.md).
4. [ARCHITECTURE.md](ARCHITECTURE.md) – Entwurf aus der Vorbereitung; umgesetzt wie dort
   Variante A (eigener Adapter), Abweichungen siehe unten.
5. [RUBRICS.md](RUBRICS.md), [RESULTS_FORMAT.md](RESULTS_FORMAT.md) (Vorbereitungsformat;
   Kampagnenformat im Protokoll §6), [MODELS.md](MODELS.md), [UI_CONCEPT.md](UI_CONCEPT.md).
6. [REVIEW_HANDOFF_CLAUDE.md](REVIEW_HANDOFF_CLAUDE.md), [REVIEW_HANDOFF_CODEX.md](REVIEW_HANDOFF_CODEX.md).
7. [OPEN_DECISIONS.md](OPEN_DECISIONS.md) – wie die Vorschläge entschieden wurden.

## Umsetzung in Kürze

- `src/aido/agents/ollama/`: `client.py` (HTTP, Abbruch, Fehlerklassen), `adapter.py`
  (Planer, Reviewer, Worker W1), `edits.py` (zweiphasig geprüftes Edit-Protokoll),
  `assessments.py` (importierte Eignung), `status.py` (Server/Inventar für GUI/Katalog).
- Fähigkeitstabelle: `ollama` liest keine Dateien (Material immer im Prompt), führt nichts
  aus, darf Worker isolierter Projekte sein (AIDO schreibt, Tests in AIDOs Sandbox).
- Gate: lokale Reviews beratend; bindend nur mit Projektschalter, exakter Modellversion und
  vollständigem PASS-Nachweis. Warten auf den Server: Run-Zustand `waiting_provider`.
- Abweichungen vom Entwurf: keine Automatik (`auto`) für Ollama-Modelle; Profile
  `standard`/`long`/`reasoning` statt nur zwei; Benchmark ohne Wiederholungen (Protokoll 2.0).
