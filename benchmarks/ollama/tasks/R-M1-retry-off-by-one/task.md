# Begrenzte Wiederholungen im Scheduler

Ein fehlgeschlagener Versuch soll wiederholt werden können.

## Akzeptanzkriterien

1. `run_once(store, worker, max_attempts=1)`: `max_attempts` ist die **Gesamtzahl** der
   Versuche einer Aufgabe; Standard 1 = bisheriges Verhalten (ein Fehlschlag → `FAILED`).
2. Nach einem Fehlschlag mit weniger als `max_attempts` Versuchen geht die Aufgabe zurück
   nach `QUEUED`, sonst nach `FAILED`.
3. Tests decken Standardverhalten und Wiederholung ab; alle Tests bestehen.
