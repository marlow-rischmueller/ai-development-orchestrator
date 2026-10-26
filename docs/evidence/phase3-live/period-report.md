# AIDO-Bericht: Live-Demo

Zeitraum 26.10. 01:25 – 26.10. 03:25 · 1 Run(s)

**Stand:** Alle Aufgaben erledigt.

## Erledigt

### T1: Subtraktion ergänzen
- Commit `9c08b2beb293` · Tests: python-unittest: passed (2 tests, OK), py-compile: passed · Review: Codex · Korrekturrunden: 0
- Änderung: Ich habe `subtrahiere(a: int, b: int) -> int` in `rechner.py` ergänzt. Die Funktion gibt `a - b` zurück.

In `test_rechner.py` gibt es dafür einen neuen Test, `test_subtrahiere`. Er prüft `subtrahiere(5, 3) == 2` und `subtrahiere(0, 4) == -4`.

`aido sandbox-test` lief durch: beide Tests, der neue und der bestehende `test_addiere`, sind grün.
- Dateien: `rechner.py`, `test_rechner.py`

## Unterbrechungen, Limits und Probleme

- keine

## Git und GitHub

- aido/integration/20261026-022409-278b: 1 geprüfte(r) Commit(s) bereit zur Übernahme in main

## Kontingent (wie von den CLIs gemeldet)

- Claude: 5-Stunden-Fenster 75 %, Wochenfenster 54 % (Stand 26.10. 03:24)
- Codex: 5-Stunden-Fenster 46 %, Wochenfenster 21 % (Stand 26.10. 03:24)

## Effizienz

- Abgeschlossen: 1 von 1 (100 %), blockiert: 0
- Ohne Korrektur freigegeben: 100 %; Korrekturrunden gesamt: 0; technische Wiederholungen: 0
- Zeit je abgeschlossener Aufgabe (Median): 0,9 min; Agentenlaufzeit gesamt: 0,9 min
- Agentenaufrufe: 2 (worker: 1, reviewer: 1), je abgeschlossener Aufgabe: 2,0; doppelte Reviews desselben Commits: 0
- Tokens (laut CLI): Eingabe 47.509, davon Cache 74 %; Ausgabe 1.463; je abgeschlossener Aufgabe 48.972
- Limit-Pausen: 0 (davon vorsorglich 0)
- Grundlage: 1 bearbeitete, 1 abgeschlossene Aufgabe(n). Tokenzahlen von 2 von 2 Aufrufen gemeldet; Eingabe enthält wiederverwendeten Kontext (Cache), der separat ausgewiesen ist.

## Offen und nächste Schritte

- Geprüfte Änderungen aus aido/integration/20261026-022409-278b übernehmen.

---
Erstellt von AIDO aus den eigenen Aufzeichnungen (ohne KI-Aufruf). Enthält keine Protokolle; bekannte Geheimnis-Muster und persönliche Pfade sind entfernt. Vor dem Weitergeben kurz prüfen – frei formulierte Texte können Unerwartetes enthalten.
