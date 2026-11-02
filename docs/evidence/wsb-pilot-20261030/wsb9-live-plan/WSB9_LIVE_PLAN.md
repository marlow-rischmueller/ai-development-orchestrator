# Vorschlag: Windows-Live-Gegenproben nach WSB9 (02.11.2026) – **NICHT AUSGEFÜHRT**

Erstellt für Code `b84926a` (WSB9-Korrekturen). **Voraussetzung:** Codex WSB9-CODEX fand
WSB10-1/2 (medium) und WSB10-3 (low), offen. Empfehlung: Stufen 0–4 erst **nach** deren
Korrektur und erneuter Prüfung ausführen (die Korrektur ändert `check_chain` und den
Überwachungspfad, ein früherer Lauf müsste wiederholt werden). Jede Stufe braucht eine
**ausdrückliche Nutzerfreigabe**; Stufen sind einzeln freigebbar. Reguläre Sandbox-Konfiguration und alle
Sicherheitsgrenzen bleiben unverändert (4096 MB, Netzwerk/vGPU/Audio/Video/Drucker/
Zwischenablage aus, `ProtectedClient` an, genau drei Freigaben). Keine 24 Worker-Antworten,
keine Ollama-Aufrufe, keine Änderung an der stabilen Installation. Das vorhandene
Netzlaufwerk (DevShare) wird in **keiner** Stufe verwendet, abgefragt oder geöffnet.

Ablage: Rohdaten zunächst unter `C:\Users\Darts\Projects\AIDO-Reviews\WSB9-LIVE_<Datum>\`,
nach Sichtung (Hostdaten prüfen) ausgewählte Dateien nach `docs/evidence/…/live-<Datum>-wsb9/`.
Jede Maschinenausgabe wird per Umleitung **direkt** in eine Datei geschrieben und danach mit
`json.load` geprüft; manuelle Beobachtungen stehen getrennt in `*.observations.md` (WSB9-2).

## Stufe 0 – Offline, ohne Systemänderung, ohne Sandbox (empfohlen zuerst)

1. `git rev-parse HEAD`, `git status` (sauber), kein AIDO-Prozess, `wsb list` leer.
2. `python -m aido.sandbox.wsb_pilot check > 00-check.json` (Rohausgabe).
3. **Erlaubtes lokales Laufwerk (Positivkontrolle):** `check_pilot_root(default_root())` wird
   akzeptiert; `drive_facts("C:")` = fixed, genau ein `\Device\HarddiskVolumeN`, Volume-GUID.
4. **Unbelegter Buchstabe** (GetDriveTypeW = 1): wird abgelehnt.
5. **UNC-Schreibweisen** `\\localhost\C$\…` (Alias des echten Pilot-Wurzelordners),
   `//localhost/C$/…`, gemischte Trenner: werden **vor** jedem Zugriff abgelehnt.

Keine Freigabe nötig außer für die Ausführung an sich (nur Lesen von Laufwerks-Metadaten).

## Stufe 1 – Alternative Laufwerksidentität per SUBST (Systemänderung, sitzungslokal)

- `subst W: C:\Users\Darts\Projects\AIDO-Reviews\WSB9-LIVE_<Datum>\subst-target` (leerer
  Ordner, keine Adminrechte, nur für die aktuelle Anmeldesitzung; Buchstabe vorher als
  unbelegt geprüft).
- Erwartung: `check_pilot_root(W:\pilot)`, `local_fixed_path(W:\pilot)` und `stage_run(root=W:\pilot…)`
  → **abgelehnt** („not a plain local volume“); `drive_facts("W:")` zeigt Ziel `\??\C:\…`.
- Rückbau sofort danach: `subst W: /d`; Kontrolle `subst` ohne Ausgabe für W:.

## Stufe 2 – Echtes eingebundenes Netzlaufwerk (Systemänderung, Admin)

Nur mit ausdrücklicher Freigabe; Alternative: Stufe auslassen und sich auf die simulierten
Tests stützen (dann bleibt die reale SMB-Gegenprobe offen und wird so dokumentiert).

