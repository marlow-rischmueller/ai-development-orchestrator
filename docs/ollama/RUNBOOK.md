# Ablauf am Tag der Messung (Ollama-PC eingeschaltet)

Voraussetzung: Produktentscheidungen D1–D4 aus [OPEN_DECISIONS.md](OPEN_DECISIONS.md)
geklärt, Endpunkt bekannt. Alle Befehle auf dem AIDO-PC im Repository-Ordner, Python der
venv. Es werden ausschließlich synthetische Benchmark-Daten gesendet.

## 0. Ollama-PC vorbereiten (dort, einmalig)

1. Ollama installieren/aktualisieren; Version notieren.
2. Dienst nur im Heimnetz erreichbar machen: `OLLAMA_HOST=0.0.0.0:11434` (oder die
   LAN-Adresse), **Windows-Firewall: eingehend TCP 11434 nur von der IP des AIDO-PCs**;
   kein Portforwarding im Router.
3. Empfohlene Servervariablen für faire Messung: `OLLAMA_MAX_LOADED_MODELS=1`,
   `OLLAMA_NUM_PARALLEL=1`, `OLLAMA_KEEP_ALIVE=10m`; `OLLAMA_FLASH_ATTENTION` und
   `OLLAMA_KV_CACHE_TYPE` bewusst setzen oder auf Standard lassen – in jedem Fall notieren.
4. Modelle laden: `ollama pull <tag>` je Modell; **keine `-cloud`-Varianten**.
5. `nvidia-smi` und Ollama-Version für die Hardware-Notiz festhalten; andere GPU-Lasten beenden.

## 1. Verbindungstests vom AIDO-PC (ohne Generierung)

```powershell
$EP = "http://<IP-des-Ollama-PCs>:11434"
.venv\Scripts\python.exe -c "import urllib.request,json;print(json.load(urllib.request.urlopen('$EP/api/version',timeout=5)))"
cd benchmarks\ollama
..\..\.venv\Scripts\python.exe -m aidobench validate
..\..\.venv\Scripts\python.exe -m aidobench inventory --endpoint $EP --out runs\2026MMTT-kurz
```

Prüfen: Version; alle fünf Modelle vorhanden, `cloud: false`; Digest, Quantisierung,
Kontextlänge, Fähigkeiten notieren. Negativtests: falscher Port → `OllamaUnavailable`
(verständliche Meldung, kein Absturz); Server kurz stoppen → gleiche Meldung.

## 2. Kurzdurchlauf (1 Wiederholung)

```powershell
..\..\.venv\Scripts\python.exe -m aidobench prepare --out runs\2026MMTT-kurz
..\..\.venv\Scripts\python.exe -m aidobench run --endpoint $EP --out runs\2026MMTT-kurz `
  --models "qwen3-coder:30b,devstral-small-2:24b,<qwen-tag>,glm-4.7-flash,gpt-oss:20b" `
  --repetitions 1 --hardware-note "RTX 3090 Ti 24GB, Treiber …, Ollama …, FA=…, KV=…" `
  --confirm-model-calls
..\..\.venv\Scripts\python.exe -m aidobench score --run runs\2026MMTT-kurz
```

`score` prüft vor dem ersten Worker-Ergebnis AIDOs Sandbox mit den eigenen Proben und führt
modellgeschriebenen Code nur dort aus (Codex CLI muss installiert sein). Ist die Sandbox nicht
nachweisbar, bricht `score` mit Exitcode 4 ab – dann nicht auf dem Host bewerten.

Prüfen: keine `truncated`/`error`-Läufe in größerer Zahl; `/api/ps` in `meta.json` zeigt
keine CPU-Auslagerung (`size_vram == size`); Zeitlimit ausreichend. Bei Auslagerung:
Profil mit kleinerem `num_ctx` **zusätzlich** messen (`--options '{"num_ctx": 16384}'`),
nicht das Standardprofil ersetzen.

## 3. Hauptdurchlauf (3 Wiederholungen)

Gleicher Befehl mit `--repetitions 3` und neuem Ausgabeordner. Ein abgebrochener Lauf wird
mit identischem Befehl fortgesetzt (vorhandene Ergebnisse bleiben unberührt). Danach
`score`.

## 4. Unabhängige Bewertungen

```powershell
..\..\.venv\Scripts\python.exe -m aidobench blind --run runs\2026MMTT-haupt
```

- **Claude**: eigene Claude-Code-Sitzung mit `rubrics/evaluator_prompt.md` je Block (Rolle);
  Ergebnisse als `evaluations/claude/<Code>.json`.
- **Codex**: getrennte `codex exec --sandbox read-only`-Sitzung mit demselben Auftrag; die
  aufrufende Sitzung speichert `evaluations/codex/<Code>.json`.
- Keine Seite sieht die andere, die objektiven Ergebnisse oder `blind_mapping.json`.

## 5. Auswertung

```powershell
..\..\.venv\Scripts\python.exe -m aidobench aggregate --run runs\2026MMTT-haupt
```

`aggregate/summary-*.md` prüfen: Einstufungen je Zelle, markierte Abweichungen manuell
ansehen (Rohdateien `output.md`/`changes.diff`), Ergebnisse mit Basis an den Nutzer.
Rohdaten-Ordner vollständig committen (eigener Branch), nichts überschreiben.

## Abbruchkriterien

Server wiederholt nicht erreichbar, VRAM-Fehler bei allen Profilen, oder > 20 % ungültige
Antworten eines Modells → Lauf für dieses Modell beenden, Befund dokumentieren, nicht als
Messergebnis werten.
