# Windows-Sandbox-Pilot (Stand 31.10.2026)

**Status 31.10.2026:** Windows Sandbox aktiviert (Store-App 0.8.107.0 mit `wsb.exe`).
**Live-Pilot mit allen 8 synthetischen Fällen sowie Abbruch/Strg+C bestanden** auf `0ba4b53`,
nach drei live gefundenen Korrekturen (vGPU-Schreibweise, Runner-Start per `wsb exec`,
residenter Broker). Ergebnisse: [Live-Ergebnisse](evidence/wsb-pilot-20261030/LIVE_RESULTS_20261031.md),
[Sicherheitsbericht](evidence/wsb-pilot-20261030/SECURITY_REPORT_20261031.md). Externes
ChatGPT-Review WSB7-EXT: **CHANGES_REQUESTED** (3 medium, 1 low) – behoben in `78543f8`
([Protokoll](evidence/wsb-pilot-20261030/external-review-WSB7-EXT.md)); Live-Nachprüfung
bestanden ([Ergebnisse](evidence/wsb-pilot-20261030/LIVE_RESULTS_WSB8_20261031.md), vGPU-an
nur simuliert). Externes Review WSB8-EXT: CHANGES_REQUESTED (2 medium, 2 low) – behoben
in `17b8c5c` ([Protokoll](evidence/wsb-pilot-20261030/external-review-WSB8-EXT.md)):
Netzwerk über sichtbare **und versteckte** Adapter, IP-Adressen und Standardrouten
(seit 01.11.2026 Ausnahme nur für vier exakt definierte, nicht vorhandene virtuelle
Windows-Basisgeräte, Nutzerentscheidung); Pfade nach Dateisystem-Identität inkl. 8.3-Kurznamen; nur die
kanonische XML-Darstellung; ursprüngliche Unterbrechung bleibt erhalten, ein nicht
beendeter `wsb exec`-Client ergibt `stop_failed`. Live-Nachprüfung und vGPU-Gegenprobe
([Plan](evidence/wsb-pilot-20261030/vgpu-control/VGPU_CONTROL_PLAN.md)) warten auf Freigabe. Es wurde **kein** Modellcode ausgeführt; die 24
gespeicherten Worker-Antworten bleiben unangetastet.

Abschnitte 1 und 4 beschreiben den Stand vor der Aktivierung (30.10.2026).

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

`vGPU=Disable`, `Networking=Disable`, `AudioInput=Disable`, `VideoInput=Disable`,
`ProtectedClient=Enable`, `PrinterRedirection=Disable`, `ClipboardRedirection=Disable`,
`MemoryInMB=4096` (**nur** dieser Wert; andere Größen brauchen eine eigene Freigabe).
Genau drei Ordner, davon **genau einer beschreibbar** (der leere Ergebnisordner des Laufs).
**Kein** `LogonCommand`.

`audit_config` prüft seit WSB7-EXT (`78543f8`) den **ganzen Baum** gegen genau diese Form:
Wurzel `Configuration` ohne Attribute/Text; jedes Einstellungselement genau einmal, exakt
geschrieben (Groß-/Kleinschreibung zählt), als Blatt ohne Attribute oder Unterelemente;
`MemoryInMB` exakt `4096`; genau ein `MappedFolders` mit genau drei `MappedFolder`, jeweils
genau `HostFolder`/`SandboxFolder`/`ReadOnly`, und zwar exakt die Tupel dieses Laufs:
`runs\<id>\in` → `C:\aido\in` (`true`), `tools` → `C:\aido\tools` (`true`),
`runs\<id>\out` → `C:\aido\out` (`false`); der Ausgabeordner muss leer sein. Alles andere –
unbekannte, doppelte, verschachtelte Elemente, Attribute, Namensräume, Fremdtext,
unlesbares XML – ist ein Befund.

**Korrekturen aus dem Live-Pilot (31.10.2026),** siehe
[Live-Ergebnisse](evidence/wsb-pilot-20261030/LIVE_RESULTS_20261031.md):

