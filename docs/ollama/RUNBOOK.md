# Runbook: lokale Modelle (Ollama) in AIDO und einmalige GPU-Benchmarks

Stand 29.10.2026. Ersetzt den Vorbereitungsstand. Regeln des Benchmarks:
[BENCHMARK_PROTOCOL.md](BENCHMARK_PROTOCOL.md). Aktueller Arbeitsstand:
[IMPLEMENTATION_STATUS.md](IMPLEMENTATION_STATUS.md). **Konkrete Adressen und
Freigabepfade stehen nur in lokalen, nicht versionierten Dateien.**

## 1. Netzwerk und Ollama-PC (einmalig, am Ollama-PC)

1. Ollama installieren; Dienst im Heimnetz erreichbar (`OLLAMA_HOST=0.0.0.0:11434` oder
   die LAN-Adresse). **Windows-Firewall: eingehend TCP 11434 nur von der IP des AIDO-PCs.**
   Keine Portfreigabe im Router, keine Ollama-Cloud-Anmeldung nötig.
2. Für faire Messungen: `OLLAMA_MAX_LOADED_MODELS=1`, `OLLAMA_NUM_PARALLEL=1`; andere
   GPU-Lasten beenden. Werte notieren (sind vom AIDO-PC aus nicht abfragbar).
3. Ollama hat keine Authentifizierung; HTTP ist im Heimnetz Klartext. AIDO erlaubt `http://`
   nur für private/Loopback-Adressen und einteilige Hostnamen; sonst `https://`.

## 2. Verbindung prüfen (AIDO-PC, PowerShell)

```powershell
Test-NetConnection <IP> -Port 11434
Invoke-RestMethod -Uri "http://<IP>:11434/api/version" -TimeoutSec 10
Invoke-RestMethod -Uri "http://<IP>:11434/api/tags" -TimeoutSec 20
```

TCP-Erfolg beweist nicht die API; erst `/api/version` und `/api/tags` mit Digests zählen.

## 3. AIDO konfigurieren (`config.yaml`, nur dort)

```yaml
allow_real_agent_calls: true
ollama:
  endpoint: "http://<IP>:11434"      # nie über GUI/API änderbar
  request_timeout_seconds: 1800
  keep_alive: "30m"
  max_wait_minutes: 180              # 0 = warten bis zum manuellen Abbruch
  # profiles: {long: {num_ctx: 65536}}   # optional: eingebaute Profile anpassen
```

Profile („Effort“ bei Ollama): `standard` (16k Kontext, Temperatur 0,2, ohne Denken),
`long` (32k, ohne Denken), `reasoning` (32k, Sampling des Modells, Denken an).
Kontrolle: `aido ollama status` bzw. GUI „System & Hilfe → Lokale Modelle (Ollama)“.

In den Projekteinstellungen je Rolle „Ollama (lokal)“, ein installiertes Modell und ein
Profil wählen (keine Automatik). Verhalten:

- **Planer/Reviewer** bekommen Material und Projektübersicht immer im Prompt (das Modell
  liest keine Dateien). **Worker** antworten mit strukturierten Änderungen, die AIDO prüft
  und selbst schreibt; Tests laufen wie immer über AIDO (bei Isolation nur in AIDOs Sandbox).
- **Lokale Reviews sind beratend:** Einwände führen zu Korrekturen, eine Freigabe hält die
  Aufgabe an. Bindend nur mit Projektschalter + exakter Modellversion (`tag@digest`) +
  importiertem PASS-Nachweis (objektiv + Claude + Codex).
- **Server aus:** Run wechselt in „wartet auf Ollama-Server“ (Prüfung nach 1, 2, 4, 8,
  dann alle 15 min), verbraucht keine technischen Wiederholungen, wechselt nie den Anbieter;
  nach `max_wait_minutes` → „wartet auf Sie“. Modell fehlt/Cloud-Modell → „wartet auf Sie“.
- Zugangsdaten verlassen den Rechner nicht: private Schlüssel, bekannte Token-Formate, URL-Passwörter und nach jedem Schlüssel wie `…PASSWORD`, `…TOKEN`, `…SECRET`, `API_KEY` mit `=`/`:` der Rest der Zeile (inkl. YAML-Blöcken und Fortsetzungen) werden vor dem Senden durch `[ENTFERNT]` ersetzt; nur reine Variablenverweise (`$X`, `%X%`) bleiben.

## 4. Benchmark: einmalige Messung je Modellversion und Aufgabe

### 4.1 Lokale Konfiguration (nicht versioniert)

`%LOCALAPPDATA%\AIDO\ollama-bench\aidobench.local.json` (UTF-8 ohne BOM):

```json
{"endpoint": "http://<IP>:11434",
 "results_root": "\\\\<server>\\<freigabe>\\AIDO\\OllamaBenchmarks",
 "spool_root": "C:\\Users\\<name>\\AppData\\Local\\AIDO\\benchmark-spool",
 "hardware_note": "GPU, Treiber, Ollama-Version",
 "gpu_attestations": {}}
```

Ergebnisordner vorher prüfen (Zuordnung `Get-SmbMapping`, freier Platz, eigene
Probedatei schreiben/lesen/löschen). Für Hintergrundprozesse den UNC-Pfad statt des
Laufwerksbuchstabens verwenden. Einige Werkzeugumgebungen sehen den UNC-Pfad nicht – Läufer
aus PowerShell starten.

