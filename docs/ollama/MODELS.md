# Geplante lokale Modelle – was bekannt ist und was erst gemessen wird

Die Liste stammt vom Nutzer und ist **vorläufig**. Bezeichnungen, Versionen und Fähigkeiten
werden erst am Ollama-PC verbindlich ermittelt. Hier stehen bewusst **keine
Qualitätsurteile** – nur, was zu prüfen ist.

| Angegebener Tag | Zu prüfen am Ollama-PC |
|---|---|
| `qwen3-coder:30b` | Tag vorhanden? Digest, Quantisierung, Parametergröße (MoE: aktive vs. gesamte Parameter laut `/api/show` `model_info`), Kontextlänge, Fähigkeit `tools` |
| `devstral-small-2:24b` | wie oben; Template/Tool-Format |
| `qwen3.8:27b` | **Bezeichnung unsicher** – existiert der Tag in dieser Schreibweise? Sonst tatsächlichen Namen aus `/api/tags` übernehmen |
| `glm-4.7-flash` | Tag ohne Größe: tatsächliche Variante/Quantisierung aus `/api/show`; `thinking`-Fähigkeit? |
| `gpt-oss:20b` | Reasoning-Modell: `think`-Einstellung (Stufen?) und deren Einfluss auf Dauer; Quantisierung (MXFP4?) |

## Ermittlung (ohne Generierung, `python -m aidobench inventory --endpoint …`)

- `GET /api/version` – Ollama-Version.
- `GET /api/tags` – installierte Modelle: `name`, `digest`, `size`, `details`
  (Familie, Parametergröße, Quantisierung); Cloud-Einträge haben `remote_host`/`remote_model`.
- `POST /api/show {"model": …}` – `capabilities` (z. B. `completion`, `tools`, `thinking`,
  `vision`, `insert`), `model_info` (u. a. `<arch>.context_length`), `parameters`
  (Standardoptionen des Modelfiles), `template`, `details`.
- `GET /api/ps` – geladene Modelle mit `size` und `size_vram` (Auslagerung), `context_length`,
  `expires_at`.

Das Werkzeug speichert die Antworten unverändert unter `environment/`. Ein Modell gilt als
identifiziert durch **Tag + Digest**; Empfehlungen werden daran gebunden.

## Einflussfaktoren, die festgehalten werden

Quantisierung, `num_ctx` (Speicherbedarf des KV-Caches steigt mit dem Kontext),
`OLLAMA_FLASH_ATTENTION`, `OLLAMA_KV_CACHE_TYPE`, `OLLAMA_NUM_PARALLEL`,
`OLLAMA_MAX_LOADED_MODELS`, GPU-Auslastung und Auslagerung auf CPU/RAM (`/api/ps`),
Treiber-/CUDA-Version (`nvidia-smi`), RAM des Ollama-PCs, Thinking-Einstellung. Diese Werte
stehen in der Hardware-Notiz des Laufs (`--hardware-note`) und in `environment/`.

## Erwartungen ohne Messung

Keine. Ob ein Modell für eine Rolle geeignet ist, entscheidet ausschließlich der Benchmark
nach [BENCHMARK.md](BENCHMARK.md). Auch eine hohe Parameterzahl oder ein „coder“ im Namen
wird nicht als Eignung gewertet.