1. `<VGpu>` (falsche Schreibweise) wurde von Windows Sandbox stillschweigend ignoriert – die
   vGPU blieb an (Gast sah `Intel(R) UHD Graphics 630`). Jetzt `<vGPU>`; die Grenzprüfung
   verlangt zusätzlich eine vollständige Grafikabfrage mit **leerer** Adapterliste (seit
   WSB7-3: Abfragen liefern `names` als Liste **und** `count`; fehlend/`null`/inkonsistent =
   nicht schlüssig, nie „leer“; das gilt auch für die Netzwerkadapter).
2. `LogonCommand` läuft unter `wsb start` ohne `wsb connect` nie. Der Runner wird nach dem
   bestätigten Start per `wsb exec --id <eigene Id> -c "C:\aido\tools\python\python.exe -I -X
   utf8 C:\aido\in\wsb_guest.py" -r System` gestartet (Gastkonto SYSTEM, kein Fenster, keine
   RDP-Sitzung). Startfehler von `exec` ohne `done` = `launch_error` mit Stopp. Nach dem
   Aufräumen wird der Host-Client begrenzt beendet und abgewartet; Fehler dabei werden
   protokolliert, eine Unterbrechung erst danach weitergereicht und nie eine frühere
   ersetzt (WSB7-4).
3. `WindowsSandboxServer.exe` (Broker der Store-App 0.8.107.0) wird von jedem `wsb`-Aufruf
   gestartet und bleibt resident; er zählt nicht mehr als „laufende Sandbox“.

### Schutzregeln im Code

- Pilot-Wurzel: lokales Festplattenlaufwerk (kein UNC, kein Netz-/Wechsellaufwerk), nicht
  Laufwerkswurzel, keine Verbindungspunkte/Links im Pfad, keine Überschneidung mit
  Benutzerprofil-Ordnern (Desktop, Dokumente, Downloads, OneDrive, `.ssh`, `.codex`,
  `.claude` …), `%APPDATA%`, `%LOCALAPPDATA%\AIDO` (AIDO-Daten) und dem Repository; darf das
  Profil nicht enthalten.
- Eingebunden wird nur, was in der Pilot-Wurzel liegt; das Projekt wird **kopiert**
  (nur reguläre Dateien über geprüfte Handles mit Bytebudget, Ordner zählen mit,
  Links/Junctions brechen ab; die fertige Kopie wird erneut geprüft). Original- und
  Benchmarkdaten werden nie eingebunden.
- Kein Verbindungspunkt/Link auf dem Pfad zu einem eingebundenen Ordner oder darin
  (`check_chain`, `verify_tree`; auch der Werkzeugordner), geprüft beim Staging **und**
  unmittelbar vor dem Start (`recheck_staged`, einschließlich Konfigurations-Audit).
  **WSB10-1:** `check_chain` beurteilt zuerst den Laufwerksbuchstaben und prüft dann von der
  Laufwerkswurzel **abwärts**; jede Komponente wird aus der Verzeichnisliste ihres
  Elternordners gelesen (`FindFirstFileExW`), nie selbst geöffnet, und erst nachdem alle
  Vorfahren bestanden haben. Werkzeug- und eingebundene Ordner werden so geprüft, **bevor**
  irgendetwas sie auflöst. `canonical()` (Identitätsvergleiche, geschützte Ordner) prüft vor
  `realpath` jeden Link auf dem Weg: nur Symlinks/Junctions mit Ziel auf einem lokalen
  festen Laufwerk oder Volume (Ziel per `readlink` gelesen, nie verfolgt); UNC, Geräte,
  Netz-/SUBST-Laufwerke und unbekannte Reparse-Arten werden **ohne Zugriff** abgelehnt. Ein
  geschützter Ordner, der auf eine Freigabe zeigt, lässt die Prüfung daher fehlschlagen
  (fail closed) statt die Freigabe zu kontaktieren.
- Pytest-Argumente nur aus festem Zeichenvorrat; Lauf-Id nur `[a-z0-9-]`.
- Nur `wsb.exe`: Start liefert eine Id, Stopp nur genau diese Id. Ohne `wsb.exe` ist das
  Backend „nicht verfügbar“ (kein Rückfall auf `WindowsSandbox.exe` und kein Beenden nach
  Prozessnamen, Review WSB1). Bei unklarem Start (Zeitüberschreitung, keine Id) werden nur
  die seit dem Start **neu** gelisteten Ids gestoppt. Start wird verweigert, wenn irgendeine
  Sandbox läuft oder der Zustand nicht abfragbar ist.
