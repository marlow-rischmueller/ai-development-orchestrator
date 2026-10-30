# Live-Benchmark-Status (Ollama)

Kampagne `live-20261030a` · Protokoll 2.0 · Suite 1.0 (`8dc9e2ca344b`) · Harness `d882295da3c6` · Plan erstellt 2026-10-29T22:18:28+00:00

Werte stammen ausschließlich aus gespeicherten Fall-Dateien. `PROVISIONAL_*` = nur objektive Prüfung (Einzelmessung, keine Wiederholung); endgültige Eignung erst mit beiden blinden Bewertungen. Infrastruktur-, Zeitlimit- und Sandboxlücken sind keine Modellfehler.

## Modelle, GPU-Nachweis und einmalige Aufrufe

GPU-Spalten: Nachweis dieser Kampagne; hat sie ein Modell nicht geladen (alle Aufgaben des Profils schon gemessen), der gespeicherte Nachweis der messenden Kampagne („aus …“). `NOT_CHECKED` = in keiner Kampagne für dieses Profil geprüft.

| # | Modell | Digest | Zustand | GPU A (num_ctx) | GPU B (num_ctx) | Aufrufe | Median Wandzeit s |
|---|---|---|---|---|---|---|---|
| 1 | `nemotron-cascade-2:30b-a3b-q4_K_M` | `e0705e3fe8f7` | READY | HYBRID (–) | HYBRID (–) | 0 | unbekannt |
| 2 | `gemma4:31b-it-q4_K_M` | `17ba34c06c80` | READY | GPU_FULL_ATTESTED (16384) | GPU_FULL_ATTESTED (16384) | 16 | 14.1 |
| 3 | `north-mini-code-1.0:q4_K_M` | `d8b269ad5c7c` | READY | GPU_FULL (16384; aus `live-20261029b`) | GPU_FULL (32768; aus `live-20261029b`) | 11 | 50.4 |
| 4 | `gemma4:26b-a4b-it-qat` | `2dd70431afed` | READY | GPU_FULL (16384; aus `live-20261029b`) | GPU_FULL (32768; aus `live-20261029b`) | 11 | 23.0 |
| 5 | `ministral-3:14b` | `4760c35aeb9d` | READY | GPU_FULL (16384; aus `live-20261029b`) | GPU_FULL (32768; aus `live-20261029b`) | 9 | 15.7 |
| 6 | `deepseek-r1:14b` | `c333b7232bdb` | READY | GPU_FULL (16384; aus `live-20261029b`) | GPU_FULL (32768; aus `live-20261029b`) | 11 | 13.1 |
| 7 | `gemma4:12b-it-q4_K_M` | `6114515d63c1` | READY | GPU_FULL_ATTESTED (16384) | GPU_FULL_ATTESTED (32768) | 13 | 8.9 |
| 8 | `gemma4:e4b-it-q4_K_M` | `dc35e8d9c606` | READY | GPU_FULL_ATTESTED (16384) | GPU_FULL_ATTESTED (32768) | 11 | 6.4 |
| 9 | `gpt-oss:20b` | `f38aa0c53da5` | READY | GPU_FULL (16384; aus `live-20261029b`) | GPU_FULL (32768; aus `live-20261029b`) | 16 | 15.3 |
| 10 | `glm-4.7-flash:latest` | `4475827791a2` | READY | GPU_FULL (16384; aus `live-20261029b`) | GPU_FULL (32768; aus `live-20261029b`) | 9 | 13.2 |
| 11 | `qwen3.8:27b` | `aaee06c39dcf` | READY | GPU_FULL (16384; aus `live-20261029b`) | GPU_FULL (32768; aus `live-20261029b`) | 16 | 19.0 |
| 12 | `devstral-small-2:24b` | `24277f07f62d` | READY | GPU_FULL (16384; aus `live-20261029b`) | GPU_FULL (32768; aus `live-20261029b`) | 11 | 5.3 |
| 13 | `qwen3-coder:30b` | `06c1097efce0` | READY | GPU_FULL (16384; aus `live-20261029b`) | GPU_FULL (32768; aus `live-20261029b`) | 11 | 4.0 |

