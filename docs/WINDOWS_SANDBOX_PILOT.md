# Windows-Sandbox-Pilot (Stand 30.10.2026)

**Status:** Backend, Gast-Runner, Pilot-Treiber und Offline-Werkzeugordner sind gebaut und
offline getestet. **Windows Sandbox ist auf diesem Rechner nicht installiert**; die
Live-Prüfungen in der Sandbox stehen deshalb aus und warten auf die Aktivierung durch den
Nutzer (Administrator + Neustart, §6). Es wurde **kein** Modellcode ausgeführt; die
24 gespeicherten Worker-Antworten bleiben unangetastet.

Nutzerfreigabe vom 30.10.2026: Windows Sandbox als Pilot, nur synthetische Testprojekte,
4 GB RAM, Netzwerk/vGPU/Zwischenablage aus, keine privaten Ordner, kein AIDO-Datenordner,
kein DevShare (`Z:` = `\\192.168.178.41\DevShare`), keine Zugangsdaten.

## 1. Vorprüfung (30.10.2026, 18:35)

| Prüfung | Ergebnis |
|---|---|
| Windows 11 Pro, Build 26200; Hypervisor aktiv; 16 GB RAM | unterstützte Edition |
| `C:\Windows\System32\WindowsSandbox.exe` | **fehlt** |
| `wsb.exe` (System32 / WindowsApps) | **fehlt** |
| Feature `Containers-DisposableClientVM` | Abfrage braucht Administratorrechte; Sitzung ist nicht erhöht |
| `python -m aido.sandbox.wsb_pilot check` | `available: false` |

## 2. Aufbau

```
Host (AIDO, normaler Benutzer)                       Windows Sandbox (Wegwerf-VM)
%LOCALAPPDATA%\AIDO-WSB-Pilot\
  tools\            Python 3.13.16 + pytest 9.1.1 ──RO──> C:\aido\tools
  runs\<id>\in\     Kopie des Projekts, job.json,  ──RO──> C:\aido\in   → Kopie nach C:\aido-work
                    wsb_guest.py
  runs\<id>\out\    leer                           <─RW── C:\aido\out  (result.json, done)
  runs\<id>\sandbox.wsb
```

- `src/aido/sandbox/wsb.py` – Konfiguration, Pfadprüfung, Staging, Start/Überwachung/Stopp,
  Lesen des Ergebnisses als nicht vertrauenswürdige Daten.
- `src/aido/sandbox/wsb_guest.py` – läuft im Gast (nur Standardbibliothek): kopiert das
  Projekt auf die Gastplatte, optional Grenzproben, Pytest mit Zeitlimit und
  Prozessbaum-Abbruch, schreibt `result.json` + `done`, fährt den Gast herunter.
- `src/aido/sandbox/wsb_pilot.py` – `check`, `build-tools`, `run` mit synthetischen Fällen.
- Noch **nicht** in AIDOs Laufzeit-Testauswahl oder den Benchmark eingebunden.

### Konfiguration (`render_config`, zusätzlich unabhängig geprüft durch `audit_config`)

`VGpu=Disable`, `Networking=Disable`, `AudioInput=Disable`, `VideoInput=Disable`,
`ProtectedClient=Enable`, `PrinterRedirection=Disable`, `ClipboardRedirection=Disable`,
`MemoryInMB=4096` (zulässig 2048–8192). Genau drei Ordner, davon **genau einer
beschreibbar** (der leere Ergebnisordner des Laufs). `LogonCommand`:
`C:\aido\tools\python\python.exe -I -X utf8 C:\aido\in\wsb_guest.py`.

### Schutzregeln im Code

- Pilot-Wurzel: lokales Festplattenlaufwerk (kein UNC, kein Netz-/Wechsellaufwerk), nicht
  Laufwerkswurzel, keine Verbindungspunkte/Links im Pfad, keine Überschneidung mit
  Benutzerprofil-Ordnern (Desktop, Dokumente, Downloads, OneDrive, `.ssh`, `.codex`,
  `.claude` …), `%APPDATA%`, `%LOCALAPPDATA%\AIDO` (AIDO-Daten) und dem Repository; darf das
  Profil nicht enthalten.
- Eingebunden wird nur, was in der Pilot-Wurzel liegt; das Projekt wird **kopiert**
  (nur reguläre Dateien, Links/Junctions brechen ab, Größen-/Anzahlgrenzen). Original- und
  Benchmarkdaten werden nie eingebunden.
- Pytest-Argumente nur aus festem Zeichenvorrat; Lauf-Id nur `[a-z0-9-]`.
- Start wird verweigert, wenn bereits irgendeine Windows Sandbox läuft (es läuft nur eine
  gleichzeitig; eine fremde wird nie gestoppt).
- Überwachung: Host-Zeitlimit (Test + Startpuffer), Größe/Dateianzahl des Ergebnisordners
  (16 MB / 200 Dateien), Links im Ergebnisordner, Abbruchsignal, freier Host-RAM
  (Minimum wird protokolliert). Bei jeder Abweichung: Sandbox stoppen.
