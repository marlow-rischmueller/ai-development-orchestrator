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

## Abschließendes Gesamtreview (Codex gpt-6.1-sol, high)

| Durchgang | Stand | Ergebnis |
|---|---|---|
| Gesamtreview | `177c02f` | CHANGES_REQUESTED: 8 major, 1 minor (keine nachgewiesene Regression früheren Verhaltens) |
| Nachprüfung 1 | `ec06925` | 4 behoben, 5 teilweise, 3 neue major (Fehlerpfade im Updater, Plan-Wiederaufnahme) |
| Nachprüfung 2 | `8c98ef2` | NEU-1/NEU-2/Launcher-Hinweis/Watchdog behoben; offen siehe unten |

Beide Korrekturrunden sind ausgeschöpft; das Gesamtreview ist damit **nicht freigegeben**.
Behoben u. a.: Server-Sperre statt PID-Kill, keine Wiederherstellung unter laufendem Server,
kein Serverstart nach nicht protokollierter Wiederherstellung, gemeinsame Sperre für neue Arbeit
und Update-Wartung, Gate-Nachprüfung vor dem ersten Fast-Forward (Altfreigaben ohne Abdeckung),
Lernen nur aus vollautomatischen Entscheidungen, wiederverwendeter Effort beachtet heutige Grenzen.

## Abschlussarbeiten 27.10.2026 (Branch `fix/phase5-closeout`, von `10fc9e3`)

Nur offene Punkte, keine neuen Funktionen. Behoben (alle mit Regressionstests in
`tests/test_updater.py`/`tests/test_serve.py`):

| Problem | Behebung | Commit |
|---|---|---|
| Item 1: später Serverstart nach abgebrochenem Wechsel | Start-Token je Serverstart (`install.json` → `launch`); `aido serve` nimmt zuerst die Server-Sperre, prüft das Token und bindet erst dann Port/Datenbank; die Wiederherstellung entzieht alle Tokens, bevor sie nach Überlebenden sucht | `cf5703a` |
| NEU-4: YAML-Auslegung der Health-Adresse | Adresse bestimmt die Zielversion selbst (`load_config()` mit ihrem Python, `-P`); gelingt das nicht, wird nichts umgeschaltet (kein Raten mehr, Zeilenparser entfernt) | `cf5703a`, `7e6db17`, `89a1f25` |
| `d829b99` war ungeprüft; dabei gefunden: Update/Rückkehr während des noch unbestätigten Wechsels möglich | Blocker, solange `switching` besteht | `d4e3f81` |
| C1: zweiter Launcher kann `install.json` mit altem Stand überschreiben (auch zurückgezogenes Token) | eine Launcher-Sperre je Installation (`launcher.lock`), Übergabe an erneuerten Launcher | `89a1f25` |
| C2: nicht entfernbare, bestätigte Datenrücksetzung bleibt vorgemerkt, Server startet trotzdem | Exit 3 ohne Serverstart (auch bei nicht aufgezeichnetem Wechsel) | `2dd27d1`, `fd45ffb` |
| C3: Abschlussbestätigung nicht schreibbar → unbestätigter Server arbeitet weiter; Lesefehler wirkt wie „nichts offen“ (und konnte `install.json` durch einen Stub ersetzen) | neuer Server wird gestoppt, Exit 3; Entscheidungen lesen `install.json` strikt (Wiederholung, sonst Exit 3) | `e138b20` |

Reviews (Codex gpt-6.1-sol, high, schreibgeschützter Checkout): `reviews/closeout-c1.md`
(CHANGES_REQUESTED, 2 major/1 minor, 109k Tokens), `closeout-c2-recheck.md` (Item 1 und NEU-4
FIXED; 1 neuer major, 65k), `closeout-c3-recheck2.md` (C2 FIXED; 2 major aus dem Ausgangsstand in
derselben Fehlerklasse, 62k). Die C3-Befunde wurden danach behoben und im erneuten Gesamtreview
geprüft (siehe unten). Echter Prozessnachweis des Tokens: `updater/launch-token-e2e.txt`.

## Tests

- Vollständige Suite auf `8c98ef2` (Host, A + B): **632 passed, 28 skipped** (POSIX-only), 7:53 min; ruff/format sauber.
- Umgebung B auf dem Selbstentwicklungsergebnis `807fa8b`: **188 passed** (A lief in AIDOs Sandbox: bestanden).
- Echtes Updater-E2E über die GUI: bestanden auf `ec06925`; auf `8c98ef2` deckte es einen Fehler auf (direkt nach einem gelungenen Update meldete die GUI kurz „install.json passt nicht“) – behoben in `d829b99`, dort erneut **bestanden** (Nachweise in `updater/`).

## Offen (ehrlich)

- Gesamtreview nicht freigegeben. Offene Punkte: (1) ein Server-Prozess der Installation, der
  nach einem abgebrochenen Wechsel erst nach >10 s startet, wird nicht erkannt (Restrisiko,
  dokumentiert in `docs/UPDATER.md`); (2) `config_address` liest `port`/`host` der
  wiederhergestellten `config.yaml` nur in der Standardschreibweise `port: 8001` – bei ungewöhnlicher,
  aber gültiger YAML-Schreibweise wird ein bestätigter Schema-Rollback als fehlgeschlagen
  gewertet und zurückgenommen (sicherer Ausgang, kein Datenverlust). Vorschlag: Adresse mit dem
  Python der Zielversion über `aido.config.load_config()` bestimmen.
- Lernregeln nur simuliert belegt (zu wenige echte Ergebnisse).
- Risiko-Heuristik der Modellwahl wertet Stichworte auch in Verneinungen („keine …
  Sicherheitsprüfungen“) – im Lauf ohne Auswirkung, aber ungenau.
- Sporadischer Fehler aus Umgebung B nicht reproduziert (10/10 grün); Watchdog/Protokoll vorhanden.
- Release-Tags für AIDO existieren noch nicht; Freigabe (`aido release-gates --tag`) und Übernahme
  von `aido/integration/20261026-183155-33b2` sind Ihre Entscheidungen.
