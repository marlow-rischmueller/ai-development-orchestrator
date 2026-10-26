# Ausbauphase 5 – Stand und Nachweise (26.10.2026, abends)

Branch `feat/phase5-routing-updater` (von `feat/phase4-github-selfdev` @ `4cc49d1`). `main` unverändert.

## Featurestatus

| # | Feature | Umgesetzt | Echt getestet | Unabhängiges Review (Codex gpt-6.1-sol, high) |
|---|---|---|---|---|
| 1 | Projektregeln für Agenten (GUI, je Rolle, eingefroren je Run/Plan, Konflikthinweise) | ja | Kanarien-Test live: Codex lud `AGENTS.md` (Antwort BANANA) → behoben mit `project_doc_max_bytes=0` (Antwort OK); Claude-Befehlszeile von AIDO ignoriert `CLAUDE.md` (Positivkontrolle sah es) | R1 → R2 → R3 **APPROVED** |
| 2 | Vollständige Reviews großer Dateien/Diffs (Pflicht-Diffs, Ausschnitte mit Kontext, Abdeckung, Nachladen, Gate) | ja | Unit-/Engine-Tests; im Selbstentwicklungslauf aktiv | R1 → R2 → R3 **APPROVED** |
| 3 | Anbietergebundene Modell-/Effort-Automatik mit Lernen | ja | Echt: Planer/Worker/Reviewer automatisch gewählt (gpt-6.1-sol/high, sonnet/high); Lernregeln nur simuliert (zu wenige echte Ergebnisse) | R4 → R5 → R6 **APPROVED** |
| 4 | KI-Planer in „Planen & Importieren“ (Anbieter + Modell/Effort auto/manuell) | ja | Echt: Codex-Planer erzeugte aus einer Anforderung eine passende S-Aufgabe | in R4–R6 enthalten |
| 5 | Testzuverlässigkeit | Watchdog je Test (300 s, Stack-Dump), Fehler-/Hänger-Protokoll `.pytest-failures.log` | Umgebung B 10/10 grün (185 Tests); sporadischer Fehler nicht reproduziert – Ursache weiter unbekannt | – |
| 6 | AIDO entwickelt AIDO | stabile Installation (`aido install-stable`, eigene venv, eigener Datenordner), Testbefehle mit `{aido_python}` | **Echter Lauf über die GUI erfolgreich** (s. u.) | – |
| 7 | Update per Knopfdruck aus Git + Rückkehr | ja (Launcher, Vertrauensregeln, Release-Gates, Sicherung, Auto-Rollback) | **Echt über die GUI**: v0.5.0→v0.5.1 (mit Migration), defekte v0.5.2 (migriert, startet nicht) → automatisch zurück inkl. Daten, manuelles Zurück über Schemagrenze mit Bestätigung | R7 → R8 → R9: **nicht freigegeben** (Rest siehe „Offen“) |

## Echter Selbstentwicklungslauf

Stabile AIDO (`C:\Users\Darts\AIDO-stable`, Daten `C:\Users\Darts\AIDO-stable-home`, Port 8780,
unveröffentlichter Stand `dev-8e9fd38017`) mit Projekt `C:\Users\Darts\Projects\AIDO`:

1. Lauf 1 (Basis `db93617`): Worker umgesetzt, aber AIDOs Gates fanden **zwei Regressionen in meinem
   Branch** (`test_serve`-Fake passte nicht zur neuen `run_server`-Signatur; `ruff` prüfte das
   Nachweis-Skript unter `docs/`) plus einen Formatfehler des Workers. Korrekturrunde 1 behob nur
   den eigenen Fehler (richtig, Rest war außerhalb der Aufgabe). Lauf gestoppt, Basis repariert (`a50c0d2`).
2. Lauf 2 (Basis `a50c0d2`): Worker (sonnet/high, automatisch) → Tests in der Sandbox (Umgebung A)
   + ruff + format bestanden → Codex-Review (gpt-6.1-sol/high, automatisch) **APPROVED, 0 Befunde**
   → Gate → `aido/integration/20261026-183155-33b2` = `807fa8b`. Kein Merge in meinen Branch oder main.
   Umgebung B auf diesem Stand ist **noch nicht** gelaufen (Pflicht vor Übernahme).

Screenshots/Log: `selfdev/`. Updater-Nachweise: `updater/`. Review-Berichte: `reviews/`.

## Tests

Host, Umgebung A: 429 passed, 28 skipped (vor den letzten Updater-Korrekturen); Updater-Tests 14
passed; ruff/format sauber. Vollständige Suite inkl. Umgebung B auf dem Endstand: **nicht mehr
gelaufen** (Nutzungslimit).

## Offen (ehrlich)

- **Abschließendes Codex-Gesamtreview nicht durchgeführt** (Nutzungslimit) – nicht als bestanden werten.
- Updater nach 2 Korrekturrunden nicht freigegeben: Rennfenster Plan-Start vs. Wartungssperre,
  `cancel_switch` bei vollem Datenträger, `AIDO_HOST/PORT`-Umgebungsvariablen vs. wiederhergestellte
  Konfiguration, laufender Launcher lädt neue Launcher-Datei erst beim nächsten Start. Die letzte
  Sicherheitsänderung (`2d674c0`, kein PID-Kill) ist ungeprüft.
- Umgebung B auf `aido/integration/20261026-183155-33b2` ausführen, dann über Übernahme entscheiden.
- Risiko-Heuristik der Modellwahl hat die Selbstentwicklungsaufgabe fälschlich als „sensibel“ eingestuft (Stichwortliste).
- Release-Tags für AIDO existieren noch nicht; Freigabe (`aido release-gates --tag`) ist Ihre Entscheidung.