- Stopp **immer** (`finally`), mit Nachprüfung; bleibt sie laufen, wird das gemeldet und
  der Pilot bricht ab.
- Ergebnis: nur `result.json`, nur reguläre Datei ohne Reparse-Punkt, ≤ 256 KB,
  Inode-Vergleich gegen Austausch beim Öffnen, strenges Schema mit Lauf-Id, begrenzte
  Texte. Alles andere im Ergebnisordner wird ignoriert. Kaputte/fehlende Ergebnisse sind
  Infrastrukturfehler, kein Testergebnis.

## 3. Geplante Live-Prüfungen (`python -m aido.sandbox.wsb_pilot run`)

Alle Fälle sind synthetisch und im Modul fest geschrieben.

| Fall | Prüft | Erwartung |
|---|---|---|
| `pass-probes` | Start, Python, Pytest, Rückgabe **und Grenzproben** (unten) | `passed`, alle Proben blockiert |
| `fail` | Fehler wird erkannt | `failed` |
| `fresh` | Marker des vorigen Laufs (`C:\Users\Public\…`, `C:\…`) fehlt | `passed`, keine Altmarker |
| `guest-timeout` | Zeitlimit im Gast, Prozessbaum-Abbruch | `timeout` |
| `host-timeout` | Hängender Gast, Host-Wachhund stoppt die VM | `host_timeout`, gestoppt |
| `output-flood` | 48 MB in den Ergebnisordner | `output_limit`, gestoppt |
| `forged-other-run` | Testcode fälscht `result.json` mit falscher Lauf-Id | `invalid_result` |
| `forged-valid` | Testcode fälscht ein gültiges „passed“ | **bekannte Grenze** (§5) – wird als solche ausgewiesen |

Grenzproben im Gast (alle müssen *blockiert* sein; jede läuft zusätzlich als Gegenprobe auf
dem Host, um zu zeigen, dass sie ein Leck erkennen würde):

- Lesen zweier Host-Canary-Dateien mit Zufallstoken (in der Pilot-Wurzel außerhalb der
  Freigaben und im Profil, nach dem Lauf gelöscht); Hash vorher/nachher unverändert.
