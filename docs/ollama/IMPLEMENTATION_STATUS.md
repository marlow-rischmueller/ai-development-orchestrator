# Ollama-Integration – Implementierungsstatus (fortlaufend)

**Zuerst lesen bei Wiederaufnahme:** lokaler Auftrag `docs/AIDO_Ollama_Claude_Auftrag_LAN_2026-10-29.md`
(nur lokal, per `.git/info/exclude` von Git ausgeschlossen, enthält LAN-Adresse/Laufwerk),
dann diese Datei, dann die Lauf-Manifeste im externen Ergebnisordner (Pfad steht in der
lokalen, nicht versionierten Konfiguration `%LOCALAPPDATA%\AIDO\ollama-bench\aidobench.local.json`).

## Kurzstand (wird bei jedem Meilenstein aktualisiert)

| Bereich | Stand |
|---|---|
| Produkt: Ollama als Anbieter für Planer/Worker/Reviewer | **implementiert**, Fake-Transport-Tests aller drei Rollen grün (`tests/test_ollama_provider.py`, `tests/test_ollama_web.py`) |
| Gate | lokale Reviews beratend; bindend nur mit Schalter + `tag@digest` + PASS-Nachweis (objektiv + Claude + Codex) |
| Warten auf Ollama | `RunState.WAITING_PROVIDER`, Backoff 1→15 min, `ollama.max_wait_minutes` (Std. 180, 0 = unbegrenzt), keine technischen Wiederholungen verbraucht |
| GUI/CLI | Anbieterwahl „Ollama (lokal)“ mit Profilen, Statuskarte (Server, Modelle, GPU laut Server, Eignung), Projektschalter; `aido ollama status`, `aido ollama import-assessments` |
| Benchmark-Harness | Protokoll 2.0 (Einmal-Regel, A/B disjunkt, GPU-Gate, adaptive Stufen), blind/handoff/export |
| Live-Benchmark | läuft (Kampagne `live-20261029b`), Details unten und in [LIVE_BENCHMARK_STATUS.md](LIVE_BENCHMARK_STATUS.md) |
| Unabhängiger Codex-Review | Runde 1 (`29d4ada`): CHANGES_REQUESTED (5 high, 9 medium) → `72b0c03`; Runde 2 (`72b0c03`): CHANGES_REQUESTED (7/14 behoben, 7 teilweise; R2-1 high, R2-2…R2-8 medium) → `7500706`; Runde 3 auf `7500706` läuft (`docs/evidence/ollama-impl-20261029/`) |
| Audit Live-Fälle (alte Harness) | 29.10. 17:40: 99 Fälle, **keine** Residenz-Auffälligkeit (Digest allein, Kontext = Profil, `size_vram == size`), **keine** Stufe ohne vollständig bewertete Vorstufe; Wiederholung nach Kampagnenende |
| Laufender Stand für den Nutzer | `AKTUELLER_STAND.md` im externen Ergebnisordner (Wurzel und Kampagnenordner), alle 10 min ersetzt durch `%LOCALAPPDATA%\AIDO\ollama-bench\update-status.ps1` (Worktree `C:\Users\Darts\aost` @ `148c266`); Stopp: Datei `STOP-STATUS` neben dem Skript |
| Sandbox | **BLOCKED** (Codex CLI 0.165.0), Worker-Testausführung/-Bewertung offen |

### Bekannte Grenzen (bewusst, dokumentiert)

- Ein beratendes lokales Review, das freigibt, hält die Aufgabe an (`blocked`, Grund im Gate); es gibt noch keinen Weg, eine solche Freigabe manuell zu bestätigen – Reviewer auf Claude/Codex stellen oder Modell nach Nachweis aktivieren.
- Ein nicht erreichbarer Server beim **Planen** lässt den Plan mit Meldung scheitern (kein Warten); erneut planen.
- Der Beginn eines Ausfalls wird aus den Run-Ereignissen gelesen (erste 5000 Ereignisse des Runs); bei extrem langen Runs kann die Höchstwartezeit dadurch neu beginnen (nie kürzer).
- Worker-Kontext W1: im Auftrag genannte Dateien zuerst, dann kleinste Dateien im Budget des Profils; keine Werkzeugschleife (W2).
- GPU-Nachweis nur über `/api/ps`; `nvidia-smi`/`ollama ps` sind vom AIDO-PC nicht abrufbar.

Diese Datei enthält bewusst **keine** LAN-Adressen, Netzfreigabepfade, Prompts oder
Modellantworten.

## Git

| | |
|---|---|
| Entwicklungsbranch | `feat/ollama-integration-20261029` |
| Basis | `prep/ollama-phase2-20261029` @ `8b1fdf5783ad782229c64138320d4e840814f231` (enthält Qualitätsphase 1) |
| main | unverändert, keine Änderung ohne Freigabe |

