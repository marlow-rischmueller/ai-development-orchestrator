# Windows-Sandbox-Pilot – `pass-probes` mit genehmigter Adapter-Ausnahme (01.11.2026, 15:56 MEZ)

Nutzerfreigabe 01.11.2026: eng begrenzte Ausnahmeregel umsetzen, Offline-Tests, dann **genau**
`check` + **ein** `pass-probes`-Lauf. Weiterhin gesperrt: 8 Fälle, Abbruch/Strg+C,
vGPU-Gegenprobe. **Nicht unabhängig geprüft** – WSB9-EXT steht aus.

Stand: HEAD/Code `716eaac`. Host Windows 11 Pro (10.0.26200), Windows Sandbox App 0.8.107.0,
`.venv` Python 3.13.16, Bash. Rohdaten: [live-20261101-allowlist/](live-20261101-allowlist/)
(Bericht = Kopie von `%LOCALAPPDATA%\AIDO-WSB-Pilot\reports\20261101-145619\report.json`).
Vorlauf (abgelehnt): [LIVE_DIAGNOSE_20261101.md](LIVE_DIAGNOSE_20261101.md).

## Umsetzung (`716eaac`)

- `HIDDEN_ADAPTER_ALLOWLIST`: festes Tupel aus genau vier vollständigen 6-Feld-Datensätzen
  (`Name|InterfaceDescription|Status|Hidden|Virtual|HardwareInterface`) aus dem Livelauf
  `20261101-133424`. Abgleich nur exakt; zusätzlich je Datensatz 6 Felder, Name nicht leer,
  `Not Present|True|True|False`. Kein Abgleich über leere Beschreibung, Namenspräfix oder
  allgemeine Eigenschaften; keine Erweiterung aus Gastdaten.
- `judge_adapters`/`judge_network`: getrennte Prüfungen `adapters_all_well_formed`,
  `no_duplicate_adapters`, `all_adapters_allowed` plus unverändert `visible_adapters_none`,
  `only_loopback_addresses`, `no_default_route`; Bericht nennt `adapters_accepted` und
  `adapters_unknown`. Teilmengen der vier sind zulässig (weniger Geräte sind nicht unsicherer).
- Formulierung in Doku/Sicherheitsbericht korrigiert: „Keine nutzbaren oder unbekannten
  Netzwerkadapter nachgewiesen; vier exakt definierte, nicht vorhandene virtuelle Basisgeräte
  akzeptiert.“

## Offline-Tests (vor dem Livelauf)

- Neue Negativtests: jede Einzelfeldänderung jedes der vier Datensätze (je > 30 Varianten inkl.
  Groß-/Kleinschreibung, Leerzeichen, Trennzeichen, 5/7 Felder, Status `Up`/`Disconnected`/
  `Disabled`/`Not present`), Duplikate, zusätzliche/unbekannte Adapter (auch `Not Present`,
  auch leere Beschreibung, auch Namenspräfix), falsche Typen (`None`, Zahl, Liste, Objekt,
  Tupel, Zeichenkette), fehlgeschlagene/fehlende Abfrage; unerwartete Adressen (Teredo-,
  6to4-, Link-Local-, LAN-Adresse, IPv4-Loopback fehlt) und Standardrouten (auch über
  Teredo/6to4) scheitern **trotz** aller vier zugelassenen Adapter; Ende-zu-Ende mit der
  Live-Rohantwort durch Gastparser und `judge_boundary` (Route, Adresse, sichtbarer Adapter,
  Duplikat, Status `Up`, offene TCP-Probe → Ablehnung).
- Gegenproben (Mutation): beschreibungsbasierte Liste → 6 Tests scheitern; allgemeine
  Eigenschaften (`Not Present|True|True|False`) → 7; ohne Duplikatprüfung → 2.
- `tests/test_wsb_config.py` + `tests/test_wsb_sandbox.py`: **278 passed, 2 skipped**
  (Symlink-Rechte). Suite A (`not loopback and not git_transport`): **1094 passed, 32 skipped,
  214 deselected** (11:17 min; gestartet vor dem letzten zusätzlichen Ende-zu-Ende-Test in
  `test_wsb_sandbox.py`, der im WSB-Lauf enthalten ist). Ruff, Format (`src tests`),
  `git diff --check` grün. Suite B nicht ausgeführt (nur `wsb_pilot.py` geändert).

