# Stabile Seitennavigation mit Cursor

`list_tasks` blättert bisher mit `offset`. Kommen zwischen zwei Abrufen neue Aufgaben hinzu,
erscheinen Einträge doppelt oder fehlen. Clients sollen stattdessen mit einem Cursor blättern.

## Ziel und Akzeptanzkriterien

1. `list_tasks(..., cursor=None)` liefert zusätzlich `"next_cursor"`: einen Text für die
   nächste Seite oder `None`, wenn es keine weitere gibt. Mit diesem Cursor liefert der
   nächste Aufruf die direkt folgenden Aufgaben (Sortierung wie bisher: Priorität, dann Id).
2. Neue Aufgaben, die vor der aktuellen Position einsortiert werden, verschieben die
   folgenden Seiten nicht: kein Eintrag wird doppelt geliefert oder übersprungen.
3. Cursor und Statusfilter sind kombinierbar; `total` bleibt die Anzahl nach dem Filter.
4. Ungültige oder manipulierte Cursor, Cursor zusammen mit `offset > 0` und ein `limit`
   außerhalb von 1–100 werden mit 400 beantwortet. `offset` funktioniert weiter wie bisher.
