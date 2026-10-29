# Lokale Modelle über Ollama – vorbereitete Entwicklungsphase

**Status (29.10.2026): vorbereitet, nicht implementiert.** Kein Produktcode für Ollama,
keine Modellaufrufe, keine Messergebnisse. Der Ollama-PC (RTX 3090 Ti, 24 GB) war
ausgeschaltet. Alle Angaben zu Modellen sind Planung.

## Lesereihenfolge

1. [ARCHITECTURE.md](ARCHITECTURE.md) – Einbindung in AIDOs Agentenarchitektur, Alternativen,
   Rollen, Sicherheit, Fehlerbilder.
2. [OPEN_DECISIONS.md](OPEN_DECISIONS.md) – 14 Produktentscheidungen mit Vorschlägen.
3. [IMPLEMENTATION_PLAN.md](IMPLEMENTATION_PLAN.md) – Stufen P1–P7, Abhängigkeiten,
   Akzeptanzkriterien.
4. [BENCHMARK.md](BENCHMARK.md) – Messkonzept, 20 Aufgaben, faire Performance-Messung,
   Zusammenführung, Empfehlungen.
5. [RUBRICS.md](RUBRICS.md) – blinde Bewertung durch Claude und Codex.
6. [RESULTS_FORMAT.md](RESULTS_FORMAT.md) – Dateistruktur und Formate der Rohdaten.
7. [MODELS.md](MODELS.md) – geplante Modelle und wie sie verbindlich ermittelt werden.
8. [RUNBOOK.md](RUNBOOK.md) – Ablauf am Messtag inkl. Verbindungstests.
9. [UI_CONCEPT.md](UI_CONCEPT.md) – Darstellung in der GUI.

## Kurzfassung

- **Architektur**: eigener Ollama-Adapter in AIDO (HTTP, JSON-Schema-Ausgabe), kein
  Umweg über Codex/Claude-CLIs. Reviewer und Planer nutzen den bestehenden Pfad „ohne
  Dateizugriff“ (Inline-Material, Abdeckungsnachweis). Worker zunächst über ein
  strukturiertes Edit-Protokoll (W1), das AIDO selbst pfadgeprüft anwendet; eine
  AIDO-eigene Werkzeugschleife (W2) nur bei belegtem Nutzen. Anbieterfakten stehen in der
  Fähigkeitstabelle `agents/capabilities.py` (Phase 1).
- **Sicherheit**: Endpunkt nur aus `config.yaml`, keine Cloud-Modelle, keine Shell für
  Modelle, Gate unverändert (lokale Freigaben nur nach eigener Entscheidung), Firewall am
  Ollama-PC; keine Änderung an AIDOs Sandbox.
- **Benchmark**: 20 Aufgaben (6 Worker, 8 Reviewer inkl. 2 Kontrollen, 6 Planer) in drei
  Stufen auf einem synthetischen Fixture; 3 Wiederholungen; objektive Prüfung plus zwei
  blinde Bewertungen; Einstufung je Modell × Rolle × Stufe mit Wilson-Untergrenze;
  Geschwindigkeit nur bei gleicher Eignung verglichen.
- **Werkzeug**: `benchmarks/ollama/aidobench` (nur Standardbibliothek) – `validate`,
  `prepare`, `inventory`, `run` (nur mit `--confirm-model-calls`), `score`, `blind`,
  `aggregate`; 30 Tests in `tests/test_ollama_benchmark.py` (ohne Netzwerk).

## Für die Inbetriebnahme noch benötigt

IP/Port des Ollama-PCs (D1), Firewall-Freigabe (D2), endgültige Modell-Tags (insbesondere
`qwen3.8:27b` prüfen), Ollama-Version und Servervariablen, Entscheidungen D3–D5.
