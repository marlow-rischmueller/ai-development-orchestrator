# Aufgaben abbrechen

Der Nutzer soll eine noch nicht erledigte Aufgabe abbrechen können, auch während sie läuft.

## Akzeptanzkriterien

1. Neuer Status `CANCELLED`; `Store.cancel(task_id)` bricht jede nicht erledigte Aufgabe ab
   (`QUEUED`, `RUNNING`, `FAILED`), `DONE` → `ConflictError`.
2. Statuswechsel bleiben atomar und konsistent mit `Store.transition` (gleiche Sperre,
   gleiche Regeln); eine abgebrochene Aufgabe kann mit `transition(CANCELLED → QUEUED)`
   wieder eingereiht werden.
3. Ein Abbruch während `run_once` darf den Scheduler nicht zum Absturz bringen.
4. Tests decken die Fälle ab; alle Tests bestehen.
