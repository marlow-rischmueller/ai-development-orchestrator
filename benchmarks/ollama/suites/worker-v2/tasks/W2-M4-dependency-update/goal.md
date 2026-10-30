# Abhängigkeiten ändern ohne Zyklen

Nutzer sollen die Abhängigkeiten einer wartenden Aufgabe nachträglich ändern können, ohne
dass dabei Zyklen entstehen, die den Scheduler blockieren würden.

## Ziel und Akzeptanzkriterien

1. Neuer Handler `taskhub.api.update_dependencies(store, task_id, depends_on)` ersetzt die
   Abhängigkeiten und antwortet `(200, task_out(task))`. Die Änderung ist dauerhaft.
2. Unbekannte Aufgabe → 404. `depends_on` keine Liste von Ids, unbekannte Ids, eigene Id oder
   Doppelte → 400. Nur Aufgaben im Status `queued` dürfen geändert werden, sonst 409.
3. Würde ein Zyklus entstehen (direkt oder über mehrere Aufgaben), wird mit 409 und einer
   Meldung, die das Wort `cycle` enthält, abgelehnt. Gemeinsame Abhängigkeiten ohne Zyklus
   (Raute) sind erlaubt.
4. Bei jeder Ablehnung bleibt der gespeicherte Zustand unverändert.