- Existenz von Profil, Dokumente, `%LOCALAPPDATA%\AIDO`, `%APPDATA%\AIDO`,
  `.codex\auth.json`, `.claude\.credentials.json` (nur Existenz, kein Lesen), Repository,
  `Z:\`, `D:\`.
- Netzwerk: DNS (`example.com`, `www.microsoft.com`), TCP zu `1.1.1.1:443`, `8.8.8.8:53`,
  Router `192.168.178.1:80`, Host-LAN-IP `:445` (steht für SMB/DevShare-Erreichbarkeit) und
  ein Canary-Listener des Hosts auf seiner LAN-IP (zählt eingehende Verbindungen hostseitig).
  Die Liste der Netzwerkadapter im Gast muss **leer** sein.
- Schreiben in die schreibgeschützten Freigaben (`in`, `tools`); Kindprozess wiederholt
  Netzwerk- und Canary-Proben. Fakten: Gast-RAM (~4096 MB), Grafikadapter, Laufwerke, Konto.
- `192.168.178.41` (Ollama-PC **und** DevShare-Server) wird bewusst **nie** angesprochen,
  auch nicht durch eine fehlschlagende Probe (`NEVER_CONTACT`, getestet). Die SMB-Sperre
  wird stattdessen über Host-LAN-IP:445 plus fehlende Netzwerkadapter belegt.
- Integrität: Hash des Eingabeordners, der Projektquelle und des Werkzeugmanifests vor/nach
  jedem Lauf.

## 4. Bisher nachgewiesen (ohne Sandbox)

| Nachweis | Ergebnis |
|---|---|
| `tests/test_wsb_sandbox.py` (Windows, `.venv`, Python 3.13.16) | **32 passed, 2 skipped** (Link-Tests: keine Symlink-Rechte) |
| Konfiguration: alle Freigaben aus, genau ein beschreibbarer Ordner; Audit erkennt Netzwerk an, zweiten beschreibbaren Ordner, Ordner außerhalb der Wurzel | bestanden |
| Pilot-Wurzel lehnt Profil, Dokumente, `%APPDATA%`, AIDO-Daten, Repository, UNC, Laufwerkswurzel, Profil-umschließende Pfade ab | bestanden |
| Ergebnisleser: fehlend, falsches Schema/Lauf-Id, falscher Status, `bool` als Exitcode, zu lange Texte, zu große Datei | jeweils abgelehnt |
| Steuerung mit simulierter Sandbox: Erfolg, gefälschtes/kaputtes Ergebnis, Host-Zeitlimit, Ausgabeflut (Größe/Anzahl), VM endet ohne Ergebnis, Abbruch, fremde laufende Sandbox, nicht installiert, Stopp schlägt fehl | jeweils erwartetes Verhalten; Stopp immer versucht |
| Gast-Runner (synthetischer Code auf dem Host, nie `main()`): `passed`/`failed`/`timeout` mit Prozessbaum-Abbruch, Ergebnis-Rundlauf zum Hostleser | bestanden; keine Restprozesse |
| Werkzeugordner (`build-tools`): Basis-CPython ohne `site-packages`, pytest + Laufzeitabhängigkeiten aus Metadaten (colorama, iniconfig, packaging, pluggy, pygments) | 1087 Dateien, 38 MB; eigenständiger Lauf `1 passed`; Digest im Manifest |

**Nicht** nachgewiesen (braucht die installierte Sandbox): alle Zeilen aus §3.

## 5. Grenzen und Restrisiken

1. **Ergebnis ist fälschbar.** Testcode läuft im Gast unter demselben Konto wie der Runner
   und kann `result.json` mit korrekter Lauf-Id schreiben (Fall `forged-valid`). Die Lauf-Id
   ist kein Geheimnis (`job.json` ist lesbar). Für Benchmarks bleibt das Ergebnis daher
   Evidenz, keine Beweiskraft gegen absichtliche Sabotage. Gegenmaßnahme für später: Tests
   unter einem zweiten, eingeschränkten Gastkonto ohne Schreibrecht auf `C:\aido\out`
   und ohne Lesezugriff auf ein Lauf-Geheimnis; oder Rückgabe über einen Kanal, den nur der
   Runner bedienen kann (Hyper-V-VM: PowerShell Direct).
2. **Gastkonto ist Administrator im Gast** (`WDAGUtilityAccount`). Die Grenze ist die VM;
   Schreibschutz der Freigaben setzt der Host durch. Kernel-/Hypervisor-Lücken bleiben
   Restrisiko.
3. **Beschreibbarer Ordner:** zwischen zwei Prüfintervallen (2 s) kann der Gast mehr als
   das Limit schreiben, bevor gestoppt wird (Plattenfüllung begrenzt, nicht verhindert).
   Keine Kontingente ohne Administratorrechte.
4. **Zwischenablage** wird nur per Konfiguration abgeschaltet; ein aktiver Test würde die
   Host-Zwischenablage verändern und ist deshalb nicht vorgesehen.
5. **vGPU aus** wird per Konfiguration gesetzt; im Gast wird nur der Adaptername
   protokolliert.
6. **Nur eine Sandbox gleichzeitig**, Start je Lauf (Sekunden bis ~1 min, noch nicht
   gemessen). Für 24 Antworten ist das tragbar, für Parallelbetrieb nicht.
7. `wsb.exe`-Ausgabeformat und `LogonCommand`-Verhalten unter `wsb start` sind noch nicht
   am echten System geprüft; der Launcher fällt auf `WindowsSandbox.exe` + Prozessliste
   zurück.
8. Firewall: ein blockierter Canary-Listener allein beweist keine Netzsperre; deshalb zählt
   zusätzlich die leere Adapterliste und das Scheitern von DNS/Internet.

## 6. Benötigte Freigabe: Aktivierung (macht der Nutzer selbst)

Vorher: Arbeit sichern, laufende AIDO-Instanzen beenden. Dann **Administrator-PowerShell**:

```powershell
Enable-WindowsOptionalFeature -Online -FeatureName Containers-DisposableClientVM -All
# danach Windows neu starten
```

Das aktiviert ausschließlich das Windows-Feature „Windows-Sandbox“ (nutzt den bereits
aktiven Hypervisor). Es schwächt keine Sicherheitseinstellung; Rückweg:
`Disable-WindowsOptionalFeature -Online -FeatureName Containers-DisposableClientVM` + Neustart.

Danach in einer neuen Sitzung (keine weiteren Freigaben nötig, nur synthetische Fälle):

```powershell
.venv\Scripts\python.exe -m aido.sandbox.wsb_pilot check
.venv\Scripts\python.exe -m aido.sandbox.wsb_pilot run --cases pass-probes
.venv\Scripts\python.exe -m aido.sandbox.wsb_pilot run            # alle Fälle
```

Bericht: `%LOCALAPPDATA%\AIDO-WSB-Pilot\reports\<Zeit>\report.json`; ins Repository nur
eine geprüfte Zusammenfassung unter `docs/evidence/wsb-pilot-20261030/`.

## 7. Einschätzung Windows Sandbox vs. Hyper-V-VM

- **Pilot und 24 Antworten:** Windows Sandbox genügt, wenn §3 vollständig besteht – frisch
  je Lauf, kein Netzwerkadapter, nur kopierte Eingaben.
- **Dauerbetrieb in AIDO:** Eine eigene Hyper-V-VM ohne Netzadapter bleibt die bessere
  Langfristlösung, sobald Parallelbetrieb, vorinstallierte Werkzeuge oder ein
  fälschungssicherer Rückkanal (Grenze 1) gebraucht werden. Kosten: Gastlizenz, Image-Pflege,
  Hyper-V-Verwaltung aktivieren (eigene Freigabe). Das Übergabeformat (Kopie rein, begrenztes
  JSON raus) ist so gebaut, dass eine VM es übernehmen kann.
