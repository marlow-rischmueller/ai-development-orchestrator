# Modellmessungen 03.11.2026 (Nutzerfreigabe RTX-3090-Ti-PC, Sitzung 03.11. vormittags)

Nur Metadaten. Rohantworten, Prompts und Antworten liegen unverändert im privaten
Ergebnisordner `\\192.168.178.41\DevShare\AIDO\OllamaBenchmarks\campaigns\<kampagne>\cases\…`
(nicht in Git). Einmal-Regel: globales Ledger je Modelldigest × Aufgabe (kampagnenübergreifend).

## Umgebung

- Ollama **0.40.13** (Server-API; Konfigurationsnotiz nannte 0.40.12), Endpunkt laut lokaler
  Konfiguration; 13 lokale Modelle, **alle Digests = historisches Ledger**, nichts installiert,
  aktualisiert oder ersetzt. Inventar: `aidobench inventory` 10:57 UTC.
- Eingefrorene Harness: detached Worktree `C:\Users\Darts\Projects\aobw-wv2` auf `a2eecd1`
  (Harness-Digest worker-v2 `f4b03276…`, reviewer-v2 `85426e7f…`).
- Ablauf strikt nacheinander, nie zwei Modelle geladen (Läufer prüft `/api/ps`, `CONTENDED`
  verboten); Reviewer-v2 startete erst nach Prozessende von Runde 1.

## worker-v2 Runde 1 – `wv2-r1-20261103` (12 Aufrufe, Profil W)

Profil W: `num_ctx` 32768, temperature 0.2, top_p 0.9, `num_predict` 16384, think off,
seed 20261029. Fassung je Fall eingefroren im Plan (gegengewichtet). `W2-M5-event-feed`
**gesperrt** (W7-Befunde ungeklärt), in keiner Runde gemessen.

| Modell (Digest) | GPU | Aufgabe | Fassung | Prompt-Tokens | Ausgabe-Tokens | Tok/s | Wand-s | Status |
|---|---|---|---|---|---|---|---|---|
| `qwen3-coder:30b` (`06c1097efce0`) | GPU_FULL, 21,7 GB | W2-E1-config-env | detailed | 6272 | 1438 | 141 | 12,0 | PENDING_SANDBOX |
| | | W2-E2-workspace-list | goal | 5867 | 1049 | 136 | 9,5 | PENDING_SANDBOX |
| | | W2-M1-due-date-migration | detailed | 6318 | 5265 | 141 | 39,4 | PENDING_SANDBOX |
| | | W2-M2-task-tags | goal | 5890 | 3717 | 148 | 27,2 | PENDING_SANDBOX |
| | | W2-H5-safe-zip | detailed | 6255 | 1881 | 148 | 14,7 | PENDING_SANDBOX |
| | | W2-H6-workspace-guard | goal | 5962 | 2155 | 147 | 16,6 | PENDING_SANDBOX |
| `qwen3.8:27b` (`aaee06c39dcf`) | GPU_FULL, 17,4 GB | W2-E1-config-env | goal | 6302 | 1151 | 103 | 15,5 | PENDING_SANDBOX |
| | | W2-E2-workspace-list | detailed | 6410 | 761 | 98 | 12,5 | PENDING_SANDBOX |
| | | W2-M1-due-date-migration | goal | 6243 | 4321 | 111 | 43,4 | PENDING_SANDBOX |
| | | W2-M2-task-tags | detailed | 6508 | 4091 | 112 | 41,1 | PENDING_SANDBOX |
| | | W2-H5-safe-zip | goal | 6300 | 2590 | 97 | 31,5 | PENDING_SANDBOX |
| | | W2-H6-workspace-guard | detailed | 6570 | 1808 | 98 | 23,2 | PENDING_SANDBOX |

Alle 12 mit `done_reason=stop` (keine Abschneidung), Ladezeit je Modell ≈ 1 min, gesamt
10:58:45–11:06:01 UTC. Alle Antworten parsen als JSON-Edits; hostseitiges Text-Screening
(`aidobench.evaluation.screen`) ohne Treffer. **Objektiv noch unbewertet** (Sandbox-Gate offen).

## reviewer-order-v2 – `rv2-20261103` (4 Aufrufe, Profil A, 16k)