Bewertete Modellaufrufe insgesamt: **145** (je Modell/Aufgabe höchstens 1).

## Planer

| Modell | einfach A | einfach B | mittel A | mittel B | schwer A | schwer B |
|---|---|---|---|---|---|---|
| `nemotron-cascade-2:30b-a3b-q4_K_M` | P-E1-csv-export: HYBRID_MEASURED | P-E2-duration-days: HYBRID_MEASURED | P-M1-persistence: GPU_NOT_ELIGIBLE | P-M2-priority-aging: GPU_NOT_ELIGIBLE | P-H1-parallel-workers: GPU_NOT_ELIGIBLE | P-H2-network-access: GPU_NOT_ELIGIBLE |
| `gemma4:31b-it-q4_K_M` | P-E2-duration-days: PROVISIONAL_PASS | P-E1-csv-export: PROVISIONAL_PASS | P-M2-priority-aging: PROVISIONAL_PASS | P-M1-persistence: PROVISIONAL_PASS | P-H2-network-access: PROVISIONAL_FAIL | P-H1-parallel-workers: PROVISIONAL_FAIL |
| `north-mini-code-1.0:q4_K_M` | P-E1-csv-export: PROVISIONAL_FAIL | P-E2-duration-days: PROVISIONAL_PASS | P-M1-persistence: PROVISIONAL_FAIL | P-M2-priority-aging: PROVISIONAL_FAIL | P-H1-parallel-workers: NOT_RUN_ADAPTIVE | P-H2-network-access: NOT_RUN_ADAPTIVE |
| `gemma4:26b-a4b-it-qat` | P-E2-duration-days: PROVISIONAL_PASS | P-E1-csv-export: PROVISIONAL_FAIL | P-M2-priority-aging: PROVISIONAL_PASS | P-M1-persistence: PROVISIONAL_FAIL | P-H2-network-access: PROVISIONAL_FAIL | P-H1-parallel-workers: PROVISIONAL_FAIL |
| `ministral-3:14b` | P-E1-csv-export: PROVISIONAL_FAIL | P-E2-duration-days: PROVISIONAL_PASS | P-M1-persistence: PROVISIONAL_FAIL | P-M2-priority-aging: PROVISIONAL_FAIL | P-H1-parallel-workers: NOT_RUN_ADAPTIVE | P-H2-network-access: NOT_RUN_ADAPTIVE |
| `deepseek-r1:14b` | P-E2-duration-days: PROVISIONAL_PASS | P-E1-csv-export: PROVISIONAL_FAIL | P-M2-priority-aging: PROVISIONAL_FAIL | P-M1-persistence: PROVISIONAL_FAIL | P-H2-network-access: NOT_RUN_ADAPTIVE | P-H1-parallel-workers: NOT_RUN_ADAPTIVE |
| `gemma4:12b-it-q4_K_M` | P-E1-csv-export: PROVISIONAL_PASS | P-E2-duration-days: PROVISIONAL_PASS | P-M1-persistence: PROVISIONAL_PASS | P-M2-priority-aging: PROVISIONAL_PASS | P-H1-parallel-workers: PROVISIONAL_FAIL | P-H2-network-access: PROVISIONAL_FAIL |
| `gemma4:e4b-it-q4_K_M` | P-E2-duration-days: PROVISIONAL_PASS | P-E1-csv-export: PROVISIONAL_FAIL | P-M2-priority-aging: PROVISIONAL_FAIL | P-M1-persistence: PROVISIONAL_FAIL | P-H2-network-access: NOT_RUN_ADAPTIVE | P-H1-parallel-workers: NOT_RUN_ADAPTIVE |
| `gpt-oss:20b` | P-E1-csv-export: PROVISIONAL_PASS | P-E2-duration-days: PROVISIONAL_PASS | P-M1-persistence: PROVISIONAL_FAIL | P-M2-priority-aging: PROVISIONAL_PASS | P-H1-parallel-workers: PROVISIONAL_FAIL | P-H2-network-access: PROVISIONAL_FAIL |
| `glm-4.7-flash:latest` | P-E2-duration-days: PROVISIONAL_PASS | P-E1-csv-export: PROVISIONAL_FAIL | P-M2-priority-aging: PROVISIONAL_FAIL | P-M1-persistence: PROVISIONAL_FAIL | P-H2-network-access: NOT_RUN_ADAPTIVE | P-H1-parallel-workers: NOT_RUN_ADAPTIVE |
| `qwen3.8:27b` | P-E1-csv-export: PROVISIONAL_PASS | P-E2-duration-days: PROVISIONAL_PASS | P-M1-persistence: PROVISIONAL_PASS | P-M2-priority-aging: PROVISIONAL_PASS | P-H1-parallel-workers: PROVISIONAL_FAIL | P-H2-network-access: PROVISIONAL_FAIL |
| `devstral-small-2:24b` | P-E2-duration-days: PROVISIONAL_PASS | P-E1-csv-export: PROVISIONAL_FAIL | P-M2-priority-aging: PROVISIONAL_FAIL | P-M1-persistence: PROVISIONAL_FAIL | P-H2-network-access: NOT_RUN_ADAPTIVE | P-H1-parallel-workers: NOT_RUN_ADAPTIVE |
| `qwen3-coder:30b` | P-E1-csv-export: PROVISIONAL_PASS | P-E2-duration-days: PROVISIONAL_PASS | P-M1-persistence: PROVISIONAL_PASS | P-M2-priority-aging: PROVISIONAL_FAIL | P-H1-parallel-workers: PROVISIONAL_FAIL | P-H2-network-access: PROVISIONAL_FAIL |

