# Windows-Sandbox-Pilot – erste Live-Diagnose nach WSB8-EXT (01.11.2026, 14:34 MEZ)

Nutzerfreigabe 01.11.2026: **nur** Schritt A (`wsb_pilot check`) und Schritt B (genau ein
`pass-probes`-Lauf) mit der restriktiven Konfiguration; temporäre Canary-Datei im Profil
erlaubt (Vor-/Nachzustand prüfen). **Ausnahmeliste bleibt unverändert (leer).** Keine weiteren
Läufe, keine 8 Fälle, kein Abbruch/Strg+C, keine vGPU-Gegenprobe.

Stand: HEAD `1220433` = Code `17b8c5c` (WSB8-Korrekturen) + nur Doku. Host Windows 11 Pro
(10.0.26200), Windows Sandbox App 0.8.107.0, `.venv` Python 3.13.16, Bash.
Rohdaten: [live-20261101-diag/](live-20261101-diag/) (Bericht = Kopie von
`%LOCALAPPDATA%\AIDO-WSB-Pilot\reports\20261101-133424\report.json`). Zeitstempel UTC
(`133424` = 14:34 MEZ).

> **Korrektur 02.11.2026 (WSB9-2):** `live-20261101-diag/01-check-pre-run.json` ist **kein
> gültiges JSON** (unmaskierte Backslashes) und keine Rohausgabe, sondern eine handschriftliche
> Mitschrift der `check`-Ausgabe mit manuellen Ergänzungen. Original unverändert erhalten;
> gekennzeichnete Transkription und Begründung:
> [01-check-pre-run.CORRECTION-WSB9-2.md](live-20261101-diag/01-check-pre-run.CORRECTION-WSB9-2.md).
> Der Pilotbericht `02-pass-probes-1220433.json` ist gültiges JSON und unverändert.

## Schritt A – Vorprüfung: bestanden

