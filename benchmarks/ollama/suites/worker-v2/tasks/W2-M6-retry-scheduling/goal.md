# Fehlgeschlagene Aufgaben mit Wartezeit wiederholen

Schlägt eine laufende Aufgabe fehl, soll sie automatisch erneut eingeplant werden – aber erst
nach einer Wartezeit und nur begrenzt oft.

## Ziel und Akzeptanzkriterien

1. Neue Funktion `taskhub.scheduler.fail(store, task_id, error, *, now, retry_limit)`: Die
   Aufgabe muss laufen (`running`), sonst eine Ausnahme ohne Änderung. Sie wird mit `error` als
   `failed` gespeichert. Sind noch Wiederholungen übrig, steht sie danach wieder auf
   `queued`, darf aber erst nach `taskhub.retry.backoff(<Nummer der Wiederholung>)` Sekunden
   (ab `now`) erneut starten. `retry_limit` ist die Anzahl erlaubter Wiederholungen
   (`0` = keine). Rückgabe: die gespeicherte Aufgabe.
2. `next_ready(store, now=None)` und `claim_next(store, now=None)` berücksichtigen diese
   Wartezeit; ohne `now` gilt die aktuelle Zeit, gelesen bei jedem Aufruf über
   `time.time()` (Modul `time` importieren und `time.time()` aufrufen – die Tests ersetzen
   genau diese Funktion).
3. Die Wartezeit bleibt nach einem Neustart (neues `Store`-Objekt) erhalten; Fehlschlag und
   Wiedereinplanung erscheinen als Ereignisse.
