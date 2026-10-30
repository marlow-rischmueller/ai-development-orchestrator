# Aufgaben gleichzeitig und begrenzt vergeben

Mehrere Worker-Prozesse rufen gleichzeitig `taskhub.scheduler.claim_next` auf derselben
Datenbank auf. Heute kann das zu Ausnahmen führen, und es gibt keine Obergrenze für
gleichzeitig laufende Aufgaben.

## Ziel und Akzeptanzkriterien

1. `claim_next(store, *, max_running=None)` startet die nächste bereite Aufgabe (Regeln wie
   bisher: Abhängigkeiten erledigt, Priorität, Id) und gibt sie zurück, sonst `None`.
2. Bei gleichzeitigen Aufrufen aus mehreren Threads/Prozessen wird keine Aufgabe doppelt
   gestartet, und es entsteht keine Ausnahme (weder `Conflict` noch „database is locked“).
3. Mit `max_running=n` laufen nie mehr als `n` Aufgaben gleichzeitig – auch unter
   Nebenläufigkeit. Ist die Grenze erreicht, liefert `claim_next` `None`. `n < 1` →
   `ValueError`.
4. Die Zählung der Versuche (`attempts`) und die Ereignisse bleiben korrekt.
