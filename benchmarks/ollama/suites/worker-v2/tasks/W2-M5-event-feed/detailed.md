# Ereignis-Feed für die Oberfläche

Eine Oberfläche soll neue Ereignisse (angelegt, Statuswechsel, gelöscht …) fortlaufend
abholen können, ohne jedes Mal alle Ereignisse zu laden.

## Betroffene Dateien

- `taskhub/store.py`: neue Abfrage, z. B.
  `Store.events_since(since: int, kind: str | None, limit: int) -> list[dict]`
  (die Tabelle `events` und `_event` existieren bereits; `Store.events` bleibt unverändert).
- `taskhub/api.py`: neuer Handler `list_events(store, *, since=0, kind=None, limit=100)`.

## Anforderungen

1. SQL: `SELECT … FROM events WHERE id > ? [AND kind-Filter] ORDER BY id LIMIT ?`, über eine
   Verbindung aus `Store._connect()` (die Tests beobachten dort, wie viele Ereignisse die
   Datenbank liefert: höchstens `limit` + 1).
2. `kind`-Filter: exakt (`kind = ?`); endet der Wert auf `:`, Präfixvergleich – sicher ohne
   `LIKE`-Sonderzeichen-Probleme, z. B. `substr(kind, 1, length(?)) = ?`.
3. Antwort: `{"events": [{"id", "task_id", "kind", "detail"}, …], "next_since": …}` mit
   `next_since` = Id des letzten Ereignisses oder unverändert `since`.
4. Validierung vor der Abfrage, jeweils `(400, {"error": …})`:
   - `since`: `int` (kein `bool`) ≥ 0,
   - `limit`: `int` (kein `bool`) von 1 bis 500,
   - `kind`: `None` oder nicht leerer Text mit höchstens 40 Zeichen.

## Randfälle

- `"status"` (ohne Doppelpunkt) ist ein exakter Vergleich und findet keine
  `status:…`-Ereignisse.
- Nach neuen Ereignissen liefert ein Aufruf mit dem alten `next_since` nur die neuen.

## Akzeptanzkriterien

- Bestehende Tests bestehen; neue Tests für Reihenfolge, Durchlaufen mit `since`/`limit`,
  Filter und ungültige Parameter.