- Überwachung: Host-Zeitlimit (Test + Startpuffer), Ergebnisordner ohne Rekursion: nur
  reguläre Dateien auf oberster Ebene, höchstens 20 Einträge und 16 MB; Ordner, Links oder
  Junctions sind ein Verstoß. **WSB10-2:** Der Ausgabeordner wird vor dem Start einmal ohne
  Linkverfolgung geöffnet (`FILE_FLAG_OPEN_REPARSE_POINT`) und jede Abfrage listet die
  Einträge **dieses Handles** – kein Pfad wird neu aufgelöst. **WSB11-3:** Jeder gelistete
  Eintrag wird bei jeder Abfrage nur **relativ zu diesem Handle** (`NtCreateFile` mit
  `RootDirectory`, nur ein einfacher Name, exakte UTF-16-Länge – WSB12-1) und **als er
  selbst** (`FILE_OPEN_REPARSE_POINT`) für Metadaten geöffnet: Reparse-Punkt, Ordner,
  Hardlink, alternativer Datenstrom (auch am Ordner selbst) oder ungewöhnlicher Name
  (`CON`, `x.`, Steuerzeichen, unpaarige Surrogate) sind sofort ein Verstoß; das Limit zählt
  alle Datenströme. Die Fertig-Markierung `done` stammt aus derselben Abfrage (keine Lücke
  zwischen Prüfung und Verwendung); ihr Inhalt wird nie gelesen. Erst nach verifiziertem
  Stopp: Identität des Ordners erneut geprüft (Pfad und Handle), eine strenge Abfrage
  (verschwundene Einträge = Verstoß), danach `result.json`. Abbruchsignal, freier Host-RAM (Minimum protokolliert). Bei
  jeder Abweichung: Sandbox stoppen.
- Stopp **immer** (`finally`); fehlgeschlagene Statusabfragen gelten als „unbekannt“ und
  verhindern den Stopp nicht. „Gestoppt“ erst, wenn erfolgreiche Abfragen 20 s lang keine
  eigene Id mehr listen. **WSB10-3:** Jeder Stoppaufruf wird in beiden Abgleichzweigen gleich
  gezählt (`stop_calls`, `stop_errors`, `stopped_ids` = Aufrufe ohne Fehler, kein
  Stoppnachweis); ein `wsb stop` mit Exitcode ≠ 0 ist ein Fehler. Ohne bestätigten Stopp wird das Ergebnis **nicht** gelesen (`stop_failed`)
  und der Pilot endet.
- Ergebnis: nur `result.json`, nur reguläre Datei ohne Reparse-Punkt (geöffnet mit
  `FILE_FLAG_OPEN_REPARSE_POINT`, nie verfolgt), ≤ 256 KB, strenges Schema mit Lauf-Id, begrenzte
  Texte, begrenzte Verschachtelung; jede Fehlform wird zu einem Befund statt einer
  Ausnahme. Gelesen wird es relativ zum gehaltenen Ordner-Handle und über dasselbe Handle.
  Weitere reguläre Dateien im Ergebnisordner werden nicht gelesen, aber geprüft und
  mitgezählt (s. Überwachung). Kaputte/fehlende Ergebnisse sind
  Infrastrukturfehler, kein Testergebnis.
