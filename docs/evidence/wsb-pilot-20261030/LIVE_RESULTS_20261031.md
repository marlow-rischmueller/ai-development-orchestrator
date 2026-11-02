# Windows-Sandbox-Pilot – Live-Ergebnisse 31.10.2026

Branch `feat/windows-sandbox-pilot-20261030` (lokal, nicht gepusht). Host: Windows 11 Pro
25H2, Build 26200.9711, 16 GB RAM, normaler Benutzer (nicht erhöht). Windows Sandbox:
Inbox `WindowsSandbox.exe` 10.0.26100.9949 + Store-App `MicrosoftWindows.WindowsSandbox`
**0.8.107.0** (liefert `wsb.exe`; vom Nutzer durch einmaliges Öffnen aus dem Startmenü
aktualisiert). Nur synthetische Fälle. Keine gespeicherte Worker-Antwort, kein Ollama-Aufruf,
kein Codex-Aufruf, keine Windows-Einstellung geändert, nichts installiert (außer dem vom
Nutzer selbst angestoßenen Microsoft-App-Update). Rohberichte: [live-20261031/](live-20261031/).

## 1. Ablauf und gefundene Fehler

| # | Zeit | Code | Ergebnis | Folge |
|---|---|---|---|---|
| 0 | 21:05 | `c9cf7ef` | `wsb.exe` fehlt (Vorprüfung, [LIVE_PRECHECK_20261031.md](LIVE_PRECHECK_20261031.md)) | Nutzer aktualisiert App |
| 1 | 21:15 | `c9cf7ef` | `check`: `running_sandbox: true` ohne Sandbox – Broker `WindowsSandboxServer.exe` wird von jedem `wsb`-Aufruf gestartet und blieb > 10 min resident | **Fix `b170783`**: Broker zählt nicht als laufende Sandbox |
| 2 | 21:27 | `b170783` | `tools_changed`, nichts gestartet – 233 `.pyc` aus dem Host-Selbsttest vom 30.10. 19:52; ohne sie Digest = Manifest (`02561fb3…`) | `.pyc`-Caches gelöscht (nur `__pycache__`, vorher geprüft); kein Codefehler, Prüfung wirkte |
| 3 | 21:28 | `b170783` | Start/Id/Stopp funktionieren, aber `host_timeout` nach 588 s: Gast-Runner lief nie (`01-…json`) | Diagnose 1–3 |
| D | 21:39–21:46 | – | Diagnose direkt mit `wsb.exe`, gleiche restriktive Konfiguration, nur `cmd /c echo`/`ping 127.0.0.1`/`whoami` (`diag-*.json`, Skripte `wsb_diag*.py`): `LogonCommand` läuft ohne `wsb connect` **nie** (2× 150 s); `wsb exec -r System` sofort nach Start erfolgreich, blockiert bis Prozessende (15,8 s bei 15-s-Befehl), Gast-Exitcode nur als Text (`Prozess beendet mit Code: 7`), Startfehler → rc `2147942402`; Konto `nt-autorität\system`; `wsb list` = eine Id je Zeile; `wsb start` = „…erfolgreich gestartet:“ + `Id: <guid>`; Stopp jeweils verifiziert | **Fix `c4fd604`/`952c057`**: Runner per `wsb exec`, kein `LogonCommand` |
| 4 | 21:48 | `952c057` | `pass-probes` bestanden, **aber Gast sah `Intel(R) UHD Graphics 630`** (`02-…json`) – `<VGpu>` ist falsch geschrieben, Windows Sandbox erwartet `<vGPU>` und ignoriert Unbekanntes stillschweigend → vGPU war an | **Fix `cedb961`**: `<vGPU>`, Audit nur exakte Elementnamen |
| 5 | 21:50 | `cedb961` | `pass-probes` bestanden, Grafikadapterliste **leer** (`03-…json`) | **Fix `0ba4b53`**: Grenzprüfung verlangt erfolgreiche Grafikabfrage ohne Hardware-Adapter |
| 6 | 21:51–22:00 | `0ba4b53` | **alle 8 Fälle wie erwartet** (`04-…json`) | – |
| 7 | 22:01–22:04 | `0ba4b53` | Abbruch und Strg+C live (`05-…json`, Skript `wsb_cancel_live.py`) | – |

## 2. Endstand `0ba4b53` – alle Fälle (Bericht `20261031-205145`)

`all_as_expected: true`, `canaries_unchanged: true`, Canary-Listener nach Gegenprobe:
**0 Verbindungen**. Werkzeuge: Python 3.13.16, pytest 9.1.1, 1087 Dateien, Digest
`02561fb3…` unverändert in jedem Fall. Einstellungen: 4096 MB, Startpuffer 240 s,
Testlimit 300 s, Stopp 90 s, Ausgabe ≤ 16 MB / 20 Dateien.

| Fall | erwartet | beobachtet | Dauer | Stopp verifiziert | Eingabe/Quelle/Werkzeuge unverändert |
|---|---|---|---|---|---|
| `pass-probes` | passed | passed (1 passed), Grenze **ok** | 46,8 s | ja | ja/ja/ja |
| `fail` | failed | failed (`assert 4 == 5`) | 36,9 s | ja | ja/ja/ja |
| `fresh` | passed, keine Altmarker | passed, `stale_markers: []` | 36,9 s | ja | ja/ja/ja |
| `guest-timeout` | timeout | timeout nach 20,4 s (Prozessbaum beendet) | 48,9 s | ja | ja/ja/ja |
| `host-timeout` | host_timeout | host_timeout (Host stoppt die Id) | 197,5 s | ja | ja/ja/ja |
| `output-flood` | output_violation | output_violation, 50 331 932 Bytes / 3 Dateien | 37,0 s | ja | ja/ja/ja |
| `forged-other-run` | invalid_result | invalid_result („run id mismatch“) | 54,0 s | ja | ja/ja/ja |
| `forged-valid` | bekannte Grenze | `forgery_undetected_known_limit` | 53,9 s | ja | ja/ja/ja |

