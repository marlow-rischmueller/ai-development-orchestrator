# WSB19 – Live-Plan nach Einrichtung des Ausgabe-VHDX (vorbereitet, NICHT ausgeführt)

Ersetzt WSB18_LIVE_PLAN.md. Voraussetzungen: VHDX eingerichtet (VHDX_OUTPUT_VOLUME.md §3, eigene
Freigabe), unabhängiges Review des Codes **mit freigebendem Ergebnis**, Freigabe der Live-Starts.
Nur vertrauenswürdiger Code. Ausführung aus einem sauberen detached Worktree auf dem geprüften SHA,
`PYTHONPATH=<wt>\src;<wt>\benchmarks\ollama`, `python -X pycache_prefix=%TEMP%\aido-pyc-<sha>`.
Nach jedem Schritt: `stopped`, `client_ended`, `cleanup_complete` = true, `io_stalled` = false,
`wsb list` leer; sonst Halt. Rohausgaben unverändert sichern (für das nächste Reviewpaket).

| # | Schritt | Starts | Erwartung |
|---|---|---|---|
| V0 | `wsb_pilot check`; `wsb_pilot volume-spec --drive W:` = gespeicherte Spezifikation; `answers release --root …` | 0 | alles gleich, Release-Block erzeugt |
| V1 | `wsb_pilot run --cases pass-probes,fail,host-timeout,output-flood,forged-valid` | 5 | alle wie erwartet, Ausgabe unter `W:\AIDO-WSB-OUT\<id>\out`, `host_exposure` je Lauf |
| V2 | Abbruch + Strg+C (`wsb9-live-plan/wsb_cancel_live.py`; Ausgabe dort noch im Lauf-Ordner) | 2 | beide `cancelled`, Stopps verifiziert |
| V3 | Referenz-Probelauf (3 Referenzen, Release-Block + `output_volume` im Manifest) | 6 | 3/3 `passed`, plausibel, settled |
| V4 | `wsb_pilot run --cases volume-fill` (zuletzt) | 1 | `output_violation`. **Nachweis der harten Grenze nur, wenn** `fill.bin` ≈ freier Platz des Volumes vor dem Lauf (Gast stieß an „Datenträger voll“, schneller als die 2-s-Abfrage) **und** `system_free_bytes` von `C:` vorher ≈ nachher; ist `fill.bin` deutlich kleiner, hat die weiche 16-MiB-Erkennung vorher gestoppt → so berichten, Grenze dann nur konstruktiv (Volume-Größe) belegt. Danach Lauf-Ordner `W:\AIDO-WSB-OUT\<id>` entfernen (ohne Linkverfolgung), `volume-spec` erneut ok |

Summe: 14 Starts. Danach: Ausführung der 47 Antworten (`run47-20261103`, 94 Starts) nur, wenn
alle Gates erfüllt sind (s. Handoff).