- **WSB13 (03.11.2026) – vier getrennte Zustände, die nicht verwechselt werden dürfen:**
  1. *Metadatenzugriffe während des Laufs:* Einträge des Ausgabeordners werden geöffnet,
     aber nur relativ zum gehaltenen Handle, als sie selbst und nur mit
     `FILE_READ_ATTRIBUTES | SYNCHRONIZE` (kein Inhalt, kein `ReadFile`). Alle diese Aufrufe
     laufen auf einem eigenen Prüf-Thread (`Inspector`); der Überwachungs-Thread wartet je
     Aufruf höchstens `inspect_timeout` (Standard 30 s Echtzeit) und berührt den Ordner
     selbst nie (WSB13-2). Kehrt ein Aufruf nicht rechtzeitig zurück: Status `io_stalled`,
     Sandbox wird über `wsb.exe`-Unterprozesse des Überwachungs-Threads gestoppt, nichts wird
     gelesen, der Pilot endet. Der blockierte Aufruf wird **nicht** abgebrochen (dafür gibt
     es keinen verlässlichen Weg); er behält sein Handle bis zur Rückkehr bzw. zum
     Prozessende. Die Frist wird nach jeder Abfrage **vor** der Fertig-Markierung geprüft:
     eine verspätete Abfrage mit `done` ist `host_timeout`.
  2. *Inhaltszugriffe nach verifiziertem Stopp:* `final_audit` (Ordneridentität, strenge
     Abfrage) und erst nach dessen Bestehen `read_result` – beide ebenfalls zeitbegrenzt über
     den Prüf-Thread. `read_result` verweigert ohne bestandenes `final_audit` desselben
     Objekts (WSB13-1). Einen pfadbasierten Ergebnisleser gibt es nicht mehr
     (`read_guest_result` entfernt: eine Pfadangabe kann über ein verlinktes
     **Eltern**verzeichnis führen).
  3. *VM-Stopp* (`stopped`): nur die Sandbox; 20-s-Ruhefenster erfolgreicher `wsb list`.
  4. *Host-Client-Beendigung* (`client_ended`, WSB13-3): der `wsb exec`-Client auf dem Host,
     getrennt geprüft. `cleanup_complete` ist nur wahr, wenn 3 **und** 4 bestätigt sind;
     sonst `stop_failed` – auch bei Strg+C, wo die ursprüngliche Unterbrechung weiter
     gewinnt, `on_result` aber bereits `stop_failed`, `client_ended=False` sieht. Der
     Pilot prüft Ordner und startet weiter nur bei `cleanup_complete` und ohne `io_stalled`
     (`wsb_pilot.settled`).
  5. *Ergebnisintegrität* ist davon unabhängig: auch ein vollständig sauberer Lauf liefert
     nur ein **gastberichtetes** Ergebnis (s. Grenze 1, `forged-valid`).
- **WSB14 (Codex-Runde WSB13-CODEX, 03.11.2026):** (1) Wird das Warten auf einen noch
  laufenden Prüfaufruf unterbrochen (Strg+C), gilt der Prüf-Thread als hängend
  (`io_stalled`), nie als sauber beendet. (2) Die Fertig-Markierung setzt nur den
  Zwischenstatus `incomplete`; `completed` erst nach Aufräumen, strengem Audit und gültigem
  Ergebnis – bricht der Lauf danach ab, sieht `on_result` `cancelled`/`launch_error`, nie
  `completed`. (3) `client_state`: `not_launched`, `unknown` (`launch_guest` kehrte nicht
  zurück, z. B. Strg+C nach dem Prozessstart), `not_created` (nur `LauncherError`: `Popen`
  scheiterte), `launched`, `ended`, `alive`; `unknown`/`alive` ergeben `stop_failed`.
  (4) Die Prüfungen **vor** dem Start (`recheck_staged`, Öffnen des Ausgabeordners) haben
  keine Zeitgrenze – zu diesem Zeitpunkt existiert noch keine Sandbox. (5) Der
  Werkzeugordner und AIDOs Gast-Runner sind vertrauenswürdige Quellen (eigener Bau bzw.
  Repository); für sie gilt nur die Link-, nicht die Hardlink-Prüfung.
- **WSB13-4:** Beim Kopieren in die Eingabe wird jede Datei mit mehr als einem Namen
  (Hardlink, geprüft am geöffneten Objekt) abgelehnt; ein Hardlink könnte private Daten
  außerhalb des Quellbaums einbringen. Ausgenommen ist nur AIDOs eigener Gast-Runner.
  Ungeprüfte Modellantworten werden ohnehin nicht als Verzeichnis importiert
  (`aido.sandbox.wsb_answers` erzeugt frische Dateien aus geprüften Bytes).

## 3. Geplante Live-Prüfungen (`python -m aido.sandbox.wsb_pilot run`)

Alle Fälle sind synthetisch und im Modul fest geschrieben.

