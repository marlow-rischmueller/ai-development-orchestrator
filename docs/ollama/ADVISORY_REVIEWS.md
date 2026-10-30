# Mehrere beratende lokale Reviews (Stand 30.10.2026)

Umsetzung: `src/aido/engine/advisory.py` (Zusammenführung, reine Funktionen),
`src/aido/engine/advisory_step.py` (Ablauf im Review-Schritt, Halt, Zusatzprüfung, API-Sicht),
GUI `src/aido/web/static/js/advisory.js`, Einstellungen in `settings.js`.
Tests: `tests/test_advisory_reviews.py`, `tests/test_advisory_api.py`.

## Grundsatz

Lokale Zusatzprüfungen sind **beratend**. Sie geben nie etwas frei und ändern das
verbindliche Gate nicht: `aido.engine.gate` wertet nur die Rolle `reviewer`; alle
Evidenzanzeigen (Checkpoints, PR-Text, Übergabe) filtern beratende Rollen heraus
(`binding_reviews`). Tests, Pflichtprüfungen und das reguläre Review bleiben verbindlich.

## Ablauf je Commit

1. Nach bestandenen Tests prüft jeder eingetragene lokale Prüfer (`advisory-1` … `advisory-4`)
   denselben Commit – **nacheinander** (eine GPU), je Aufruf ein Tick, jeweils mit eigenem
   frischem Kontext und eigenem Checkout. Kein Prüfer sieht die anderen beratenden Reviews
   dieses Commits; das verbindliche Review sieht sie ebenfalls nicht.
2. Danach folgt das reguläre (verbindliche) Review wie bisher.
3. AIDO führt die beratenden Befunde zusammen (deterministische Heuristik über Datei, Zeile
   und Titel): gleiche Befunde werden gruppiert, die schwerste Einstufung zählt, jede
   Gruppierung ist mit den Einzelvarianten sichtbar. Nichts wird verworfen.
4. Gibt das Gate frei, obwohl beratende Prüfer **schwerwiegende** Einwände (`critical`/`high`)
   melden, gilt das als erheblicher Widerspruch:
   - `advisory_escalation = "ask"` (Standard): Der Lauf hält an (`needs_user`), die Aufgabe
     bleibt im Review. In der Aufgabenansicht wählt der Nutzer „Von Claude prüfen lassen“,
     „Von Codex prüfen lassen“ oder „Ohne Zusatzprüfung fortsetzen“.
   - `"claude-code"`/`"codex-cli"`: ausdrückliche, gespeicherte Freigabe – AIDO ruft diesen
     Anbieter automatisch für eine Zusatzprüfung auf.
   - `"off"`: nur anzeigen.
5. Die Zusatzprüfung (Rolle `advisory-escalation`) bekommt die unbestätigten Befunde zum
   Prüfen. Bestätigt sie Einwände → Korrekturrunde (zählt gegen die Korrekturgrenze).
   Gibt sie **mit vollständigem Kontext** frei → die reguläre Freigabe gilt. Gibt sie ohne
   vollständigen Kontext frei, scheitert sie oder ist die Änderung zu groß → erneute
   Nutzerentscheidung. Vorher gilt die Nutzungsvorsorge des Anbieters (Warten, nie Wechsel).

## Regeln für Ergebnisse

| Situation | Verhalten |
|---|---|
| Beide Modelle melden denselben Fehler | ein zusammengeführter Befund, „von 2 von 2 Prüfern“ |
| Nur ein Modell meldet einen Fehler | bleibt offen („nur von Prüfer 1 gemeldet; keine Mehrheitsentscheidung“) |
| Sicherheitsrelevanter Befund (Stichwortprüfung) | gekennzeichnet, bleibt offen, eigener Hinweis |
| Beide geben frei | „alle beratenden Prüfer ohne Einwand“ – beratend, keine Freigabe |
| Prüfer fehlgeschlagen/unvollständiger Kontext | „unvollständig“, nie als Freigabe gezählt |
| Dasselbe Modell mehrfach | erlaubt, getrennte Kontexte; Unabhängigkeit wird über den Digest gezählt: „keine unabhängige Bestätigung“ |

## Bindung, Wiederaufnahme, Fehler

- Jeder Datensatz ist an Commit, Lauf, Einstellungsversion und Platzmodell gebunden; ein
  neuer Commit bekommt ein neues Panel, ältere erscheinen als „ältere Stände“.
- Aufrufe sind idempotent verschlüsselt (Aufgabe, Versuch, Platz, Commit, Lauf). Ein nach
  Absturz als „läuft“ hinterlassener Aufruf wird als unterbrochen markiert; ein Platz wird
  höchstens einmal wiederholt, insgesamt höchstens vier Aufrufe je Platz und Commit; ein
  beendeter Aufruf ohne gespeichertes Ergebnis zählt als Fehlversuch.
- Server nicht erreichbar, Modell fehlt, Antwort unbrauchbar: Platz „fehlgeschlagen“, die
  Aufgabe läuft weiter – **kein** Warten und **kein** stiller Anbieterwechsel. Stoppt der
  Nutzer den Lauf, zählt das nicht als Fehlschlag.
- Entscheidungen werden nur für das offene Angebot genau dieses Commits angenommen
  (`POST /api/tasks/{id}/advisory-decision` mit `sha`, sonst 409).

## Einstellungen (je Projekt, beim Laufstart eingefroren)

| Einstellung | Bedeutung |
|---|---|
| `advisory_review_models` | bis zu 4 Ollama-Tags, z. B. `gemma4:31b-it-q4_K_M`, `qwen3.8:27b`; leer = aus; kein `auto` |
| `advisory_review_effort` | Ollama-Profil der Prüfer (Standard `standard`) |
| `advisory_escalation` | `ask` (Standard), `off`, `claude-code`, `codex-cli` |

Empfohlene Erstkonfiguration laut Benchmark: `gemma4:31b-it-q4_K_M` und `qwen3.8:27b`
(einzige Modelle mit ≥ 4/6 strengen Reviewer-Erfolgen; Einzelmessungen, nicht „geeignet“).

## Grenzen

- Die Gruppierung ist eine Heuristik; im Zweifel stehen Befunde getrennt (nie verschluckt).
- Die Sicherheitskennzeichnung ist eine Stichwortprüfung, kein Nachweis.
- Ein Panel verlängert jeden Review-Schritt um die lokalen Aufrufe (Modellwechsel auf der GPU).
- Bei `ask` hält ein Lauf an, bis der Nutzer entscheidet.
