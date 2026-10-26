# Projektübergabe: demo

Erstellt 26.10. 03:25 von AIDO. Diese Datei fasst den Stand so zusammen, dass eine neue Claude-/Codex-Sitzung oder ein neuer Chat ohne das ganze Repository und ohne Rohprotokolle weiterarbeiten kann.

## Was die Übergabe kann – und was nicht

- Enthalten: Anforderungen/Pläne, Aufgaben mit Abhängigkeiten und Status, Test- und Reviewnachweise je Commit, Git-Stand, relevante Einstellungen, offene Entscheidungen.
- Nicht enthalten: Quellcode, Protokolle, Prompts. Bekannte Geheimnis-Muster und persönliche Pfade werden entfernt; frei formulierte Aufgabentexte bitte vor dem Weitergeben prüfen. Den Code liefert das Git-Repository (Branches und Commits unten).
- Übernahme in ein anderes AIDO: den JSON-Teil unter „Planen & Importieren“ als JSON importieren – nur neue Aufgaben werden angelegt, nichts wird überschrieben. Nachweise werden nicht übernommen; jede Aufgabe wird dort neu getestet und geprüft.

## Einstellungen

- agent_mode: real
- test_command_id: python-unittest
- extra_check_ids: ['py-compile']
- review_check_ids: ['py-compile']
- isolation: sandbox
- review_profile: single-review
- max_correction_rounds: 2
- worker_harness: claude-code
- worker_model: sonnet
- worker_effort: medium
- reviewer_harness: codex-cli
- reviewer_model: gpt-6.1-sol
- reviewer_effort: high
- planner_harness: claude-code
- planner_model: sonnet
- merge_mode: integration
- github_auto_push: False
- github_auto_pr: False
- github_auto_merge: False
- claude_pause_percent: 90
- codex_pause_percent: 90

## Anforderungen und Pläne

Keine Pläne gespeichert.

## Aufgaben

### T1: Subtraktion ergänzen – completed
- Abhängig von: –; Priorität 100; Korrekturrunden 0
- Hinweis: integriert als 9c08b2beb2937eee097c4d14e9637c5de1d6444f
- Beschreibung: Ergänze in `rechner.py` die Funktion `subtrahiere(a: int, b: int) -> int`.
- Akzeptanzkriterien: - `subtrahiere(5, 3)` liefert `2`
- `subtrahiere(0, 4)` liefert `-4`
- Unit-Test in `test_rechner.py` deckt beide Fälle ab
- Nachweis für `9c08b2beb293`: Tests python-unittest: passed, py-compile: passed; Review codex-cli approved (0 Befund(e))

## Git-Stand

- Run 20261026-022409-278b (completed): `aido/integration/20261026-022409-278b` @ `9c08b2beb293` auf Basis `main` – 1 geprüfte(r) Commit(s) bereit zur Übernahme in main

## Offene Entscheidungen

- Geprüfte Änderungen in main übernehmen?: 1 geprüfte(r) Commit(s) bereit zur Übernahme in main (Aufgaben: T1).

## Effizienz bisher

- Abgeschlossen: 1 von 1 (100 %), blockiert: 0
- Ohne Korrektur freigegeben: 100 %; Korrekturrunden gesamt: 0; technische Wiederholungen: 0
- Zeit je abgeschlossener Aufgabe (Median): 0,9 min; Agentenlaufzeit gesamt: 0,9 min
- Agentenaufrufe: 2 (worker: 1, reviewer: 1), je abgeschlossener Aufgabe: 2,0; doppelte Reviews desselben Commits: 0
- Tokens (laut CLI): Eingabe 47.509, davon Cache 74 %; Ausgabe 1.463; je abgeschlossener Aufgabe 48.972
- Limit-Pausen: 0 (davon vorsorglich 0)
- Grundlage: 1 bearbeitete, 1 abgeschlossene Aufgabe(n). Tokenzahlen von 2 von 2 Aufrufen gemeldet; Eingabe enthält wiederverwendeten Kontext (Cache), der separat ausgewiesen ist.

## Offene Aufgaben im AIDO-Importformat (JSON)

```json
{
  "tasks": []
}
```