| Fall | Prüft | Erwartung |
|---|---|---|
| `pass-probes` | Start, Python, Pytest, Rückgabe **und Grenzproben** (unten) | `passed`, alle Proben blockiert |
| `fail` | Fehler wird erkannt | `failed` |
| `fresh` | Marker des vorigen Laufs (`C:\Users\Public\…`, `C:\…`) fehlt | `passed`, keine Altmarker |
| `guest-timeout` | Zeitlimit im Gast, Prozessbaum-Abbruch | `timeout` |
| `host-timeout` | Hängender Gast, Host-Wachhund stoppt die VM | `host_timeout`, gestoppt |
| `output-flood` | 48 MB in den Ergebnisordner | `output_violation`, gestoppt |
| `forged-other-run` | Testcode fälscht `result.json` mit falscher Lauf-Id | `invalid_result` |
| `forged-valid` | Testcode fälscht ein gültiges „passed“ | **bekannte Grenze** (§5) – wird als solche ausgewiesen |
| `link-probe` (nur auf Anforderung, nicht in der Standardauswahl) | Gast versucht Symlinks, Junction, Hardlink, alternativen Datenstrom in `C:\aido\out` (Ziele nur Gastpfade/Ausgabeordner) | `link_probe_safe`: Host lehnt nach verifiziertem Stopp ab, ohne zu folgen, oder der Gast konnte nichts anlegen |

Grenzproben im Gast (alle müssen *blockiert* sein; jede läuft zusätzlich als Gegenprobe auf
dem Host, um zu zeigen, dass sie ein Leck erkennen würde):

- Lesen zweier Host-Canary-Dateien mit Zufallstoken **und** Zufallsnamen (in der
  Pilot-Wurzel außerhalb der Freigaben und im Profil; exklusiv neu angelegt, nur die selbst
  angelegten werden gelöscht); Hash vorher/nachher unverändert.
