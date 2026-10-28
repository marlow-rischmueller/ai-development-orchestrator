# Aktueller Arbeitsstand: Update-Koordination (28.10.2026)

Neuer Branch `fix/update-write-coordination` auf verifiziertem `49af1fb`. Die beiden
Major-Risiken werden durch gemeinsame OS-Operationssperren, eine dauerhafte Datenbarriere
und Generationserkennung behoben. Technische Begründung, Testarten, Einführungsvoraussetzungen
und Reviewstatus: `docs/evidence/phase5/coordination/README.md` (ab Repositorywurzel).
Produktstand `3bef448` unabhängig freigegeben (R2: APPROVED; A/B/F1/F2 FIXED).
`e357032` ergänzt ausschließlich einen unabhängig geprüften Datumstest-Fix und Nachweise.
Abschließende vollständige Suite auf `e357032`: **674 passed, 28 skipped**, 601,24 s.
Bereit für separate Git-Konsolidierung; danach ausschließlich Dokumentationsabschluss.
Keine Änderung an main, kein Merge/Push/Release und keine Git-Bereinigung.

Die nachfolgenden Abschnitte dokumentieren den historischen Abschlussstand vor dieser Korrektur.

---

# Ausbauphase 5 – Stand und Nachweise (Abschluss 27.10.2026)

Branch `feat/phase5-routing-updater` (von `feat/phase4-github-selfdev` @ `4cc49d1`), Abschlussarbeiten auf
`fix/phase5-closeout` (von `10fc9e3`). `main` unverändert.

## Featurestatus

| # | Feature | Umgesetzt | Echt getestet | Unabhängiges Review (Codex gpt-6.1-sol, high) |
|---|---|---|---|---|
| 1 | Projektregeln für Agenten (GUI, je Rolle, eingefroren je Run/Plan, Konflikthinweise) | ja | Kanarien-Test live: Codex lud `AGENTS.md` (Antwort BANANA) → behoben mit `project_doc_max_bytes=0` (Antwort OK); Claude-Befehlszeile von AIDO ignoriert `CLAUDE.md` (Positivkontrolle sah es) | R1 → R2 → R3 **APPROVED** |
| 2 | Vollständige Reviews großer Dateien/Diffs (Pflicht-Diffs, Ausschnitte mit Kontext, Abdeckung, Nachladen, Gate) | ja | Unit-/Engine-Tests; im Selbstentwicklungslauf aktiv | R1 → R2 → R3 **APPROVED** |
| 3 | Anbietergebundene Modell-/Effort-Automatik mit Lernen | ja | Echt: Planer/Worker/Reviewer automatisch gewählt (gpt-6.1-sol/high, sonnet/high); Lernregeln nur simuliert (zu wenige echte Ergebnisse) | R4 → R5 → R6 **APPROVED** |
| 4 | KI-Planer in „Planen & Importieren“ (Anbieter + Modell/Effort auto/manuell) | ja | Echt: Codex-Planer erzeugte aus einer Anforderung eine passende S-Aufgabe | in R4–R6 enthalten |
| 5 | Testzuverlässigkeit | Watchdog je Test (300 s, Stack-Dump), Fehler-/Hänger-Protokoll `.pytest-failures.log` | Umgebung B 10/10 + 8/8 grün; sporadischer Fehler nicht reproduziert – Ursache weiter unbekannt (Bewertung s. u.) | – |
| 6 | AIDO entwickelt AIDO | stabile Installation (`aido install-stable`, eigene venv, eigener Datenordner), Testbefehle mit `{aido_python}` | **Echter Lauf über die GUI erfolgreich** (s. u.) | – |
| 7 | Update per Knopfdruck aus Git + Rückkehr | ja (Launcher, Vertrauensregeln, Release-Gates, Sicherung, Auto-Rollback) | **Echt über die GUI**: v0.5.0→v0.5.1 (mit Migration), defekte v0.5.2 (migriert, startet nicht) → automatisch zurück inkl. Daten, manuelles Zurück über Schemagrenze mit Bestätigung | R7 → R8 → R9 nicht freigegeben; Abschluss: C1 → C2 → C3 → Gesamtreview → Nachprüfung (s. u.) |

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
   Umgebung B lief danach auf diesem Stand: 188 passed (siehe „Tests“).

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
| Gesamtreview G1: unbestätigter Zielserver kann vor der Bestätigung Arbeit annehmen | Wartungssperre (keine Run-Schritte, Starts, Pläne), bis `install.json` die Version bestätigt; hebt sich selbst auf, bleibt nach Rückkehr oder bei unlesbarer Datei | `22c9a3e`, `c8bec4f` |
| Gesamtreview G2: Stornierung liest `install.json` fehlertolerant → Wartungssperre fällt trotz vorgemerkter Rücksetzung | alle Lese-Ändern-Schreiben-Zugriffe der Installation lesen strikt (`data_for_update`); Fehler → Sperre bleibt, kein Stub | `22c9a3e` |
| Gesamtreview G3 (minor): Doku widersprüchlich | `docs/UPDATER.md` „Grenzen“, dieser Bericht, Checkpoint, Handoff bereinigt | `236220e`, `0e27be2` |
| Nachprüfung: Sperre hielt nur Run-/Planarbeit auf, GUI-Schreibzugriffe (Aufgaben, Regeln, Planübernahme) wurden angenommen | in den Zuständen „unbestätigter Wechsel“ und „Stornierung gescheitert“ lehnt die Web-API jede schreibende Anfrage ab (409) | `0e27be2` |

