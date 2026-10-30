# Fehlerbehandlung der Aufgaben-API verbessern

Die Handler in `taskhub.api` sollen fehlerhafte Anfragen sauber beantworten, statt
Ausnahmen durchzureichen oder fragwürdige Daten zu speichern.

## Ziel und Akzeptanzkriterien

1. `get_task`: unbekannte Aufgabe → 404, formal ungültige Id (nicht passend zu
   `ID_PATTERN` oder kein Text) → 400, sonst wie bisher 200. Fehler immer als
   `{"error": "<Text>"}`.
2. `create_task` lehnt mit 400 ab: Nutzdaten, die kein Objekt (Dict) sind; Titel mit mehr
   als 200 Zeichen (nach Entfernen umgebender Leerzeichen); doppelte Abhängigkeiten; eine
   Abhängigkeit auf sich selbst.
3. Bei jedem Fehler wird nichts gespeichert. Bestehendes Verhalten bleibt sonst erhalten.