| Prüfung | Ergebnis |
|---|---|
| `check` (exit 0) | `available: true`, `windows_sandbox_exe: true`, `wsb.exe` vorhanden, `running_sandbox: false`, `tools_ready: true` |
| `wsb list` | leer |
| Prozesse | nur Broker `WindowsSandboxServer.exe` und `vmmemCmZygote` (Container-Manager, 8 K, unverändert vor/nach dem Lauf, PID 12260) – keine laufende Sandbox |
| Werkzeugordner | Digest `02561fb3…2547` = Manifest, 1087 Dateien |
| Konfiguration (offline gerendert) | `vGPU`, `Networking`, Audio, Video, Drucker, Zwischenablage `Disable`, `ProtectedClient Enable`, `MemoryInMB 4096`, genau 3 Freigaben (in ro, tools ro, out rw), kein `LogonCommand`, keine lexikalischen Probleme |
| Ausnahmeliste | `HIDDEN_ADAPTER_ALLOWLIST = []` |
| Canaries vorher | Profil `.aido-wsb-canary-*`: 0; `host-canary\`: 0 |

`vmmemCmZygote` war in früheren Protokollen nicht vermerkt; er gehört zum Container-Manager
und ist kein Sandbox-Gast (`wsb list` leer, 8 K Speicher).

## Schritt B – ein `pass-probes`-Lauf: **abgelehnt (wie erwartet)**, Sandbox gestoppt

`run --cases pass-probes` → exit 1, `all_as_expected: false`. Lauf 57,2 s, `status: completed`,
pytest im Gast `passed`, **`stopped: true`** (Ereignis `stopped and verified: none`).

**Einziger Ablehnungsgrund:** `network.checks.all_adapters_allowed = false`.

| Prüfung | Ergebnis |
|---|---|
| sichtbare Adapter (`Get-NetAdapter`) | `[]` (count 0) |
| alle Adapter inkl. versteckter (`-IncludeHidden`) | **4**, siehe unten |
| IP-Adressen | nur `::1`, `127.0.0.1` |
| Standardrouten (`0.0.0.0/0`, `::/0`) | `[]` |
| aktive Netzproben (1.1.1.1:443, 8.8.8.8:53, Router :80, Host-LAN :445, Canary-Listener) | alle `blocked` (`OSError 10051` – Netz nicht erreichbar) |
| DNS (`example.com`, `www.microsoft.com`) | `blocked` (`gaierror 11001`) |
| Kindprozess-Proben | alle 6 `blocked` |
| Host-Canary-Listener | 0 Verbindungen nach der Basislinie |
| Host-Pfade (9), Canary-Dateien (2) | alle `blocked` (`FileNotFoundError`) |
| Schreiben in in/tools-Freigabe | `blocked` (`PermissionError`) |
| Grafikadapter / PnP-Display-Geräte | `[]` / `[]` |
| Gast-RAM | 4094 MB |
| Host-Basislinie | alle Pflichtproben `allowed`; `host_path_exists_7` (`skipped_remote`) und `_8` (`blocked`) waren schon am 31.10. nicht schlüssig, keine Pflichtproben |
| Eingabe / Quelle / Werkzeuge | unverändert (`input_unchanged`, `source_unchanged`, `tools_unchanged` = true; Werkzeug-Digest nach dem Lauf = Manifest) |
| Konfiguration des Laufs | `03-rendered-config-pass-probes.wsb.xml`, bis auf die Lauf-ID identisch mit dem WSB8-Lauf vom 31.10.; vom Audit vor dem Start angenommen |

## Versteckte Netzwerkadapter im Gast

Rohantwort (`facts.raw.adapters_all`, rc 0, count 4), Felder
`Name|InterfaceDescription|Status|Hidden|Virtual|HardwareInterface`:

| Name | Beschreibung | Status | Hidden | Virtual | Hardware | Host-MediaType |
|---|---|---|---|---|---|---|
| `Ethernet (Kerneldebugger)` | `Microsoft Kernel Debug Network Adapter` | Not Present | True | True | False | 802.3 |
| `Teredo Tunneling Pseudo-Interface` | *(leer)* | Not Present | True | True | False | Tunnel |
| `Microsoft IP-HTTPS Platform Interface` | *(leer)* | Not Present | True | True | False | Tunnel |
| `6to4 Adapter` | *(leer)* | Not Present | True | True | False | Tunnel |

Der Host hat dieselben vier Einträge mit identischen Werten (ifIndex 19/12/7/2,
[04-host-hidden-adapters-comparison.txt](live-20261101-diag/04-host-hidden-adapters-comparison.txt));
die übrigen 14 Host-Adapter (WAN-Miniports, Wi-Fi Direct, Bluetooth, Hyper-V, physische NICs)
fehlen im Gast. Die vier stammen damit aus dem Basis-Image des Betriebssystems, nicht aus der
Sandbox-Netzanbindung.

### Bewertung (Analyse, keine Codeänderung)

- **Status `Not Present`:** Für keinen der vier ist ein PnP-Gerät instanziiert; sie haben keine
  Adresse (nur Loopback vorhanden) und tragen keine Route.
- **Teredo, IP-HTTPS, 6to4** sind IPv6-Übergangstunnel (reine Software). Sie kapseln IPv6 in
  IPv4/UDP/HTTPS und brauchen dafür eine bestehende IPv4-Verbindung mit Route (Teredo:
  UDP 3544 zu einem Teredo-Server; 6to4: öffentliche IPv4-Adresse; IP-HTTPS: HTTPS-Server,
  DirectAccess). Ohne Nicht-Loopback-Adresse und ohne Standardroute können sie keinen Verkehr
  transportieren. → harmlose Windows-interne Softwaregeräte.
- **Microsoft Kernel Debug Network Adapter (KDNET):** nur aktiv, wenn Kernel-Debugging über
  Netzwerk in der Startkonfiguration eingeschaltet ist (`bcdedit /debug on`,
  `/dbgsettings net`) und eine unterstützte NIC vorhanden ist, die KDNET mitbenutzt; es spricht
  nur mit einem Kernel-Debugger. Der Gast hat keine NIC (`Networking Disable`), und eine
  Änderung der Startkonfiguration wirkt erst nach Neustart. → im aktuellen Zustand harmlos,
  aber der sicherheitlich interessanteste der vier (theoretisch ein Kanal, falls künftig eine
  NIC vorhanden wäre); deshalb nur mit `Not Present` zulassen.
- **Unabhängige Belege für „kein nutzbares Netz“** waren in diesem Lauf alle positiv: keine
  sichtbaren Adapter, nur Loopback-Adressen, keine Standardroute, alle aktiven TCP-/DNS-Proben
  (auch aus dem Kindprozess) mit „Netz nicht erreichbar“ blockiert, Host-Listener ohne
  Verbindung.

### Vorgeschlagene Ausnahmeregel (**nicht umgesetzt**, Entscheidung des Nutzers)

Die heutige Prüfung `_allowed_hidden` vergleicht nur die **Beschreibung**. Drei der vier
Adapter haben eine **leere** Beschreibung; ein Eintrag `""` würde jeden versteckten Adapter
ohne Beschreibung zulassen – zu weit. Vorschlag deshalb:

1. Ausnahmeliste aus **vollständigen Datensätzen** (alle sechs Felder exakt), genau diese vier:
   `Ethernet (Kerneldebugger)|Microsoft Kernel Debug Network Adapter|Not Present|True|True|False`,
   `Teredo Tunneling Pseudo-Interface||Not Present|True|True|False`,
   `Microsoft IP-HTTPS Platform Interface||Not Present|True|True|False`,
   `6to4 Adapter||Not Present|True|True|False`.
2. Zusätzlich zwingend `Status == "Not Present"` (ein `Up`/`Disconnected`/`Disabled` desselben
   Adapters lehnt ab), weiterhin `Hidden True`, `Virtual True`, `HardwareInterface False`.
3. Jeder Eintrag höchstens einmal; jeder unbekannte Adapter lehnt weiterhin ab.
4. Alle übrigen Prüfungen bleiben unabhängig bestehen (keine sichtbaren Adapter, nur
   Loopback-Adressen mit `127.0.0.1`, keine Standardroute, alle aktiven Proben blockiert).
5. Negativtests: jedes Feld einzeln verändert, anderer Status, Duplikat, zusätzlicher
   unbekannter Adapter, leerer Name, nur Beschreibung passend.

**Warum das die Netzsicherheit nicht abschwächt:** Die Regel lässt nur Geräte zu, die im Gast
nicht vorhanden sind (`Not Present`) und keine Hardware darstellen; die eigentliche Aussage
„kein nutzbares Netz“ ruht weiter auf drei unabhängigen, unverändert strengen Kanälen
(Adressen, Routen, aktive Proben). Ein tatsächlich nutzbarer Tunnel bräuchte eine Adresse und
eine Route und würde dort abgelehnt. Grenze: Der Adaptername ist lokalisiert
(`Kerneldebugger`); auf anderen Sprachversionen schlägt die Prüfung **sicher fehl**, nicht
durch.

Alternative (nicht empfohlen): jeden versteckten, virtuellen, hardwarelosen `Not Present`-
Adapter zulassen – breiter, weil ein künftig im Image auftauchender Adapter ungeprüft
durchginge.

## Zustand nach dem Lauf

| Prüfung | nachher |
|---|---|
| `wsb list` | leer |
| Prozesse | nur Broker (neue PID 9304 statt 8984) und `vmmemCmZygote` (PID 12260 unverändert) |
| Canaries Profil / `host-canary\` | 0 / 0; `canaries_unchanged: true` |
| Werkzeugordner | Digest = Manifest |
| neue Laufdaten | `runs\20261101-133424-pass-probes`, `sources\20261101-133424-pass-probes`, `reports\20261101-133424` (bleiben erhalten; nichts bereinigt) |

## Verbleibende Risiken

- Die Netzwerk-Fakten sind **vom Gast gemeldet**; einziger hostseitig beobachteter Netzkanal
  ist der Canary-Listener (bekannte Vertrauensgrenze, vgl. `forged-valid`).
- Der Stopp wurde verifiziert; ein Stopp ist aber nicht unter allen Umständen garantiert – bei
  nicht verifizierbarem Stopp endet der Pilot mit `stop_failed` und verlangt eine manuelle
  Kontrolle.
- vGPU-an weiterhin nur simuliert und durch den unbeabsichtigten Lauf vom 31.10. belegt.
- Handgeöffnete oder parallele Sandboxen: akzeptierte Grenze, exklusiv betreiben.
- Die Korrekturen `17b8c5c` sind noch **nicht unabhängig geprüft** (WSB9-EXT offen).