Reviews (Codex gpt-6.1-sol, high, schreibgeschützter Checkout, ChatGPT-Plus-Login):

| Durchgang | Stand | Ergebnis | Bericht |
|---|---|---|---|
| Updater-Review C1 | `d4e3f81` | CHANGES_REQUESTED: Item 1 und NEU-4 nur teilweise (2 major), 1 minor; `d829b99` + `d4e3f81` OK | `reviews/closeout-c1.md` (109k Tokens) |
| Nachprüfung C2 | `89a1f25` | Item 1, NEU-4, C1-Befunde FIXED; 1 neuer major | `reviews/closeout-c2-recheck.md` (65k) |
| Nachprüfung C3 | `fd45ffb` | C2-Befund FIXED; 2 major aus dem Ausgangsstand (gleiche Fehlerklasse) | `reviews/closeout-c3-recheck2.md` (62k) |
| Erneutes Gesamtreview | `c032b0a` | CHANGES_REQUESTED: C3-Befund 2 FIXED, 1 PARTIALLY; 2 major (G1, G2, beide aus dem Ausgangsstand), 1 minor; kein critical | `reviews/closeout-overall.md` (127k) |
| Nachprüfung 1 des Gesamtreviews | `236220e` | G2 FIXED, G1 teilweise (GUI-Schreibzugriffe), 1 minor | `reviews/closeout-overall-recheck.md` (111k) |
| Nachprüfung 2 des Gesamtreviews | `0e27be2` | **CHANGES_REQUESTED**: minor FIXED, alle 34 schreibenden Routen gesperrt; 2 major offen (s. „Offen“), kein critical | `reviews/closeout-overall-recheck2.md` (127k) |

Echte Nachweise auf dem Abschlussstand: Prozessprüfung des Tokens (`updater/launch-token-e2e.txt`:
zurückgezogener Start endet vor Port und Datenbank, zweiter Server wird abgewiesen) und das
Updater-E2E über die GUI (`updater/closeout/`), bestanden auf `e138b20`, `22c9a3e` und dem Endstand `0e27be2`
(Update mit Migration, defekte Version → automatisch zurück, Schema-Rückkehr mit Bestätigung über
die neue Adressprobe).

## Tests

- Vollständige Suite auf dem Endstand `0e27be2` (Host, A + B): **656 passed, 28 skipped** (POSIX-only), 7:49 min, kein neuer Eintrag im Fehlerprotokoll; ruff/format sauber.
- Davor auf `c8bec4f`: 655 passed, 28 skipped.
- Zwischenstand auf `7e6db17`: 641 passed, 28 skipped.
- Umgebung B wiederholt auf den Zwischenständen `89a1f25`…`e138b20`: **8 von 8 Läufen grün** (je 188 passed), kein neuer Eintrag im
  Fehlerprotokoll.
- Frühere Stände: Suite auf `8c98ef2` 632 passed, 28 skipped; Umgebung B auf dem
  Selbstentwicklungsergebnis `807fa8b` 188 passed.

