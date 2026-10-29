# Implementierungsplan Ollama-Integration

Reihenfolge nach Risiko und Nutzen. Jede Stufe auf eigenem Branch, mit Tests (Fake-Transport,
keine echten Modelle in der Suite), unabhängigem Review und den Umgebungen A/B. Echte
Modellaufrufe nur in getrennten, ausdrücklich freigegebenen Prüfungen.

```
P0 Entscheidungen D1–D5 ──► P1 Client/Konfiguration ──► P2 Katalog/Status
                                       │                      │
                                       └──► P3 Reviewer+Planer ◄┘
                                                   │
P4 Benchmark-Lauf (echte Messung) ◄────────────────┤
                                                   ▼
                                     P5 Worker W1 ──► P6 Empfehlungen/auto
                                                   └──► (P7 W2, nur nach D7)
```

## P1 – Client, Konfiguration, Fähigkeiten

- `agents/ollama/client.py` aus `benchmarks/ollama/aidobench/ollama_client.py` übernehmen
  (Endpunktprüfung, keine Proxys, Fehlerklassen, Zeiten). Abbruch über `cancel`-Event:
  Request in eigenem Thread, Verbindung schließen.
- `config.py`: Abschnitt `ollama` (ARCHITECTURE §6), Validierung (nur `http(s)://host:port`).
- `models.Harness` += `"ollama"`; `HARNESS_LABELS`, `HARNESS_EFFORTS` (= Profilnamen);
  `capabilities.HARNESSES["ollama"]`; Test `test_every_selectable_provider_is_described`
  schlägt sonst fehl (Absicht).
- Erweiterung `ErrorCategory`-Abbildung (ARCHITECTURE §5).
- **Akzeptanz**: Unit-Tests für Endpunktprüfung, Fehlerabbildung (aus/Timeout/404/500/
  abgeschnitten/ungültiges JSON), Cloud-Ablehnung, Abbruch; keine Netzwerkzugriffe in Tests.

## P2 – Katalog und Status

- `agents/ollama/catalog.py`: Modelle aus `/api/tags` + `/api/show`, Cache (z. B. 60 s),
  Cloud-Modelle ausgeschlossen, Digest/Quantisierung/Kontextlänge/Fähigkeiten.
- `ModelCatalog` um Ollama-Quelle erweitern; `doctor`/Systemstatus: Erreichbarkeit,
  Version, geladene Modelle.
- GUI: System-Seite und Katalog (UI_CONCEPT.md) – plain JS, Browser-E2E-Test ergänzen.
- **Akzeptanz**: ausgeschalteter Server → „nicht erreichbar“ ohne Absturz/Hänger (Timeout
  ≤ 5 s); Cloud-Modell nie wählbar; Fake-Server-Tests.

## P3 – Reviewer und Planer

- `OllamaReviewer.review`: `review_prompt` (Variante ohne Dateizugriff, Phase-1-Fix),
  `format=REVIEW_SCHEMA`, Ergebnis parsen wie Codex (`context_statement`,
  `requested_checks`), Usage/Zeiten in `usage`.
- `OllamaPlanner.plan`: `plan_prompt` mit `overview`, `format=PLAN_SCHEMA`.
- `factory`: Einträge. **Kontext unabhängig von der Isolation**: `needs_inline_material()`
  liefert heute nur bei `isolation="sandbox"` True, weil Claude/Codex ohne Sandbox selbst
  lesen. Ein Ollama-Modell liest nie selbst. Daher neue Fähigkeit `reads_files` (für Ollama
  False) und `needs_inline_material()` = „Sandbox und liest nicht bei Isolation“ **oder**
  „liest nie“; der Reviewer-Prompt wählt dann in beiden Isolationsstufen die Variante ohne
  Dateizugriff, der Planer bekommt immer `overview`. Akzeptanztests für beide
  Isolationsstufen (Reviewer-Material inline, Planer-Übersicht vorhanden, kein „You may
  read files“).
- Gate: `ACCEPTED_REVIEWERS` nur nach D3; sonst Ollama-Review als „zusätzlich“ markiert.
- Optional (Messung entscheidet): Zeilennummern auch bei vollständigen Dateien
  (`numbered_files` im Benchmark vergleichen).
