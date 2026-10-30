# Fehlgeschlagene Aufgaben mit Wartezeit wiederholen

Schlägt eine laufende Aufgabe fehl, soll sie automatisch erneut eingeplant werden – aber erst
nach einer Wartezeit und nur begrenzt oft.

## Betroffene Dateien

- `taskhub/scheduler.py`: neue Funktion `fail`, Parameter `now` für `next_ready`/`claim_next`.
- `taskhub/store.py`: Wartezeit speichern und lesen (z. B. Tabelle
  `retry_after(task_id TEXT PRIMARY KEY, not_before REAL)` per `CREATE TABLE IF NOT EXISTS`).
- Wiederverwenden: `Store.transition` (Compare-and-set, zählt `attempts` beim Start hoch),
  `taskhub.retry.backoff(attempt)`, `Status`, `ready`.

## Anforderungen

1. `fail(store, task_id, error, *, now, retry_limit)`:
   - `store.transition(task_id, RUNNING, FAILED, error=error)` (wirft bei falschem Status),
   - `attempts` zählt die Starts; die *n*-te Wiederholung ist erlaubt, solange
     `attempts <= retry_limit` gilt (nach dem ersten Start und `retry_limit=0` also keine),
   - dann `FAILED → QUEUED` und `not_before = now + backoff(attempts)` – beides in **einer**
     Transaktion speichern, ein Ereignis `status:queued` schreiben,
   - sonst bleibt die Aufgabe `failed`.
2. `ready(...)` bzw. `next_ready(store, now=None)`: zusätzlich nur Aufgaben, deren
   `not_before` ≤ `now` ist (oder die keinen Eintrag haben). `now=None` → `time.time()` zum
   Zeitpunkt des Aufrufs. `claim_next(store, now=None)` reicht `now` durch.
3. Bestehendes Verhalten (Abhängigkeiten, Priorität, Id) bleibt unverändert.

## Randfälle

- Erste Wiederholung wartet `backoff(1)` = 1 s, zweite `backoff(2)` = 2 s.
- Eine andere Aufgabe darf während der Wartezeit gestartet werden.
- `fail` auf eine nicht laufende Aufgabe ändert nichts.
- Testbarkeit: `import time` und `time.time()` innerhalb von `next_ready` aufrufen (keine
  Umbenennung per `from time import time as …`, nichts beim Import merken) – die Tests
  ersetzen `time.time`.

## Akzeptanzkriterien

- Bestehende Tests bestehen; neue Tests für Wartezeit, wachsende Wartezeit, Grenze,
  falschen Status, Standardzeit und Persistenz.
