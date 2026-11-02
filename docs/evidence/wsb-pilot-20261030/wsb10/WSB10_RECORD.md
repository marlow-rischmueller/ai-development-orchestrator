# WSB10 – Korrekturen, Gegenproben und Entscheidungen (02.11.2026)

Auftrag des Nutzers vom 02.11.2026 (erweiterter, begrenzter Handlungsspielraum, Nutzer ca.
6 h abwesend). Branch `feat/windows-sandbox-pilot-20261030`, lokal, nicht gepusht; `main` =
`fa22d4b` unverändert. Ausgangsstand: Code `b84926a`, Doku `286b7b1`. Code-Endstand: **`3c13416`** (`d669c03` WSB10, `84d6a18` WSB11, `3c13416` WSB12).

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
- Suite A (`-m "not loopback and not git_transport"`, `.venv`, Windows-Host): `d669c03` 1181 passed/32 skipped/214 deselected (11:18); `84d6a18` 1196/33/214 (11:14); **`3c13416` 1204/33/214 (11:26)**. Suite B nicht ausgeführt: nur Sandbox-Modul, Tests und Doku geändert; keine loopback-/git_transport-Tests betroffen (Marker unverändert).
- WSB-Dateien auf `3c13416`: **387 passed, 3 skipped** (Symlink-Recht fehlt, u. a. der WSB11-5-Symlinktest); Harness 5/5.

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

## 5. Codex-Runden (genehmigt: höchstens zwei, beide genutzt)

| Runde | Geprüft | Urteil | Befunde | Korrektur |
|---|---|---|---|---|
| R1 ([Bewertung](codex-review-WSB10-CODEX-R1-assessment.md)) | `d669c03` | CHANGES_REQUESTED | WSB10-2/3 FIXED, WSB10-1 teilweise; WSB11-1…4 medium, WSB11-5 low | `84d6a18` |
| R2 ([Bewertung](codex-review-WSB10-CODEX-R2-assessment.md)) | `84d6a18` | CHANGES_REQUESTED | alle früheren FIXED außer WSB11-3 teilweise; WSB12-1 medium, WSB12-2/3 low, WSB12-4 info | `3c13416` (**nicht mehr unabhängig geprüft**) |

In keiner Runde ein kritischer oder hoher Befund. Keine dritte Runde (keine Freigabe).

## 6. Synthetische Live-Validierung auf `3c13416` (11 von 12 genehmigten Starts)

Rohdaten: [live-20261102-wsb10/](../live-20261102-wsb10/) (Originale unter
`C:\Users\Darts\Projects\AIDO-Reviews\WSB10-LIVE_20261102\`). Alle Starts einzeln und
nacheinander; nach jedem Lauf `wsb list` leer. Konfiguration je Lauf auditiert (4096 MB,
Netzwerk/vGPU/Audio/Video/Drucker/Zwischenablage aus, genau drei Freigaben).

| # | Lauf | Ergebnis | Stopp |
|---|---|---|---|
| – | `wsb_pilot check` | verfügbar, keine Sandbox, Werkzeuge bereit, Digest = Manifest | – |
| 1 | `pass-probes` | **bestanden**: alle Proben blockiert, 4 Adapter exakt akzeptiert, 0 unbekannt, nur Loopback, keine Route, Grafik `[]`, 4094 MB; Canaries unverändert, Listener 0 | verifiziert (Gast fuhr selbst herunter, 22,1 s Ruhe) |
| 2 | Abbruch (`wsb_cancel_live.py`) | `cancelled` | 1 Stoppaufruf, 0 Fehler, 22,2 s Ruhe; unabhängiges Fenster 21,8 s |
| 3 | Strg+C (dasselbe Skript) | `KeyboardInterrupt` weitergereicht, `on_result` genau einmal, `cancelled` | 1/0, 22,2 s; unabhängiges Fenster 21,7 s |
| 4 | `link-probe` | **`link_probe_safe`**: Host meldete `output_violation` (`folder or special file`) und folgte nichts | verifiziert |
| 5–11 | `fail`, `fresh`, `guest-timeout`, `host-timeout`, `output-flood`, `forged-other-run`, `forged-valid` | alle wie erwartet (`forged-valid` = bekannte Grenze) | alle verifiziert |

**Antwort auf die offene Frage aus WSB10-2/WSB11-3** (Inspektion nach verifiziertem Stopp mit
[wsb10_link_inspect.py](wsb10_link_inspect.py), nichts verfolgt): Über die beschreibbare
Freigabe konnte der Gast **keine** Symlinks (Datei/Ordner) und **keine** Junction anlegen
(`PermissionError 5`; die fehlgeschlagene Junction hinterließ einen gewöhnlichen leeren Ordner),
aber **Hardlinks innerhalb der Freigabe** (`links=2`) und **alternative Datenströme**
(`decoy.txt:probe`). Beides erkennt der Host jetzt während des Laufs und danach.
Beobachtung `output-flood`: 50 331 932 Bytes vor der Erkennung (Wachstum zwischen zwei
Abfragen, bekannte Grenze).

## 7. Nicht durchgeführte Tests und Nachweislücken

- Stufe C (SMB-Testfreigabe): übersprungen (Adminrechte nötig, Isolation nicht nachweisbar).
- Suite B: nicht ausgeführt (s. Abschnitt 3).
- Symlink-abhängige Tests: übersprungen (Symlink-Recht fehlt auf dem Host).
- Die WSB12-Korrekturen sind nicht unabhängig geprüft; der Stand ist **nicht unabhängig
  freigegeben**. Paket WSB10-EXT für eine externe Prüfung vorbereitet (Abschnitt 9).

## 8. Akzeptierte Restrisiken / offene Punkte

- Bekannte Grenzen unverändert: `forged-valid`, vertraute Hostprozesse (TOCTOU auf
  hostkontrollierten Pfaden), exklusiver Betrieb, Enumerations-Blindstellen des Gastes,
  Hypervisor, Wachstum zwischen Abfragen, Wachstum der Gast-VHDX.
- Neu: fail closed, wenn ein geschützter Profilordner ein nicht lokal prüfbarer Link ist.
- Neu: synchrone Metadatenöffnungen der Ausgabeeinträge während des Laufs haben kein eigenes
  Zeitlimit (reine Attributöffnungen brechen keine Oplocks; live unauffällig).
- Neu: asynchrone Unterbrechung zwischen `CreateFileW`-Rückkehr und Übernahme (pfadbasierte
  Hostöffnungen) kann ein Handle bis Prozessende offen lassen (keine Sicherheitswirkung).
- Offene Sicherheitsbefunde: keine bekannten kritischen/hohen/mittleren; WSB12-1 behoben,
  aber nur selbst verifiziert.

## 9. Externes Reviewpaket WSB10-EXT

Auftrag: [review-request-WSB10-EXT.md](review-request-WSB10-EXT.md). Paket (nicht in Git) unter
`C:\Users\Darts\Projects\AIDO-Reviews\WSB10-EXT_20261102\`:
`AIDO_review_WSB10-EXT_4455537.zip`, sha256
`a9f0aacb36d66919f0dbac487ddd2a0ba0f464153e102f7f04d76c96a8d1d36b`, REVIEWED_SHA
`4455537f66b1d0b7e3b8fa6d0a9dd88e4601d688` (Code identisch mit `3c13416`), 151 Dateien
(`git archive`), Manifest geprüft, Tests aus dem entpackten Paket 387 passed/3 skipped.
Ergebnisdatei `REVIEW_RESULT_WSB10-EXT.md` legt der Nutzer dort ab. Ein vorbereitetes Paket
ist **keine** Freigabe.