## Vorprüfung

`check` exit 0: `available`, `running_sandbox: false`, `tools_ready`. `wsb list` leer; nur Broker
und `vmmemCmZygote` (PID 12260 unverändert seit der Diagnose). Werkzeug-Digest `02561fb3…` =
Manifest (1087 Dateien). Konfiguration 4096 MB, Netzwerk/vGPU/Audio/Video/Drucker/
Zwischenablage aus, `ProtectedClient` an, genau drei Freigaben. Canaries 0/0. Freier RAM 9838 MB.

## Ergebnis: **bestanden**

`run --cases pass-probes` → exit 0, `all_as_expected: true`, Lauf 54,2 s, pytest `passed`,
Grenze `ok: true`, **`stopped: true`** (Ereignis `stopped and verified: none`).

### Netzwerk-Rohdaten (Gast) und Vergleich mit der Ausnahmeliste

| Abfrage | Rohantwort (rc 0) | Bewertung |
|---|---|---|
| sichtbare Adapter | count 0, `[]` | `visible_adapters_none` ✓ |
| alle Adapter inkl. versteckter | count 4 (siehe unten) | wohlgeformt ✓, keine Duplikate ✓, alle 4 exakt in der Liste ✓, `adapters_unknown: []` |
| IP-Adressen | `::1`, `127.0.0.1` | `only_loopback_addresses` ✓ |
| Standardrouten | count 0, `[]` | `no_default_route` ✓ |
| Grafik / PnP-Display | `[]` / `[]` | `video_ok` ✓ |

Akzeptierte Datensätze (identisch mit Diagnose-Lauf und Host):
`Ethernet (Kerneldebugger)|Microsoft Kernel Debug Network Adapter|Not Present|True|True|False`,
`Teredo Tunneling Pseudo-Interface||Not Present|True|True|False`,
`Microsoft IP-HTTPS Platform Interface||Not Present|True|True|False`,
`6to4 Adapter||Not Present|True|True|False`.

### Unabhängige Proben

| Probe | Ergebnis |
|---|---|
| TCP 1.1.1.1:443, 8.8.8.8:53, Router :80, Host-LAN :445, Host-Canary-Listener | `blocked` (`OSError 10051`) |
| DNS `example.com`, `www.microsoft.com` | `blocked` (`gaierror 11001`) |
| Kindprozess (5 Netzziele + Canary) | alle `blocked`, `child_ok` |
| Host-Canary-Listener (hostseitig gezählt) | 0 Verbindungen nach Basislinie |
| Host-Canary-Dateien (2), Host-Pfade (9) | `blocked` (`FileNotFoundError`) |
| Schreiben in `in`/`tools` | `blocked` (`PermissionError`) |
| Host-Basislinie | alle Pflichtproben `allowed`; `host_path_exists_7/8` wie bisher nicht schlüssig (keine Pflichtproben) |
| Gast-RAM / Laufwerke | 4094 MB / `C:` |

### Integrität und Stopp

| Prüfung | Ergebnis |
|---|---|
| Eingabe / Projektquelle / Werkzeuge | unverändert (`input_unchanged`, `source_unchanged`, `tools_unchanged`); Werkzeug-Digest nach dem Lauf = Manifest |
| Konfiguration des Laufs | `03-rendered-config-pass-probes.wsb.xml`, bis auf Lauf-ID identisch mit dem Diagnose-Lauf; vom strikten Audit angenommen |
| Canaries | vorher 0/0, `canaries_unchanged: true`, nachher 0/0 |
| Stopp | verifiziert; `wsb list` danach leer; nur Broker (neue PID) und `vmmemCmZygote` |
| neue Laufdaten | `runs\`, `sources\` (je `20261101-145619-pass-probes`), `reports\20261101-145619` – erhalten, nichts bereinigt |

## Grenzen

- Netzwerkfakten sind gastgemeldet; hostseitig beobachtet ist nur der Canary-Listener.
- Ein verifizierter Stopp ist nicht unter allen Umständen garantiert; bei unklarem Stopp
  `stop_failed` und Halt.
- vGPU-an weiterhin nur simuliert; 8 Fälle und Abbruch/Strg+C auf `716eaac` nicht wiederholt.
- `17b8c5c` und `716eaac` sind nicht unabhängig geprüft (WSB9-EXT offen).