### 4.2 Eingefrorene Harness

```powershell
git worktree add --detach C:\Users\<name>\aobw <harness-commit>
cd C:\Users\<name>\aobw\benchmarks\ollama
$cfg = "$env:LOCALAPPDATA\AIDO\ollama-bench\aidobench.local.json"
<repo>\.venv\Scripts\python.exe -m aidobench campaign init --id <kampagne> --config $cfg `
  --models "<13 Tags in Planreihenfolge>" --include-new
```

`plan.json` friert Profile, A/B-Zuordnung, Stufenregeln, Aufgaben-Hashes und den
Harness-Digest ein; eine geänderte Harness verweigert die Fortsetzung (neue Kampagne nötig –
das globale Ledger verhindert trotzdem jede Doppelmessung).

### 4.3 Starten, beobachten, stoppen, fortsetzen

```powershell
Start-Process -FilePath <repo>\.venv\Scripts\python.exe -WindowStyle Hidden `
  -WorkingDirectory C:\Users\<name>\aobw\benchmarks\ollama `
  -RedirectStandardOutput <spool>\campaigns\<kampagne>\runner.out.log `
  -RedirectStandardError <spool>\campaigns\<kampagne>\runner.err.log `
  -ArgumentList "-u","-m","aidobench","campaign","run","--id","<kampagne>","--config",$cfg,"--confirm-model-calls"
```

- Fortschritt: Log, `status.json`/`checkpoint.json` im Kampagnenordner,
  `python -m aidobench campaign status --id <kampagne> --config $cfg [--public datei.md]`.
- Stoppen: Datei `STOP` in `<spool>\campaigns\<kampagne>\` anlegen (Ende nach dem
  laufenden Fall). Fortsetzen: denselben Befehl erneut starten.
- Bei Wiederaufnahme nach einer Sitzung zuerst Prozess (`Get-Process`), Log und
  `status.json` prüfen; nie „im Hintergrund fertig“ annehmen.
- Freigabe kurz weg: Antworten landen im Spool; danach `campaign sync`.

### 4.4 GPU-Nachweis

Der Läufer lädt jedes Modell mit dem Profilkontext, wärmt es auf und prüft `/api/ps` vor
jedem Aufruf (Protokoll §3). `HYBRID` → nächstkleinerer Kontext, sonst `GPU_NOT_ELIGIBLE`.
`UNVERIFIABLE` (z. B. gemma4-Familie unter Ollama 0.40.12) → **Bestätigung am Ollama-PC**:
Modell laden (`ollama run <tag> --keepalive 10m "hi"`), `ollama ps` (PROCESSOR = 100% GPU),
`nvidia-smi` und im Serverlog „offloaded N/N layers to GPU“ prüfen; nur bei vollständiger
GPU-Auslagerung den Digest mit den geprüften Kontextgrößen in `gpu_attestations` eintragen
(`{"<sha256>": [16384, 32768]}`) und den Läufer neu starten. Hybridmessungen nur nach
ausdrücklicher Freigabe und getrennt (§4.6).

### 4.6 Hybrid-Kurztest (nur nach ausdrücklicher Freigabe)

Eigene Kampagne mit Profil H ([Protokoll §7](BENCHMARK_PROTOCOL.md)); nur genannte Modelle
und Aufgaben, gemessen nur bei teilweiser CPU-Auslagerung:

```powershell
python -m aidobench campaign init --id hybrid-<datum> --config $cfg --hybrid `
  --models "<tag>" --tasks "P-E1-csv-export"
```

Start/Stopp wie §4.3; `campaign status` zeigt den eigenen Hybridbericht (GPU-Anteil, Dauer,
Token/s). `campaign export` ist für Hybrid-Kampagnen gesperrt. Die Aufgabe ist danach für
diese Modellversion verbraucht (GPU-Kampagnen zeigen sie als `HYBRID_MEASURED`). Status und
Export **älterer** GPU-Kampagnen nach einem Hybridlauf nur mit einer Harness ab Profil H
erzeugen (ältere Stände kennen die Trennung nicht).

### 4.5 Bewertung und Übernahme in AIDO

```powershell
python -m aidobench campaign blind   --id <kampagne> --config $cfg   # anonyme Pakete
python -m aidobench campaign handoff --id <kampagne> --config $cfg   # Starttexte
```

`REVIEW_START_CLAUDE.md` bzw. `REVIEW_START_CODEX.md` im Kampagnenordner in je einer
**neuen** Sitzung verwenden (Allgemeines: [REVIEW_HANDOFF_CLAUDE.md](REVIEW_HANDOFF_CLAUDE.md),
[REVIEW_HANDOFF_CODEX.md](REVIEW_HANDOFF_CODEX.md)). Worker-Aufgaben brauchen zusätzlich
die objektive Prüfung in AIDOs Sandbox (derzeit blockiert, siehe Statusdatei).

```powershell
python -m aidobench campaign export --id <kampagne> --config $cfg --out assessments.json
aido ollama import-assessments assessments.json
```

## 5. Tests

```powershell
.venv\Scripts\python.exe -m pytest -q tests\test_ollama_provider.py tests\test_ollama_campaign.py tests\test_ollama_benchmark.py
.venv\Scripts\python.exe -m pytest -q tests\test_ollama_web.py   # Umgebung B (Loopback)
```

Alle Tests nutzen Fake-Server; keine echte Modell- oder Netzwerkverbindung.
