# Seitenweise Auflistung der Aufgaben korrigieren

`taskhub.api.list_tasks` liefert bei `limit`/`offset` falsche Seiten: Nutzer melden, dass die
erste Aufgabe fehlt und Seiten zu kurz sind.

## Ziel und Akzeptanzkriterien

1. `list_tasks` liefert genau die Aufgaben `offset` bis `offset + limit - 1` der (ggf. nach
   Status gefilterten) sortierten Liste; `total` ist die Anzahl nach dem Filter.
2. `limit` ist eine ganze Zahl von 1 bis 100, `offset` eine ganze Zahl ≥ 0. Andere Werte
   werden mit Status 400 und einer Fehlermeldung (`{"error": ...}`) beantwortet.
3. Ein `offset` hinter dem Ende ergibt eine leere Seite (Status 200).