| Modell | GPU | Aufgabe | Wand-s | Stichwort-Vorprüfung |
|---|---|---|---|---|
| `gemma4:31b-it-q4_K_M` (`17ba34c06c80`) | GPU_FULL_ATTESTED (16384) | R-E2-control-docs-v2 | 4,8 | bestanden |
| | | R-E2-negative-id-order-v2 | 9,9 | **nicht bestanden** |
| `qwen3.8:27b` (`aaee06c39dcf`) | GPU_FULL | R-E2-control-docs-v2 | 5,7 | bestanden |
| | | R-E2-negative-id-order-v2 | 10,3 | bestanden |

Stichwortprüfung ist nur Vorfilter (bekannt unvollständig, L1–L15); Inhaltsurteil erst über
blinde Bewertung (`evalround`). n = 1 je Zelle, keine Signifikanz.

## Adaptive Entscheidung nach Runde 1

Regel CAMPAIGN_PREP §4.5: Runde 2, wenn objektiv ≥ 2/6 (davon ≥ 1 mittel/schwer) **oder**
≥ 3/6 im Inhaltsurteil ≥ 70. Objektive Ergebnisse fehlen (Sandbox-Gate); Inhaltsurteil eines
blinden Claude-Bewerters (Codex-Hälfte wegen Limit entfallen – Abweichung vom Protokoll):
`qwen3.8:27b` 4/6 ≥ 70 → **Runde 2**; `qwen3-coder:30b` 0/6 → **Stopp** (Wiederaufnahme nur bei
objektiv ≥ 2/6). Bewertung: [LOCAL_MODEL_ASSESSMENT_20261103.md](LOCAL_MODEL_ASSESSMENT_20261103.md).

## worker-v2 Runde 2 – `wv2-r2-q38-20261103` (11 Aufrufe, nur `qwen3.8:27b`)

Gleiche Harness/Profil. `--models "qwen3.8:27b"` allein → Index 0, daher Fassungen gegenüber
einer Zuordnung als Modell 1 gespiegelt (je Paar weiterhin eine Ziel- und eine Detailfassung).
Eine spätere Runde 2 für ein zweites Modell muss `--models "qwen3.8:27b,<modell>"` verwenden
(Ledger überspringt die schon gemessenen `qwen3.8`-Fälle), damit die Gegengewichtung stimmt.
11:46–11:50 UTC, alle `done_reason=stop`, GPU_FULL.

| Aufgabe | Fassung | Prompt-T. | Ausgabe-T. | Tok/s | Wand-s |
|---|---|---|---|---|---|
| W2-E3-backoff-bug | goal | 6081 | 598 | 106 | 9,8 |
| W2-E4-paging-bug | detailed | 6399 | 1472 | 114 | 17,5 |
| W2-E5-config-validation | goal | 6202 | 1991 | 111 | 22,3 |
| W2-E6-api-errors | detailed | 6441 | 2397 | 114 | 25,5 |
| W2-M3-cursor-pagination | goal | 6253 | 2904 | 109 | 31,1 |
| W2-M4-dependency-update | goal | 6248 | 1196 | 104 | 16,2 |
| W2-M6-retry-scheduling | detailed | 6586 | 3821 | 98 | 44,0 |
| W2-H1-lease-fencing | detailed | 6598 | 2473 | 108 | 27,8 |
| W2-H2-claim-cap | goal | 6247 | 1401 | 99 | 18,9 |
| W2-H3-resumable-archive | goal | 6274 | 1955 | 100 | 24,2 |
| W2-H4-atomic-export | detailed | 6730 | 3777 | 109 | 39,8 |

Alle parsen, Screening ohne Treffer, `PENDING_SANDBOX`.

## Noch offen

- Verbraucht: 23 von höchstens 36 Worker-v2-Aufrufen, 4 von 4 Reviewer-v2-Aufrufen.
- Sandbox-Ausführung der 23 neuen und 24 alten Antworten: Exporte lokal unter
  `%LOCALAPPDATA%\AIDO\benchmark-import\{wv2-r1-20261103,wv2-r2-q38-20261103,old24-live-20261029b,old24-live-20261030a}`
  (Manifeste mit `approval: null`, **nicht ausgeführt** – Gate WSB17-EXT offen).