Commits dieses Auftrags: siehe Abschnitt „Verlauf“.

## Live-Voraussetzungen (Stand 29.10.2026)

| Voraussetzung | Status | Nachweis |
|---|---|---|
| Ollama-API am konfigurierten LAN-Endpunkt | **bestätigt** | TCP ok; `GET /api/version` → `0.40.12`; `/api/ps` leer |
| Modellinventar | **bestätigt: alle 13 Tags vorhanden**, keine Cloud-Modelle | `/api/tags` + `/api/show`; Digest-Präfixe = gemeldete CLI-IDs |
| Ergebnisablage (Netzfreigabe) | **bestätigt** | Laufwerk ist auf UNC-Freigabe abgebildet (Status OK, ~488 GB frei); Unterordner `AIDO\OllamaBenchmarks` neu angelegt (vorher nicht vorhanden); Schreiben/Lesen/Löschen einer eigenen Probedatei, Hardlink und „kein Überschreiben“ per Python über Laufwerk **und** UNC geprüft |
| Prozesssicht auf Freigabe | **Einschränkung** | Aus der Bash-Werkzeugumgebung ist der UNC-Pfad **nicht** sichtbar (FileNotFound); aus PowerShell gestartete Prozesse sehen ihn. Läufer daher über PowerShell starten. |
| AIDO-Sandbox (Ausführung modellgeschriebenen Codes) | **BLOCKED** | siehe unten |
| GPU-Residency-Gate | in Arbeit | — |

### Sandbox-Befund (Codex CLI 0.165.0)

- `verify_sandbox` mit AIDO-Profil: „elevated Windows sandbox requires effective `:root` read access“ (reproduziert).
- Experiment `-c windows.sandbox="unelevated"` (nur Befehlszeile, Nutzerkonfiguration unverändert): „Restricted read-only access requires the elevated Windows sandbox backend“.
- Experiment `:root`=read + Benutzerprofil=`none` (nur AIDOs eigenes Prüfprogramm, nicht übernommen): AIDOs Proben melden **nicht isoliert** – Lesen außerhalb des Arbeitsverzeichnisses, Verbindung zu 127.0.0.1, DNS, Öffnen von `.credentials.json`/`auth.json`, Kindprozess liest außerhalb.
- Folge: Mit dieser Codex-Version gibt es auf diesem PC keine nachweisbare Isolation. Keine Host-Ausführung, kein Fallback. **Objektive Worker-Bewertung (verdeckte Tests) und Worker-Stufen ab „mittel“ bleiben `NOT_RUN_INFRA`/blockiert**, bis der Nutzer eine Lösung freigibt (z. B. andere Codex-Version; jede Variante benötigt erneuten Nachweis durch `verify_sandbox`). Worker-Antworten der einfachen Stufe dürfen erzeugt und gespeichert werden (kein Code wird ausgeführt).

### GPU-Telemetrie (Live-Vorprüfung, keine bewerteten Aufgaben)

- `nemotron-cascade-2:30b-a3b-q4_K_M` bei `num_ctx` 16384: `/api/ps` `size` 25,6 GB, `size_vram` 23,3 GB → **HYBRID** (passt nicht vollständig).
- gemma4-Familie (`gemma4:31b…`, `gemma4:e4b…`): `/api/ps` meldet `size` ≈ 0,3–2 GB bei 6,6–20 GB Modelldatei → Telemetrie deckt die Gewichte nicht ab → **UNVERIFIABLE**; Messung im Primärprofil erst nach GPU-seitiger Bestätigung durch den Nutzer (siehe „Offene Nutzerangaben“).
- Ladezeiten großer Modelle 70–85 s, kleiner Modelle ~30–60 s.

## Benchmark-Harness v2 (Protokoll 2.0)

Vorregistriert in [BENCHMARK_PROTOCOL.md](BENCHMARK_PROTOCOL.md) (committet vor dem ersten bewerteten Aufruf). Commits `7a0ba46` (Kampagnen, Ledger, GPU-Gate, A/B, adaptive Stufen), `b1a6e1b` (Ladezeitlimit 600 s, Protokollierung). Tests: `tests/test_ollama_campaign.py` + `tests/test_ollama_benchmark.py` → **60 passed, 1 skipped** (Host, Fake-Server, ohne Netzwerk).

## Live-Lauf

