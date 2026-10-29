# Begrenzte Wiederholungen und Fehlertext im Scheduler

Bisher endet ein fehlgeschlagener Versuch in `run_once` sofort mit `FAILED`, und eine
Ausnahme des Workers bricht `run_once` ab und lässt die Aufgabe in `RUNNING` stehen.

## Akzeptanzkriterien

1. `run_once(store, worker, max_attempts=1)` bekommt den neuen Parameter `max_attempts`
   (Gesamtzahl der Versuche, Standard 1 = bisheriges Verhalten; Werte < 1 → `ValueError`).
2. Schlägt ein Versuch fehl und `task.attempts < max_attempts`, geht die Aufgabe zurück nach
   `QUEUED` (späterer neuer Versuch); sonst nach `FAILED`.
3. Wirft der Worker eine Ausnahme, zählt das als fehlgeschlagener Versuch: kein Abbruch von
   `run_once`, die Aufgabe bleibt nie in `RUNNING`.
4. `Task` erhält das Feld `last_error: str | None = None`. Bei einer Ausnahme steht dort
   `"<Klassenname>: <Meldung>"`, bei `False` vom Worker `"worker reported failure"`, nach einem
   erfolgreichen Versuch wieder `None`.
5. Statuswechsel laufen weiterhin ausschließlich über `Store.transition`.
6. Alle vorhandenen Tests bestehen; neue Tests für Wiederholung und Ausnahme sind erwünscht.
