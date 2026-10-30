# Seitenweise Auflistung der Aufgaben korrigieren

`taskhub.api.list_tasks` liefert bei `limit`/`offset` falsche Seiten: Nutzer melden, dass die
erste Aufgabe fehlt und Seiten zu kurz sind.

## Betroffene Dateien

- `taskhub/api.py`, Funktion `list_tasks`; Tests unter `tests/` ergänzen.
- Rückgabeformat bleibt `(status, {"tasks": [...], "total": n})` bzw. `(400, {"error": ...})`.

## Anforderungen

1. Fehlerursache: der Ausschnitt der Liste ist um eins verschoben und eins zu kurz.
   Richtig ist die Teilliste ab Index `offset` mit höchstens `limit` Einträgen.
2. `total` = Anzahl der Aufgaben nach dem Statusfilter (nicht die Seitengröße).
3. Eingaben prüfen, bevor gelesen wird:
   - `limit`: `int` von 1 bis 100 (Grenzen eingeschlossen),
   - `offset`: `int` ≥ 0,
   - Wahrheitswerte (`True`/`False`), Kommazahlen und Texte sind ungültig.
   Ungültig → `(400, {"error": "<verständlicher Text>"})`.
4. `offset` hinter dem Ende → `(200, {"tasks": [], "total": n})`.
5. Statusfilter und Seiten wirken zusammen (erst filtern, dann Ausschnitt).

## Hinweise

- `isinstance(True, int)` ist in Python wahr; Wahrheitswerte gesondert ausschließen.

## Akzeptanzkriterien

- Bestehende Tests bestehen; neue Tests decken erste Seite, Folgeseiten, Seite hinter dem
  Ende, Filter + Seiten und ungültige Werte ab.