| | |
|---|---|
| Kampagne | `live-20261029b` (Plan eingefroren, 13 Modelle READY) |
| Harness | eingefrorener Worktree `C:\Users\Darts\aobw` (detached) auf `b1a6e1b`, Harness-Digest `dfd81fdde87b…` |
| Start | 29.10.2026 15:30:23 UTC, Launcher-PID 9616, Python-PID 7432 (`Start-Process`, versteckt) |
| Startbefehl | `cd C:\Users\Darts\aobw\benchmarks\ollama; <repo>\.venv\Scripts\python.exe -u -m aidobench campaign run --id live-20261029b --config %LOCALAPPDATA%\AIDO\ollama-bench\aidobench.local.json --confirm-model-calls` |
| Logs | `%LOCALAPPDATA%\AIDO\benchmark-spool\campaigns\live-20261029b\runner-*.out.log` / `.err.log` |
| Zustand | `status.json`/`checkpoint.json` im Kampagnenordner des externen Ergebnisordners |
| Stoppen | Datei `STOP` in `%LOCALAPPDATA%\AIDO\benchmark-spool\campaigns\live-20261029b\` anlegen (Ende nach aktuellem Fall) |
| Fortsetzen | denselben Startbefehl erneut ausführen (Ledger verhindert Doppelaufrufe) |
| Status | `python -m aidobench campaign status --id live-20261029b --config … [--public datei]` |

Ob der Prozess nach Ende der Claude-Sitzung weiterläuft, ist **nicht nachgewiesen** – bei Wiederaufnahme zuerst Prozess (`Get-Process -Id 7432`), Log und `status.json` prüfen.

Vorgänger `live-20261029`: vor dem ersten bewerteten Aufruf abgebrochen (keine Ledger-Einträge). **Korrektur:** Der erste Ladevorgang lief laut Logzeitstempeln nur ~4–5 min (nicht „> 20 min“, wie in Commit `b1a6e1b` und `ABANDONED.md` irrtümlich angegeben; Korrekturdatei liegt daneben). Ein echter Hänger ist nicht belegt; das Limit bleibt als Schutz.

## Verlauf

- 29.10.2026: Branch angelegt; Live-Erstprüfung API/Inventar/Speicher; Sandbox-Befund dokumentiert.
- 29.10.2026: Harness v2 + Protokoll; Live-Kampagne `live-20261029b` gestartet.
- `1347975` Produkt: Adapter (client/edits/adapter/assessments), Konfiguration `ollama:`, Fähigkeiten, Fabrik, Gate, Wartezustand, Routing, Planer.
- `3f4c46d` Tests Ende-zu-Ende (Scheduler, Gate, Korrektur, Warten, Planung, Edit-Protokoll, Konfiguration).
- `dbabdda` GUI (Anbieterwahl, Statuskarte, Projektschalter) + Status-API.
- `29d4ada` Benchmark: blinde Pakete, Review-Starttexte, Export; CLI `aido ollama …`.
- `3072c66` Doku: Runbook, Entscheidungen, Review-Übergaben, SECURITY §22, ARCHITECTURE.
- Tests auf `3072c66` (Host, Windows 11, Python 3.13, keine AIDO-Instanz): A **620 passed, 30 skipped**; B **213 passed**. Ein Host-Lauf von A ist kein Sandbox-Nachweis.
- `148c266` `AKTUELLER_STAND.md` (Text + Tabellen) im Ergebnisordner.
- `72b0c03` Korrekturen zu Review 1 (alle 14 Befunde) + Regressionstests. Der laufende Live-Lauf nutzt noch die alte Harness (`b1a6e1b`); seine Fälle werden nach Abschluss gegen die Befunde #4/#9/#10 geprüft (Residenz vor dem Senden, Kontextlänge, Stufenentscheidungen). Eine Nachfolgekampagne mit neuer Harness übernimmt alle Fälle über das Ledger (keine Doppelmessung).
- Testläufe: vor `29d4ada` Umgebung A (Host) 587 passed, 29 skipped (auf `1347975`-Vorstand); Ollama-Tests gesamt 95 passed, 2 skipped. Vollständige A/B-Läufe auf `3072c66`: siehe unten (werden eingetragen).

## Offene Nutzerangaben

1. **GPU-Bestätigung gemma4** (4 Modelle): auf dem Ollama-PC je Modell nach dem Laden `ollama ps` und `nvidia-smi` (und ggf. Serverlog „offloaded N/N layers to GPU“) – Ergebnis als `gpu_attestations` (Digest → Kontextgrößen) in die lokale Konfiguration; danach Läufer neu starten.
2. **Sandbox**: Entscheidung, wie eine nachweisbare Isolation für Worker-Tests hergestellt werden soll (siehe Sandbox-Befund).

## Nächster ausführbarer Schritt

1. Ergebnis Codex-Review 1 (`docs/evidence/ollama-impl-20261029/codex-review-1-29d4ada.md`) auswerten, legitime Befunde beheben, Nachprüfung beauftragen.
2. Live-Lauf überwachen; nach Abschluss `campaign status --public docs/ollama/LIVE_BENCHMARK_STATUS.md`, `campaign blind`, `campaign handoff`.
3. Nutzerangaben (GPU-Bestätigung gemma4, Sandbox) einholen.