## Sporadischer Fehler aus Umgebung B – Bewertung

- Einmal aufgetreten (Ausbauphase 4, 1 von 6 Läufen, vor Einführung von Watchdog und
  Fehlerprotokoll; Test nicht ermittelt). Seitdem 10/10 (Phase 5) + 8/8 (heute) Läufe von
  Umgebung B und drei vollständige Suiten ohne einen unerklärten Fehler. Alle Einträge in
  `.pytest-failures.log` sind erklärt (Zwischenstände während der Entwicklung; heute zusätzlich ein
  selbst verursachter Pfadlängenfall, s. u.).
- Einordnung: nicht reproduzierbar; nach 18 fehlerfreien B-Läufen liegt die Häufigkeit mit 95 %
  Sicherheit unter etwa 17 % je Lauf (Dreierregel) – ausschließen lässt er sich nicht. Kein
  Hinweis auf einen Produktfehler; Watchdog und Protokoll erfassen Test-ID und Stacks, falls er
  wieder auftritt. Bis dahin gilt: ein einzelner roter B-Lauf wird wiederholt und der Protokoll-
  eintrag ausgewertet, nicht ignoriert.
- Nebenbefund: Mit einem langen `--basetemp` (z. B. 137 Zeichen) schlagen 36 Tests von Umgebung B
  deterministisch fehl (Windows-Pfadlänge in tief verschachtelten Git-Worktrees; mit 42 Zeichen
  grün). Der dokumentierte Befehl ohne bzw. mit kurzem `--basetemp` ist nicht betroffen.

## Offen / bekannte Einschränkungen (ehrlich)

- **Gesamtreview nicht freigegeben** (Nachprüfung 2, `reviews/closeout-overall-recheck2.md`), zwei
  major-Befunde, beide schmale Randfälle mit möglichem Verlust zwischenzeitlicher Eingaben bei
  einem anschließend zurückgesetzten Update, kein critical:
  1. Eine Schreibanfrage, die während der gewöhnlichen Update-Vorbereitung eingelassen wurde und
     deren Anfragekörper sich verzögert, wird noch ausgeführt, wenn inzwischen die Stornierung
     gescheitert ist (dafür muss `install.json` fünfmal hintereinander unlesbar sein).
  2. Ein separat gestarteter `aido scheduler` im selben Datenordner kennt die Updatesperre nicht
     (nur relevant mit `scheduler_enabled: false` im Webserver). Bis zur Behebung: während eines
     Updates keinen separaten Scheduler starten.
  Saubere Behebung braucht eine prozessübergreifende Sperre zwischen Webserver, CLI-Scheduler
  und Launcher (z. B. Sperrdatei im Datenordner, die jeder Schreiber prüft) – eine
  Architekturänderung, die in dieser Abschlusssitzung bewusst nicht begonnen wurde.

- Updater: Die Token-Prüfung schützt nur Server, die ein Launcher ab diesem Stand mit Token
  gestartet hat und deren Version die Prüfung kennt; für ältere Zielversionen und tokenlose
  Starts bleibt die Wartezeit (10 s + bis zu 15 s). Launcher vor diesem Stand kennen die
  Launcher-Sperre erst nach einem AIDO-Neustart. Ohne `update_require_signature` gilt das
  Vertrauensmodell „nur Sie schreiben Tags und `main` der Quelle“. Details: `docs/UPDATER.md`.
- Echte Fehlerpfade (voller Datenträger, gesperrte Dateien, überlebende Prozesse, Launcher-Abbruch)
  sind mit Unit-Tests und Doubles belegt, nicht live provoziert.
- Lernregeln nur simuliert belegt (zu wenige echte Ergebnisse).
- Risiko-Heuristik der Modellwahl wertet Stichworte auch in Verneinungen („keine …
  Sicherheitsprüfungen“) – im Lauf ohne Auswirkung, aber ungenau.
- Sporadischer Fehler aus Umgebung B: s. o.
- Release-Tags für AIDO existieren noch nicht; Freigabe (`aido release-gates --tag`), Merge nach
  `main` und Übernahme von `aido/integration/20261026-183155-33b2` (unverändert erhalten) sind
  Ihre Entscheidungen.
