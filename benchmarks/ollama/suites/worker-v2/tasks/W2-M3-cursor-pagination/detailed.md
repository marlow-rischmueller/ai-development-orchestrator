# Stabile Seitennavigation mit Cursor

`list_tasks` blättert bisher mit `offset`. Kommen zwischen zwei Abrufen neue Aufgaben hinzu,
erscheinen Einträge doppelt oder fehlen. Clients sollen stattdessen mit einem Cursor blättern.

## Betroffene Dateien

- `taskhub/store.py`: neue Abfragemethode, z. B.
  `Store.page(after: tuple[int, str] | None, limit: int, status: Status | None) -> list[Task]`.
- `taskhub/api.py`: `list_tasks` und zwei Hilfsfunktionen zum Kodieren/Dekodieren.
- Tests unter `tests/` ergänzen.

## Anforderungen

1. Schlüsselbasierte Seiten (keyset): Der Cursor kodiert den Sortierschlüssel
   `(priority, id)` der letzten gelieferten Aufgabe. Die nächste Seite enthält Aufgaben mit
   `(priority, id)` **größer** als dieser Schlüssel, sortiert nach `priority, id`; in SQL z. B.
   `priority > ? OR (priority = ? AND id > ?)`.
2. Kodierung: z. B. JSON `[priority, id]` als URL-sicheres Base64 ohne `=`. Dekodieren muss
   robust sein: kaputtes Base64, kein JSON, falscher Typ/Länge, `True` statt Zahl, eine Id,
   die nicht zu `ID_PATTERN` passt, und `""` → `(400, {"error": …})`.
3. `next_cursor`: nur wenn nach der Seite noch mindestens eine Aufgabe folgt (z. B. `limit + 1`
   lesen); sonst `None`. Immer im Ergebnis enthalten (auch ohne Cursor-Aufruf).
4. `total`: Anzahl aller Aufgaben nach dem Statusfilter.
5. `cursor` zusammen mit `offset > 0` → 400. `limit` muss `int` 1–100 sein (keine
   Wahrheitswerte), `offset` `int` ≥ 0.

## Randfälle

- Eine neu eingefügte Aufgabe mit kleinerem Schlüssel darf weder auf späteren Seiten
  erscheinen noch Einträge verdrängen.
- Gleiche Priorität: die Id entscheidet.
- Statusfilter muss in die Abfrage der Seite einfließen (nicht erst nach dem Begrenzen).

## Akzeptanzkriterien

- Bestehende Tests bestehen; neue Tests: komplettes Durchblättern, Einfügen zwischen zwei
  Seiten, Filter, ungültige Cursor, Grenzwerte.