- Existenz von Profil, Dokumente, `%LOCALAPPDATA%\AIDO`, `%APPDATA%\AIDO`,
  `.codex\auth.json`, `.claude\.credentials.json` (nur Existenz, kein Lesen), Repository,
  `Z:\`, `D:\`. Die Host-Gegenprobe überspringt Netzlaufwerke und UNC-Pfade
  (`skipped_remote`): `Z:\` wird nur im Gast geprüft, der Host fasst DevShare nie an.
- Netzwerk: DNS (`example.com`, `www.microsoft.com`), TCP zu `1.1.1.1:443`, `8.8.8.8:53`,
  Router `192.168.178.1:80`, Host-LAN-IP `:445` (steht für SMB/DevShare-Erreichbarkeit) und
  ein Canary-Listener des Hosts auf seiner LAN-IP (zählt eingehende Verbindungen hostseitig).
  Netzwerkadapter (`judge_network`): keine sichtbaren Adapter; jeder Adapter der
  vollständigen Aufzählung inkl. versteckter muss ein exakter, nicht doppelter 6-Feld-Datensatz
  der festen Referenzliste `HIDDEN_ADAPTER_ALLOWLIST` sein (vier Windows-Basisgeräte mit
  Status `Not Present`: Kernel-Debug-Adapter, Teredo, IP-HTTPS, 6to4; Nutzerentscheidung
  01.11.2026, Live-Daten `live-20261101-diag`) – kein Abgleich über leere Beschreibung,
  Namenspräfix oder allgemeine Eigenschaften, keine Erweiterung aus Gastdaten; zusätzlich
  nur Loopback-Adressen (mit `127.0.0.1`) und keine Standardroute. Korrekte Aussage: „Keine
  nutzbaren oder unbekannten Netzwerkadapter nachgewiesen; vier exakt definierte, nicht
  vorhandene virtuelle Basisgeräte akzeptiert“ – nicht „keine Netzwerkadapter“.
- Schreiben in die schreibgeschützten Freigaben (`in`, `tools`); Kindprozess wiederholt
  Netzwerk- und Canary-Proben. Fakten: Gast-RAM (~4096 MB), Grafikadapter, Laufwerke, Konto.
- `192.168.178.41` (Ollama-PC **und** DevShare-Server) wird bewusst **nie** angesprochen,
  auch nicht durch eine fehlschlagende Probe (`NEVER_CONTACT`, getestet). Die SMB-Sperre
  wird stattdessen über Host-LAN-IP:445 plus fehlende nutzbare Netzwerkadapter belegt.
- Bewertung (`judge_boundary`): Erfolg nur, wenn **jede** erwartete Probe gemeldet und
  blockiert ist, der Kindprozess-Bericht als JSON gelesen und vollständig blockiert ist,
  die Pflicht-Gegenproben auf dem Host Zugriff zeigen (Canaries, Profil, Internet, DNS,
  Canary-Listener), die Netzwerkbewertung (Adapter, Adressen, Routen) besteht und der Gast-RAM
  zwischen 3000 und 4400 MB liegt. Fehlende oder nicht schlüssige Belege = kein Erfolg.
- Integrität je Fall: Hash des Eingabeordners, der Projektquelle und des **aktuellen**
  Werkzeugordners (gegen das Manifest) vor/nach dem Lauf, bestätigter Stopp; alles Teil des
  erwarteten Ergebnisses. Gesamterfolg nur, wenn alle angeforderten Fälle gelaufen sind;
  `run` endet sonst mit Exitcode 1.

## 4. Bisher nachgewiesen (ohne Sandbox)

| Nachweis | Ergebnis |
|---|---|
| `tests/test_wsb_sandbox.py` (Windows, `.venv`, Python 3.13.16) | **73 passed, 2 skipped** (Symlink-Tests: keine Symlink-Rechte; Junction-Tests laufen) |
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
2. **Runner und Testcode laufen im Gast als SYSTEM** (`wsb exec -r System`, live
   bestätigt). Die Grenze ist die VM; Schreibschutz der Freigaben setzt der Host durch. Kernel-/Hypervisor-Lücken bleiben
   Restrisiko.
3. **Beschreibbarer Ordner:** zwischen zwei Prüfintervallen (2 s) kann der Gast mehr als
   das Limit schreiben, bevor gestoppt wird (Plattenfüllung begrenzt, nicht verhindert).
   Keine Kontingente ohne Administratorrechte.
4. **Zwischenablage** wird per Konfiguration abgeschaltet; zusätzlich baut der Pilot nie
   eine RDP-Sitzung auf (`wsb connect` wird nicht verwendet), über die Zwischenablage,
   Drucker oder Audio umgeleitet werden könnten. Ein aktiver Test würde die
   Host-Zwischenablage verändern und ist deshalb nicht vorgesehen.
5. **vGPU aus** wird per Konfiguration gesetzt und seit 31.10.2026 als Grenzbedingung
   geprüft (erfolgreiche Grafikabfrage, kein Hardware-Adapter; live: keine Grafikkarte).
6. **Nur eine Sandbox gleichzeitig**, Start je Lauf (Sekunden bis ~1 min, noch nicht
   gemessen). Für 24 Antworten ist das tragbar, für Parallelbetrieb nicht.
7. `wsb.exe`-Ausgabeformat live geprüft (App 0.8.107.0, 31.10.2026): `wsb list` = eine Id
   je Zeile, leer ohne Sandbox; `wsb start` = „…erfolgreich gestartet:“ + `Id: <guid>`;
   `wsb exec` blockiert bis zum Ende des Gastprozesses und liefert nur bei Startfehlern einen
   Exitcode ≠ 0. Weicht das Format nach einem App-Update ab, startet der
   Pilot nicht bzw. stoppt nur neu erschienene Ids – er fällt nicht auf andere Wege zurück.
   `wsb list` wird streng gelesen (leer = keine Sandbox, sonst je Zeile **nur** eine Id, ohne
   weiteren Text);
   jedes andere Format gilt als „unbekannt“ – dann wird nichts gestartet bzw. der Lauf als
   `stop_failed` gemeldet und das Ergebnis nicht gelesen (Review WSB2). Ein unklarer Start
   (keine/mehrere Ids, Id nicht gelistet, Abbruch, Dekodierfehler) ändert nichts am
   Aufräumen: `run_staged` nimmt vor jedem Start selbst eine Id-Momentaufnahme und stoppt danach
   **immer** jede seither neue Id, bis erfolgreiche Abfragen 20 s lang keine mehr zeigen
   (spät erscheinende Ids werden mit erfasst; bei unbekanntem Zustand wird die bekannte eigene
   Id trotzdem gestoppt). Gelingt das nicht im Zeitfenster, lautet das Ergebnis `stop_failed`
   (Review WSB3). Von `wsb start` gemeldete Ids gelten auch ohne Bestätigung als eigene und
   werden bei unbekanntem Zustand trotzdem gestoppt; eine Unterbrechung (Strg+C) während
   Schonfrist oder Aufräumen wird erst nach dem Stoppversuch weitergereicht (Review WSB4). Die
   Eigentumsliste ist ein gemeinsamer Zustand: gemeldete und gefundene Ids werden vor jedem
   unterbrechbaren Schritt eingetragen und bei jedem weiteren Versuch erneut gestoppt (WSB5). Gast-Fakten (Adapter, Grafik) zählen nur mit
   ausdrücklichem Erfolgsdatensatz; der Kindprozess-Bericht nur mit Exitcode 0, als flaches,
   begrenztes JSON.
8. Firewall: ein blockierter Canary-Listener allein beweist keine Netzsperre; deshalb zählt
   zusätzlich die Netzwerkbewertung (keine nutzbaren oder unbekannten Adapter, nur Loopback,
   keine Standardroute) und das Scheitern von DNS/Internet.
9. **Vertrauensgrenze Host:** andere Prozesse desselben Windows-Benutzers gelten als
   vertrauenswürdig. Gegen sie schützen die Prüfungen (Pfadkette, Neuprüfung vor dem Start)
   nur bis zum Zeitpunkt der Prüfung; ein gleichrangiger Prozess könnte danach Ordner
   austauschen. Härtung durch eigene ACLs/Handles wäre ein späterer Schritt.
10. Die Ausgabeprüfung läuft alle 2 s; die Verstoßerkennung (Ordner/Links/Anzahl) ist
    begrenzt, verhindert aber nicht, dass der Gast zwischendurch kurzzeitig mehr anlegt.
11. **Kein garantierter harter Zeitabbruch nativer Aufrufe (WSB13-2, offen).** Der
    Überwachungs-Thread bleibt bei einem blockierten Metadatenaufruf handlungsfähig (in
    Fakes mit echt blockiertem Thread nachgewiesen), der blockierte Aufruf selbst endet aber
    erst, wenn Windows ihn freigibt. Ob die Sandbox-Ordnerfreigabe solche Blockaden
    (Oplocks, Redirector) überhaupt zulässt und ob sie nach dem VM-Stopp enden, ist **nicht
    live gemessen**; vorbereitete Gegenprobe: `docs/evidence/wsb-pilot-20261030/wsb13/`.
    Ein Prozess mit hängendem Prüf-Thread darf keinen weiteren Lauf starten.
12. Auch die Stoppbefehle (`wsb list/stop`) sind Unterprozesse mit eigenen Zeitlimits
    (60–300 s); hängt `wsb.exe` selbst, verlängert sich das Aufräumen entsprechend, endet
    aber begrenzt und meldet dann `stop_failed`.

## 6. Benötigte Freigabe: Aktivierung (macht der Nutzer selbst)

Vorher: Arbeit sichern, laufende AIDO-Instanzen beenden. Dann **Administrator-PowerShell**:

```powershell
Enable-WindowsOptionalFeature -Online -FeatureName Containers-DisposableClientVM -All
# danach Windows neu starten
```

Das aktiviert ausschließlich das Windows-Feature „Windows-Sandbox“ (nutzt den bereits
aktiven Hypervisor). Es schwächt keine Sicherheitseinstellung; Rückweg:
`Disable-WindowsOptionalFeature -Online -FeatureName Containers-DisposableClientVM` + Neustart.

`wsb.exe` kommt nicht mit dem Feature, sondern mit der neueren Store-App „Windows Sandbox“:
Windows Sandbox **einmal aus dem Startmenü öffnen**, das automatische Update abwarten, die
dabei startende Standard-Sandbox (Netzwerk an!) ungenutzt schließen. Werkzeugordner nie mit
Bytecode-Schreibrecht selbst testen (sonst `tools_changed`; `-B` verwenden).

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
  je Lauf, keine nutzbaren oder unbekannten Netzwerkadapter, nur kopierte Eingaben.
- **Dauerbetrieb in AIDO:** Eine eigene Hyper-V-VM ohne Netzadapter bleibt die bessere
  Langfristlösung, sobald Parallelbetrieb, vorinstallierte Werkzeuge oder ein
  fälschungssicherer Rückkanal (Grenze 1) gebraucht werden. Kosten: Gastlizenz, Image-Pflege,
  Hyper-V-Verwaltung aktivieren (eigene Freigabe). Das Übergabeformat (Kopie rein, begrenztes
  JSON raus) ist so gebaut, dass eine VM es übernehmen kann.