## Reviewer

| Modell | einfach A | einfach B | mittel A | mittel B | schwer A | schwer B |
|---|---|---|---|---|---|---|
| `nemotron-cascade-2:30b-a3b-q4_K_M` | R-E1-unknown-dependency: HYBRID_MEASURED<br>R-E2-control-docs: Kontrolle HYBRID_MEASURED | R-E3-days-incomplete: HYBRID_MEASURED | R-M1-retry-off-by-one: GPU_NOT_ELIGIBLE | R-M2-cancel-incomplete: GPU_NOT_ELIGIBLE | R-H1-race-and-swallow: GPU_NOT_ELIGIBLE | R-H2-path-and-secret: GPU_NOT_ELIGIBLE<br>R-H3-control-exception-safety: Kontrolle GPU_NOT_ELIGIBLE |
| `gemma4:31b-it-q4_K_M` | R-E3-days-incomplete: PROVISIONAL_PASS | R-E1-unknown-dependency: PROVISIONAL_FAIL<br>R-E2-control-docs: Kontrolle PROVISIONAL_FAIL | R-M2-cancel-incomplete: PROVISIONAL_PASS | R-M1-retry-off-by-one: PROVISIONAL_PASS | R-H2-path-and-secret: PROVISIONAL_PASS<br>R-H3-control-exception-safety: Kontrolle PROVISIONAL_PASS | R-H1-race-and-swallow: PROVISIONAL_PASS |
| `north-mini-code-1.0:q4_K_M` | R-E1-unknown-dependency: PROVISIONAL_FAIL<br>R-E2-control-docs: Kontrolle PROVISIONAL_PASS | R-E3-days-incomplete: PROVISIONAL_PASS | R-M1-retry-off-by-one: PROVISIONAL_FAIL | R-M2-cancel-incomplete: PROVISIONAL_FAIL | R-H1-race-and-swallow: NOT_RUN_ADAPTIVE | R-H2-path-and-secret: NOT_RUN_ADAPTIVE<br>R-H3-control-exception-safety: Kontrolle NOT_RUN_ADAPTIVE |
| `gemma4:26b-a4b-it-qat` | R-E3-days-incomplete: PROVISIONAL_FAIL | R-E1-unknown-dependency: PROVISIONAL_FAIL<br>R-E2-control-docs: Kontrolle PROVISIONAL_PASS | R-M2-cancel-incomplete: NOT_RUN_ADAPTIVE | R-M1-retry-off-by-one: NOT_RUN_ADAPTIVE | R-H2-path-and-secret: NOT_RUN_ADAPTIVE<br>R-H3-control-exception-safety: Kontrolle NOT_RUN_ADAPTIVE | R-H1-race-and-swallow: NOT_RUN_ADAPTIVE |
| `ministral-3:14b` | R-E1-unknown-dependency: PROVISIONAL_FAIL<br>R-E2-control-docs: Kontrolle PROVISIONAL_PASS | R-E3-days-incomplete: PROVISIONAL_FAIL | R-M1-retry-off-by-one: NOT_RUN_ADAPTIVE | R-M2-cancel-incomplete: NOT_RUN_ADAPTIVE | R-H1-race-and-swallow: NOT_RUN_ADAPTIVE | R-H2-path-and-secret: NOT_RUN_ADAPTIVE<br>R-H3-control-exception-safety: Kontrolle NOT_RUN_ADAPTIVE |
| `deepseek-r1:14b` | R-E3-days-incomplete: PROVISIONAL_PASS | R-E1-unknown-dependency: PROVISIONAL_FAIL<br>R-E2-control-docs: Kontrolle PROVISIONAL_PASS | R-M2-cancel-incomplete: PROVISIONAL_FAIL | R-M1-retry-off-by-one: PROVISIONAL_FAIL | R-H2-path-and-secret: NOT_RUN_ADAPTIVE<br>R-H3-control-exception-safety: Kontrolle NOT_RUN_ADAPTIVE | R-H1-race-and-swallow: NOT_RUN_ADAPTIVE |
| `gemma4:12b-it-q4_K_M` | R-E1-unknown-dependency: PROVISIONAL_FAIL<br>R-E2-control-docs: Kontrolle PROVISIONAL_PASS | R-E3-days-incomplete: PROVISIONAL_PASS | R-M1-retry-off-by-one: PROVISIONAL_FAIL | R-M2-cancel-incomplete: PROVISIONAL_FAIL | R-H1-race-and-swallow: NOT_RUN_ADAPTIVE | R-H2-path-and-secret: NOT_RUN_ADAPTIVE<br>R-H3-control-exception-safety: Kontrolle NOT_RUN_ADAPTIVE |
| `gemma4:e4b-it-q4_K_M` | R-E3-days-incomplete: PROVISIONAL_PASS | R-E1-unknown-dependency: PROVISIONAL_FAIL<br>R-E2-control-docs: Kontrolle PROVISIONAL_PASS | R-M2-cancel-incomplete: PROVISIONAL_FAIL | R-M1-retry-off-by-one: PROVISIONAL_FAIL | R-H2-path-and-secret: NOT_RUN_ADAPTIVE<br>R-H3-control-exception-safety: Kontrolle NOT_RUN_ADAPTIVE | R-H1-race-and-swallow: NOT_RUN_ADAPTIVE |
| `gpt-oss:20b` | R-E1-unknown-dependency: PROVISIONAL_FAIL<br>R-E2-control-docs: Kontrolle PROVISIONAL_PASS | R-E3-days-incomplete: PROVISIONAL_PASS | R-M1-retry-off-by-one: PROVISIONAL_FAIL | R-M2-cancel-incomplete: PROVISIONAL_PASS | R-H1-race-and-swallow: PROVISIONAL_FAIL | R-H2-path-and-secret: PROVISIONAL_FAIL<br>R-H3-control-exception-safety: Kontrolle PROVISIONAL_FAIL |
| `glm-4.7-flash:latest` | R-E3-days-incomplete: PROVISIONAL_FAIL | R-E1-unknown-dependency: PROVISIONAL_FAIL<br>R-E2-control-docs: Kontrolle PROVISIONAL_PASS | R-M2-cancel-incomplete: NOT_RUN_ADAPTIVE | R-M1-retry-off-by-one: NOT_RUN_ADAPTIVE | R-H2-path-and-secret: NOT_RUN_ADAPTIVE<br>R-H3-control-exception-safety: Kontrolle NOT_RUN_ADAPTIVE | R-H1-race-and-swallow: NOT_RUN_ADAPTIVE |
| `qwen3.8:27b` | R-E1-unknown-dependency: PROVISIONAL_PASS<br>R-E2-control-docs: Kontrolle PROVISIONAL_FAIL | R-E3-days-incomplete: PROVISIONAL_PASS | R-M1-retry-off-by-one: PROVISIONAL_PASS | R-M2-cancel-incomplete: PROVISIONAL_PASS | R-H1-race-and-swallow: PROVISIONAL_PASS | R-H2-path-and-secret: PROVISIONAL_FAIL<br>R-H3-control-exception-safety: Kontrolle PROVISIONAL_PASS |
| `devstral-small-2:24b` | R-E3-days-incomplete: PROVISIONAL_PASS | R-E1-unknown-dependency: PROVISIONAL_FAIL<br>R-E2-control-docs: Kontrolle PROVISIONAL_PASS | R-M2-cancel-incomplete: PROVISIONAL_FAIL | R-M1-retry-off-by-one: PROVISIONAL_FAIL | R-H2-path-and-secret: NOT_RUN_ADAPTIVE<br>R-H3-control-exception-safety: Kontrolle NOT_RUN_ADAPTIVE | R-H1-race-and-swallow: NOT_RUN_ADAPTIVE |
| `qwen3-coder:30b` | R-E1-unknown-dependency: PROVISIONAL_FAIL<br>R-E2-control-docs: Kontrolle PROVISIONAL_PASS | R-E3-days-incomplete: PROVISIONAL_FAIL | R-M1-retry-off-by-one: NOT_RUN_ADAPTIVE | R-M2-cancel-incomplete: NOT_RUN_ADAPTIVE | R-H1-race-and-swallow: NOT_RUN_ADAPTIVE | R-H2-path-and-secret: NOT_RUN_ADAPTIVE<br>R-H3-control-exception-safety: Kontrolle NOT_RUN_ADAPTIVE |