- **Akzeptanz**: Mock-/Fake-Ende-zu-Ende-Lauf mit Ollama-Reviewer (Fake-Transport) durch
  den Scheduler: Test → Review → Gate; unvollständiger Kontext wird nicht freigegeben;
  abgeschnittene Antwort → technische Wiederholung; Regressionstests der Phase-1-Härtung.

## P4 – Erste echte Messung (Runbook)

- [RUNBOOK.md](RUNBOOK.md) Schritte 0–5; Ergebnisse und Rohdaten committen; Bewertungen
  Claude/Codex blind.
- **Akzeptanz**: vollständige Rohdaten je Lauf, Zusammenfassung mit Basis, keine
  erfundenen Werte; Liste der Auffälligkeiten (Auslagerung, Abbrüche).

## P5 – Worker W1 (Edit-Protokoll)

- `agents/ollama/edits.py` aus `aidobench/protocol.py`; Anwendung im Task-Worktree; danach
  normaler Commit/Test/Review-Ablauf (`_commit_worker_result` unverändert).
- Kontextauswahl (D13) mit Budget, analog `review_context`.
- Korrekturrunden: Befunde + Testausgabe im nächsten Prompt (kein Sitzungs-Resume).
- Sicherheit: Pfadprüfung, keine Git-/Konfig-/versteckten Dateien, Größenlimits, keine
  Shell; Rückfrage über `question` → `AIDO-QUESTION`-Pfad.
- **Akzeptanz**: Edit-Protokoll-Tests (Ausbruchsversuche abgelehnt, als unsicher markiert),
  Fake-Lauf mit Korrekturrunde, isoliertes Projekt erlaubt (Fähigkeit `isolated_worker`),
  Tests weiter in der Sandbox.

## P6 – Empfehlungen und `auto`

- Benchmark-Zusammenfassung importieren (Datei → Anzeige; optional Tabelle, Migration v6).
- Anzeige im Katalog/Einstellungen; Gültigkeit an Digest/Profil/Version gebunden.
- `routing`: für Ollama `auto` nur unter „geeigneten“ Modellen (D11).
- **Akzeptanz**: manuelle Wahl jederzeit möglich; veraltete Bewertung sichtbar; kein
  Anbieterwechsel; Tests für alle Zustände.

## P7 – Werkzeugschleife W2 (optional)

Nur nach D7. Werkzeuge ausschließlich AIDO-implementiert, lesend + `apply_edit`, optional
`run_tests` über AIDOs Sandbox mit Aufrufbegrenzung; Schleifen-, Zeit- und Kontextlimits;
nur Modelle mit `tools` und bestandener Benchmark-Stufe.

## Querschnitt

- Dokumentation: ARCHITECTURE/SECURITY/README je Stufe aktualisieren.
- Sicherheitsreview je Stufe (Codex, unabhängig), Schwerpunkte: Pfade, Endpunkt,
  Cloud-Ausschluss, Gate.
- Keine Änderung am Sandbox-Profil oder an Windows-Sicherheitseinstellungen.

## Abschließende Akzeptanzkriterien der Integration

1. Für jede Rolle ist Ollama wählbar; Claude/Codex verhalten sich unverändert (Suite grün).
2. Nur lokal installierte Nicht-Cloud-Modelle sind wählbar; manuelle Wahl immer möglich.
3. Ausgeschalteter Server, Zeitüberschreitung, Abbruch, abgeschnittene/ungültige Antwort
   führen zu begrenzten Wiederholungen bzw. klaren Meldungen, nie zu Freigaben.
4. Kein Modellvorschlag wird ausgeführt; Änderungen nur pfadgeprüft durch AIDO; Tests nur
   allowlisted in der Sandbox.
5. Gate-Regeln unverändert; Ollama-Freigaben nur nach D3.
6. Empfehlungen zeigen Basis und Gültigkeit; keine erfundenen Werte.
7. Benchmark reproduzierbar (Suite-Digest), Rohdaten vollständig und unverändert.
