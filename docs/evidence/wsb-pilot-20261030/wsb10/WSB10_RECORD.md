# WSB10 – Korrekturen, Gegenproben und Entscheidungen (02.11.2026)

Auftrag des Nutzers vom 02.11.2026 (erweiterter, begrenzter Handlungsspielraum, Nutzer ca.
6 h abwesend). Branch `feat/windows-sandbox-pilot-20261030`, lokal, nicht gepusht; `main` =
`fa22d4b` unverändert. Ausgangsstand: Code `b84926a`, Doku `286b7b1`.

## 1. Befunde aus WSB9-CODEX und Korrektur (Code `d669c03`)

| ID | Schwere | Ursache (am Code `b84926a` verifiziert) | Korrektur |
|---|---|---|---|
| WSB10-1 | medium | `check_chain` prüfte von unten nach oben (`lexists(link\child)` durchquert den Link vor dessen Ablehnung); `stage_run` löste den Werkzeugordner mit `realpath` auf, bevor `check_chain` lief | `entry_facts()` liest jede Komponente aus der Verzeichnisliste des Elternordners (`FindFirstFileExW`, exakter Name, Platzhalterzeichen abgelehnt), öffnet sie nie; `check_chain` beurteilt zuerst das Laufwerk, dann **von der Wurzel abwärts**; `stage_run`/`recheck_staged` prüfen Werkzeug- und Freigabeordner vor jeder Auflösung; `canonical()` prüft jeden Link vor `realpath` (`_vet_resolution`: nur Symlink/Junction mit Ziel auf lokalem festen Laufwerk oder Volume, Ziel per `readlink` ohne Verfolgung; UNC, Geräte, Netz-/SUBST-Laufwerke, laufwerksrelative Ziele und unbekannte Reparse-Arten → Ablehnung ohne Zugriff); Audit listet keinen Ausgabeordner mit abgelehnter Kette |
| WSB10-2 | medium (bedingt) | `(out / "done").exists()` an zwei Stellen folgt Links, während der Gast läuft | `OutputWatch`: Ausgabeordner vor dem Start einmal mit `FILE_FLAG_OPEN_REPARSE_POINT` geöffnet, jede Abfrage listet die Einträge **dieses Handles** (`FileFullDirectoryInfo`), kein Eintrag wird geöffnet; `done` aus derselben Liste wie Link-/Größenprüfung (kein Prüf-/Verwendungsabstand). Nach verifiziertem Stopp: Ordneridentität (`check_chain` + `FileIdInfo` Pfad vs. Handle), erneute Liste, jeder Eintrag als er selbst geöffnet; `result.json` mit `FILE_FLAG_OPEN_REPARSE_POINT` |
| WSB10-3 | low | im Zweig „Listenabfrage fehlgeschlagen“ wurden Stoppfehler unterdrückt und nicht gezählt, erfolgreiche Aufrufe nicht in `stopped_ids` | `_stop_counted()` in beiden Zweigen; `wsb stop` mit Exitcode ≠ 0 ist jetzt `LauncherError` (vorher stillschweigend „Erfolg“) |

## 2. Zusätzlich selbst gefundene und behobene Punkte (gleicher Commit)

| Nr. | Schwere (eigene Einschätzung) | Befund | Korrektur |
|---|---|---|---|
| S1 | medium (bedingt wie WSB10-2) | `read_guest_result` prüfte per `lstat` und öffnete per Pfad mit `os.open` (folgt); Pythons `lstat` folgt nicht-„name-surrogate“-Reparse-Punkten | Öffnen nur als die Datei selbst (`FILE_FLAG_OPEN_REPARSE_POINT`), Attribut-/Typprüfung am Handle |
| S2 | low | Ausgabelimit zählte nur den unbenannten Datenstrom; alternative Datenströme, Hardlinks und Namen wie `CON`/`x.` blieben unbemerkt | `final_audit` nach Stopp: alle Ströme zählen, ADS/Hardlink/ungewöhnlicher Name = Verstoß, Ergebnis nicht gelesen |
| S3 | low | `run_case` bildete Integritäts-Digests von Eingabe/Werkzeugen auch ohne verifizierten Stopp; `tree_digest` folgte Links (`rglob`/`is_file`/`read_bytes`) | Digests nur nach verifiziertem Stopp (sonst `None`, nie `as_expected`); `tree_digest` ohne Linkverfolgung, Digest für normale Bäume identisch (gegen echtes Werkzeugmanifest geprüft) |
| S4 | low (vertrauter Host) | `mkdir(exist_ok=True)` vor der Kettenprüfung (`runs`, `host-canary`) ruft bei vorhandenem Link `is_dir()` auf (folgt); `sources`/`reports`/Manifest ebenso ungeprüft | Kettenprüfung vor `mkdir`/Lesen; Manifest ohne Linkverfolgung gelesen |
| S5 | low | `canonical()` löste UNC-Schreibweisen und Links geschützter Ordner mit `realpath` auf (Netzkontakt bei umgeleiteten Profilordnern) | UNC nie aufgelöst; Links geprüft; nicht prüfbar → fail closed |
| S6 | low | `host_baseline`/`check` prüften Pfade mit Linkverfolgung | `skipped_unverifiable` bzw. `refused`, ohne Zugriff |

