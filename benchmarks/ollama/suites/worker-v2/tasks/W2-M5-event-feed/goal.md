# Ereignis-Feed für die Oberfläche

Eine Oberfläche soll neue Ereignisse (angelegt, Statuswechsel, gelöscht …) fortlaufend
abholen können, ohne jedes Mal alle Ereignisse zu laden.

## Ziel und Akzeptanzkriterien

1. Neuer Handler `taskhub.api.list_events(store, *, since=0, kind=None, limit=100)` liefert
   `(200, {"events": [...], "next_since": n})`. Jedes Ereignis enthält `id`, `task_id`, `kind`,
   `detail`; sortiert nach `id` aufsteigend; nur Ereignisse mit `id > since`; höchstens
   `limit` Stück.
2. `next_since` ist die Id des letzten gelieferten Ereignisses bzw. `since`, wenn keines kam.
   Wer mit `next_since` weiterfragt, erhält jedes Ereignis genau einmal.
3. `kind` filtert exakt; endet `kind` auf `:`, gilt es als Präfix (`"status:"` liefert alle
   Statuswechsel). Beides vergleicht wörtlich und beachtet Groß-/Kleinschreibung (`_` und `%`
   sind gewöhnliche Zeichen).
4. Ungültige Parameter (`since` keine ganze Zahl ≥ 0, `limit` nicht 1–500, `kind` leer oder
   länger als 40 Zeichen) → 400. Die Auswahl erfolgt in der Datenbank (begrenzte Abfrage),
   nicht durch Laden aller Ereignisse: Je Aufruf liefert die Datenbank höchstens `limit` + 1
   Ereignisse an Python. Datenbankzugriffe laufen wie bisher über `Store._connect()`.
