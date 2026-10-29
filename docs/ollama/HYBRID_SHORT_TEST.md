# Hybrid-Kurztest (CPU+GPU) – getrennt von den GPU-Profilen

Kampagne `hybrid-20261030a` · Protokoll 2.0 · Harness `1541d04625b9` · Plan erstellt 2026-10-29T22:56:16+00:00

Profil H: num_ctx [16384], Sampling {'temperature': 0.2, 'top_p': 0.9}, Denken aus (wie A). Gemessen nur, wenn das Modell allein und teilweise auf der CPU geladen war; GPU-Anteil = `size_vram/size` laut `/api/ps` direkt vor dem Aufruf. Einzelmessung, kein Eignungsnachweis, kein Export nach AIDO; nicht mit A/B vergleichbar ohne diesen Hinweis.

| Modell | Digest | Aufgabe | Ergebnis | GPU-Status | GPU-Anteil | num_ctx | Laden s | Warm-up s | Wandzeit s | Serverzeit s | Prompt-Token (tok/s) | Ausgabe-Token | Token/s | Ende |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `nemotron-cascade-2:30b-a3b-q4_K_M` | `e0705e3fe8f7` | P-E1-csv-export | PROVISIONAL_FAIL | HYBRID | 91% | 16384 | 81.8 | 0.5 | 6.3 | 6.2 | 1028 (1178.9) | 603 | 113.8 | stop |