## 3. Tests

- Neue Datei `tests/test_wsb_nofollow.py`: ein Rekorder erfasst **jeden** Dateisystemaufruf
  (`os.stat/lstat/open/scandir/listdir/readlink`, `realpath`, `exists/isdir/isfile`, `open`,
  `FindFirstFileExW`/`CreateFileW` von `wsb`) und prüft, dass nichts **durch** einen
  verbotenen Link ging und nichts dessen Ziel berührte. Nur lokale Testordner und Junctions;
  „entfernte“ Ziele werden über den von `readlink` gemeldeten Zielpfad simuliert.
- Gegenprobe am alten Code `b84926a` (temporärer Worktree, danach entfernt): **33 von 38**
  neuen Tests scheitern; verhaltensbelegend u. a. `realpath` des Werkzeug-Links, `lexists`
  von `link\child`, dreimal `stat` von `out\done`, `stop_errors 0 == 30`. 5 bestehen dort
  (Positivkontrollen/unverändertes Verhalten). 5 Fehlschläge beruhen auf fehlender neuer API.
- WSB-Dateien auf `d669c03`: **364 passed, 2 skipped** (Symlink-Recht fehlt); Offline-Harness
  `cancel_harness_check.py` 5/5; Ruff, Format, `git diff --check` sauber.
- Suite A: siehe Abschnitt 6.

## 4. Windows-Gegenproben Stufen A/B (Skript [wsb10_path_checks.py](wsb10_path_checks.py))

Ausgabe: `C:\Users\Darts\Projects\AIDO-Reviews\WSB10-LIVE_20261102\stageAB\path-checks.json`.
Alle 21 Prüfungen bestanden, Aufrufrekorder: kein Zugriff auf abgelehnte Orte.

- A: Pilot-Wurzel (Standard und Laborordner) akzeptiert; unbelegtes `Q:` abgelehnt; sieben
  UNC-/Geräte-Schreibweisen (`\\localhost\C$…`, `//localhost/C$…`, `\/…`, `\\127.0.0.1\C$…`,
  `\\?\UNC\…`, `\\.\C:…`, `\\?\C:…`) in `check_pilot_root` **und** `canonical` ohne Zugriff
  abgelehnt; Junction im Pfad abgelehnt, nichts dahinter berührt; geschützter Ordner als
  Junction in die Pilot-Wurzel per Identität abgelehnt; Groß-/Kleinschreibung und `..`/`/`
  korrekt normalisiert.
- B: SUBST `L:` (vorher unbelegt, `subst` leer) auf einen eigenen Laborordner: `check_pilot_root`,
  `local_fixed_path`, `check_chain`, `canonical` → **abgelehnt** („not a plain local volume“),
  nichts unter `L:` berührt. Rückbau `subst L: /D` Exitcode 0, `subst` danach leer, `L:` wieder
  unbelegt (verifiziert).
- C (SMB-Testfreigabe): **übersprungen** – Sitzung nicht erhöht (Adminrechte nötig) und eine
  vollständige Isolation ohne Firewallprüfung/-änderung nicht nachweisbar. Nachweislücke:
  echtes Netzlaufwerk nur simuliert (Laufwerkstyp 4 per Fake), echte Redirector-Antwort
  ungeprüft.
