# Korrektur WSB9-3 (02.11.2026): Nachweislage zum Stopp nach Strg+C

Befund des externen Reviews WSB9-EXT (auf `768de8a`, LOW, Präzision der Stoppnachweise).
Keine historischen Messwerte geändert; die Originalberichte bleiben unverändert erhalten und
tragen nur einen markierten Verweis auf diese Seite.

## Was tatsächlich gespeichert ist

Bei einem `KeyboardInterrupt` gibt `run_staged` (Code bis `716eaac`) **keinen** `SandboxRun`
zurück: Die Bereinigung läuft, danach wird die ursprüngliche Ausnahme weitergereicht – **auch
wenn die Bereinigung den Stopp nicht verifizieren konnte** (`wsb.py`, Stand `716eaac`,
Zeilen 1159–1169). Das Abbruchskript hat daher für den Strg+C-Lauf nur gespeichert:

| Lauf | Datei | gespeichert | **nicht** gespeichert |
|---|---|---|---|
| 31.10.2026 | `live-20261031/05-cancel-interrupt-0ba4b53.json` | `raised_after_cleanup: true`, 107,8 s, `list_after_interrupt: []` | `stopped`, Ereignisse, Abgleichfenster |
| 31.10.2026 (WSB8) | `live-20261031-wsb8/03-cancel-interrupt-1aba304.json` | `raised_after_cleanup: true`, 108,2 s, `list_after_interrupt: []` | dto. |
| 01.11.2026 | `live-20261101-full/03-cancel-interrupt-716eaac.json` | `raised_after_cleanup: true`, 107,5 s, `list_after_interrupt: []` | dto. |

`raised_after_cleanup` bedeutet nur: Die Ausnahme kam nach dem Bereinigungsversuch an.
`list_after_interrupt: []` ist **eine** spätere `wsb list`-Abfrage ohne Sandbox – positiv, aber
weder das interne `stopped`-Ergebnis noch ein 20-s-Ruhefenster.

## Korrekte Einordnung

- **01.11.2026, vollständige Serie:** **9 von 10 Starts** mit lauf-intern verifiziertem Stopp
  (`stopped: true` und Ereignis `stopped and verified: …` in den 8 Fällen und im Abbruchlauf).
  **Strg+C:** nach dem Bereinigungsversuch weitergereicht; die anschließende `wsb list` war
  leer; ein lauf-interner verifizierter Stopp ist **nicht gespeichert**.
- **31.10.2026 (beide Serien):** dieselbe Einschränkung für den jeweiligen Strg+C-Lauf.
- Zu stark waren daher: „10 von 10 … jeder Stopp verifiziert“ (`LIVE_RESULTS_FULL_20261101.md`,
  Status-Einträge vom 01.11. in `IMPLEMENTATION_CHECKPOINT.md`, `docs/SESSION_HANDOFF.md`,
  `docs/ollama/RESUME_20261030.md`, Auftrag `review-request-WSB9-EXT.md` – Letzterer bleibt als
  versendeter Auftrag unverändert), „Stopp zuerst ausgeführt und verifiziert“
  (`LIVE_RESULTS_20261031.md`) und „erst nach verifiziertem Stopp weitergereicht“
  (`LIVE_RESULTS_WSB8_20261031.md`). Auch „13 echte Pilot-Starts … jeder Stopp verifiziert“
  (`LIVE_RESULTS_20261031.md`) schließt den Strg+C-Lauf ein und gilt nur für 12 davon.
- Keine Isolationslücke daraus abgeleitet; es fehlt ein Nachweis, nicht ein beobachteter Fehler.

## Verbesserte Instrumentierung (Code nach `f5fb0ef`, noch nicht live ausgeführt)

- `SandboxRun.stop_checks`: je Abgleichversuch ein Datensatz mit `verified`, `completed`
  (False = Versuch abgebrochen), `quiet_window_s`, `poll_interval_s`, `limit_s`,
  `list_queries_ok`/`list_queries_failed`, `stop_calls`/`stop_errors`, `stopped_ids`,
  `last_listed`, `quiet_s`, `elapsed_s`. Ereignisse `stop verification: …` bzw.
  `stop NOT verified …`.
- `run_staged(..., on_result=...)`: erhält den endgültigen `SandboxRun` genau einmal – auch wenn
  danach ein Interrupt weitergereicht wird; ein fehlerhafter Hook ändert nichts am Ergebnis und
  ersetzt nie den Interrupt.
- Negativtests (`tests/test_wsb_sandbox.py`, Abschnitt WSB9-3): Strg+C mit nicht stoppender
  Sandbox meldet nie einen Stopp; abgebrochener Abgleich `completed: false`; fehlgeschlagene
  Listenabfragen verifizieren nie; Hook-Fehler ersetzen den Interrupt nicht.
- Neues Abbruchskript für die nächste freigegebene Live-Probe (nicht ausgeführt):
  [wsb9-live-plan/wsb_cancel_live.py](wsb9-live-plan/wsb_cancel_live.py) speichert den
  vollständigen Strg+C-`SandboxRun` samt `stop_checks` und Ereignissen und führt danach ein
  unabhängiges 20-s-Ruhefenster mit Zeitstempeln je `wsb list` durch.