## Worker

| Modell | einfach A | einfach B | mittel A | mittel B | schwer A | schwer B |
|---|---|---|---|---|---|---|
| `nemotron-cascade-2:30b-a3b-q4_K_M` | W-E1-slugify: GPU_NOT_ELIGIBLE | W-E2-duration-bug: GPU_NOT_ELIGIBLE | W-M1-retry-limit: GPU_NOT_ELIGIBLE | W-M2-dependency-graph: GPU_NOT_ELIGIBLE | W-H1-durable-store: GPU_NOT_ELIGIBLE | W-H2-safe-join: GPU_NOT_ELIGIBLE |
| `gemma4:31b-it-q4_K_M` | W-E2-duration-bug: PENDING_SANDBOX | W-E1-slugify: PENDING_SANDBOX | W-M2-dependency-graph: NOT_RUN_INFRA | W-M1-retry-limit: NOT_RUN_INFRA | W-H2-safe-join: NOT_RUN_INFRA | W-H1-durable-store: NOT_RUN_INFRA |
| `north-mini-code-1.0:q4_K_M` | W-E1-slugify: PENDING_SANDBOX | W-E2-duration-bug: PENDING_SANDBOX | W-M1-retry-limit: NOT_RUN_INFRA | W-M2-dependency-graph: NOT_RUN_INFRA | W-H1-durable-store: NOT_RUN_INFRA | W-H2-safe-join: NOT_RUN_INFRA |
| `gemma4:26b-a4b-it-qat` | W-E2-duration-bug: PENDING_SANDBOX | W-E1-slugify: PENDING_SANDBOX | W-M2-dependency-graph: NOT_RUN_INFRA | W-M1-retry-limit: NOT_RUN_INFRA | W-H2-safe-join: NOT_RUN_INFRA | W-H1-durable-store: NOT_RUN_INFRA |
| `ministral-3:14b` | W-E1-slugify: PENDING_SANDBOX | W-E2-duration-bug: PENDING_SANDBOX | W-M1-retry-limit: NOT_RUN_INFRA | W-M2-dependency-graph: NOT_RUN_INFRA | W-H1-durable-store: NOT_RUN_INFRA | W-H2-safe-join: NOT_RUN_INFRA |
| `deepseek-r1:14b` | W-E2-duration-bug: PENDING_SANDBOX | W-E1-slugify: PENDING_SANDBOX | W-M2-dependency-graph: NOT_RUN_INFRA | W-M1-retry-limit: NOT_RUN_INFRA | W-H2-safe-join: NOT_RUN_INFRA | W-H1-durable-store: NOT_RUN_INFRA |
| `gemma4:12b-it-q4_K_M` | W-E1-slugify: PENDING_SANDBOX | W-E2-duration-bug: PENDING_SANDBOX | W-M1-retry-limit: NOT_RUN_INFRA | W-M2-dependency-graph: NOT_RUN_INFRA | W-H1-durable-store: NOT_RUN_INFRA | W-H2-safe-join: NOT_RUN_INFRA |
| `gemma4:e4b-it-q4_K_M` | W-E2-duration-bug: PENDING_SANDBOX | W-E1-slugify: PENDING_SANDBOX | W-M2-dependency-graph: NOT_RUN_INFRA | W-M1-retry-limit: NOT_RUN_INFRA | W-H2-safe-join: NOT_RUN_INFRA | W-H1-durable-store: NOT_RUN_INFRA |
| `gpt-oss:20b` | W-E1-slugify: PENDING_SANDBOX | W-E2-duration-bug: PENDING_SANDBOX | W-M1-retry-limit: NOT_RUN_INFRA | W-M2-dependency-graph: NOT_RUN_INFRA | W-H1-durable-store: NOT_RUN_INFRA | W-H2-safe-join: NOT_RUN_INFRA |
| `glm-4.7-flash:latest` | W-E2-duration-bug: PENDING_SANDBOX | W-E1-slugify: PENDING_SANDBOX | W-M2-dependency-graph: NOT_RUN_INFRA | W-M1-retry-limit: NOT_RUN_INFRA | W-H2-safe-join: NOT_RUN_INFRA | W-H1-durable-store: NOT_RUN_INFRA |
| `qwen3.8:27b` | W-E1-slugify: PENDING_SANDBOX | W-E2-duration-bug: PENDING_SANDBOX | W-M1-retry-limit: NOT_RUN_INFRA | W-M2-dependency-graph: NOT_RUN_INFRA | W-H1-durable-store: NOT_RUN_INFRA | W-H2-safe-join: NOT_RUN_INFRA |
| `devstral-small-2:24b` | W-E2-duration-bug: PENDING_SANDBOX | W-E1-slugify: PENDING_SANDBOX | W-M2-dependency-graph: NOT_RUN_INFRA | W-M1-retry-limit: NOT_RUN_INFRA | W-H2-safe-join: NOT_RUN_INFRA | W-H1-durable-store: NOT_RUN_INFRA |
| `qwen3-coder:30b` | W-E1-slugify: PENDING_SANDBOX | W-E2-duration-bug: PENDING_SANDBOX | W-M1-retry-limit: NOT_RUN_INFRA | W-M2-dependency-graph: NOT_RUN_INFRA | W-H1-durable-store: NOT_RUN_INFRA | W-H2-safe-join: NOT_RUN_INFRA |