- Leerer Testordner `C:\Users\Darts\Projects\AIDO-Reviews\WSB9-LIVE_<Datum>\smb-share`.
- Admin-PowerShell: `New-SmbShare -Name AIDO-WSB9-TEST -Path <Ordner> -ReadAccess $env:USERNAME`
  (nur Lesen, nur der eigene Benutzer); danach `net use Y: \\localhost\AIDO-WSB9-TEST
  /persistent:no` (Buchstabe vorher als unbelegt geprüft).
- Erwartung: `drive_facts("Y:")` = Typ 4 (network); `check_pilot_root(Y:\pilot)` und
  `stage_run(root=Y:\pilot…)` → **abgelehnt** („network drive“), ohne Zugriff unterhalb von Y:;
  `\\localhost\AIDO-WSB9-TEST\pilot` → abgelehnt (UNC).
- Rückbau sofort danach: `net use Y: /delete`, `Remove-SmbShare -Name AIDO-WSB9-TEST -Force`,
  Kontrolle `Get-SmbShare`/`net use` (nur die vorherigen Einträge). Testordner bleibt bis zur
  Sichtung, wird dann vom Nutzer freigegeben gelöscht.
- Abbruchregel: wird der Rückbau nicht bestätigt, keine weitere Stufe.

## Stufe 3 – Sandbox: normale Konfiguration und `pass-probes` (1 Start)

Der Startpfad hat sich geändert (`recheck_staged` prüft Wurzel und Laufwerke erneut), daher:

- `check` (Rohausgabe), Werkzeug-Digest = Manifest, Konfiguration offline gerendert und auditiert.
- **Genau ein** `run --cases pass-probes`: Erwartung `all_as_expected: true`, Adapter-Ausnahme
  unverändert (4 exakt, 0 unbekannt), nur Loopback, keine Route, Proben blockiert, Grafik `[]`,
  `stopped: true` **und** `stop_checks[-1].verified: true`, `wsb list` danach leer, Canaries 0/0.

## Stufe 4 – Abbruch und Strg+C mit vollständigem Stoppnachweis (2 Starts)

- Skript [wsb_cancel_live.py](wsb_cancel_live.py) (offline geprüft mit
  [cancel_harness_check.py](cancel_harness_check.py), 5/5): Abbruch nach 60 s, dann Strg+C
  nach 60 s. Gespeichert werden für **beide** Läufe der vollständige `SandboxRun` inkl.
  `stop_checks` und Ereignissen sowie je ein unabhängiges 20-s-Ruhefenster mit Zeitstempeln.
- Erwartung: exit 0; Strg+C-Lauf `status: cancelled`, `stopped: true`, letzter `stop_checks`
  verifiziert, Ruhefenster verifiziert. Halt vor Strg+C, wenn der Abbruch nicht verifiziert ist.

## Stufe 5 (optional, erst nach WSB10-Korrektur) – Reparse-Punkte in der Ausgabefreigabe

Offene Frage aus WSB10-2: Kann der Gast über die beschreibbare Freigabe host-sichtbare
Links/Junctions anlegen? Dafür wäre ein **neuer synthetischer Fall** nötig (Gast legt in
`C:\aido\out` einen Link auf einen harmlosen lokalen Gastpfad an; Host prüft nur per `lstat`,
folgt nie). Entwicklung und Lauf (1 Start) jeweils nur mit eigener Freigabe.

## Gesamtumfang und Abbruchregeln

- Höchstens **3 Sandbox-Starts** (Stufe 3: 1, Stufe 4: 2), einzeln, nacheinander; Stufe 5
  zusätzlich 1 Start nur mit eigener Freigabe.
- Bei jedem nicht verifizierten Stopp, `stop_failed`, unerwarteter Ablehnung oder nicht
  bestätigtem Rückbau: sofort anhalten, berichten, nichts bereinigen.
- Laufdaten unter `%LOCALAPPDATA%\AIDO-WSB-Pilot` bleiben erhalten.