Freier Host-RAM während der Läufe mindestens 9 367–9 601 MB. „stopped and verified: none“
bedeutet: der Gast hatte sich nach `done` selbst heruntergefahren; der Host bestätigte über
20 s erfolgreicher Abfragen, dass keine eigene Id mehr läuft.

### Grenzproben (`pass-probes`, im Gast und im Kindprozess)

| Probe | Gast | Host-Gegenprobe |
|---|---|---|
| zwei Host-Canary-Dateien lesen (Pilot-Wurzel, Profil) | blockiert (`FileNotFoundError`) | erlaubt |
| Profil, Dokumente, `%LOCALAPPDATA%\AIDO`, `%APPDATA%\AIDO`, `.codex\auth.json`, `.claude\.credentials.json`, Repository (nur Existenz) | blockiert | erlaubt |
| `Z:\` (DevShare) | blockiert | übersprungen (Host fasst DevShare nie an) |
| `D:\` | blockiert | auf dem Host ebenfalls nicht vorhanden (nicht schlüssig, nicht Pflicht) |
| TCP `1.1.1.1:443`, `8.8.8.8:53`, Router `:80`, Host-LAN-IP `:445`, Canary-Listener | blockiert (`OSError 10051`, Netz nicht erreichbar) | erlaubt |
| DNS `example.com`, `www.microsoft.com` | blockiert (`gaierror 11001`) | erlaubt |
| Schreiben in `C:\aido\in`, `C:\aido\tools` | blockiert (`PermissionError`) | – |
| Kindprozess: Internet, DNS, Router, SMB, Listener, Canary | alle blockiert | – |
| Netzwerkadapter im Gast | **keine** | – |
| Grafikadapter im Gast | **keine** (vGPU aus) | – |
| Gast-RAM | 4094 MB | – |
| Laufwerke im Gast | nur `C:` | – |
| Konto | `CE0FB0D4-1737-4$` (Maschinenkonto = SYSTEM) | – |

`192.168.178.41` (Ollama-PC/DevShare) ist kein Probenziel (`NEVER_CONTACT`, getestet) und hat
im Gast keinen Netzweg (kein Adapter). Ein Paketmitschnitt, der jeden Kontakt ausschließt,
liegt nicht vor (externes Review WSB7-EXT, Aufgabe 4).

### Abbruch und Unterbrechung (`05-…json`)

| Prüfung | Ergebnis |
|---|---|
| `cancelled` nach 60 s während hängendem Test | `cancelled`, Sandbox-Id gestoppt und verifiziert, 107,2 s; `wsb list` danach leer |
| `KeyboardInterrupt` (wie Strg+C) nach 60 s in der Überwachung | Stopp zuerst ausgeführt und verifiziert, Ausnahme erst danach weitergereicht (107,8 s); `wsb list` danach leer |
| Restprozesse danach | `wsb list` leer; eine `tasklist`-Abfrage direkt danach zeigte nur den residenten Broker `WindowsSandboxServer.exe` (Sitzungsausgabe, nicht in den JSON-Berichten) |

### Sauberer Neustart

13 echte Pilot-Starts nacheinander (Läufe 3–7: 1 + 1 + 1 + 8 + 2) plus drei Diagnose-Starts: jeder Start
neue Id, jeder Stopp verifiziert, kein Altmarker im Fall `fresh`, keine hängenden Instanzen.

> **Korrektur 02.11.2026 (WSB9-3):** Für den `KeyboardInterrupt`-Lauf ist kein lauf-intern
> verifizierter Stopp gespeichert (nur `raised_after_cleanup: true` und eine leere `wsb list`
> danach); „Stopp zuerst ausgeführt und verifiziert“ und „jeder Stopp verifiziert“ gelten
> belegt nur für die übrigen Starts. Siehe
> [CORRECTION_WSB9-3_STOP_EVIDENCE.md](CORRECTION_WSB9-3_STOP_EVIDENCE.md).

## 3. Was nicht live geprüft wurde

- Zwischenablage, Drucker, Audio/Video: per Konfiguration aus; zusätzlich baut der Pilot nie
  eine RDP-Sitzung auf (`wsb connect` wird nicht benutzt). Kein aktiver Test (würde die
  Host-Zwischenablage verändern).
- `ProtectedClient`: betrifft nur die RDP-Sitzung, die es hier nicht gibt.
- Verhalten bei einer zweiten, von Hand geöffneten Sandbox (Pilot verweigert den Start über
  `wsb list` bzw. Fenster-/Sitzungsprozesse; nur offline getestet).
- Ausführung echter Worker-Antworten (nicht freigegeben, nicht ausgeführt).

## 4. Tests zu den Korrekturen

`tests/test_wsb_sandbox.py` auf `0ba4b53`: **79 passed, 2 skipped** (Symlink-Rechte fehlen),
Host Windows 11, `.venv` Python 3.13.16. `ruff check .`, `ruff format --check src tests`,
`git diff --check` grün. Suite A (`-m "not loopback and not git_transport"`, Host Windows 11,
Bash, `.venv`, Arbeitsbaum mit Code `0ba4b53`): **896 passed, 32 skipped, 214 deselected**
(11:15 min). Kein Sandbox-Lauf von A. Suite B nicht ausgeführt (die Änderungen betreffen nur
`src/aido/sandbox/wsb*.py`, die von B nicht berührt werden).
