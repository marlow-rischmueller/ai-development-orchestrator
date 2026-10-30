# Schlagwörter für Aufgaben

Aufgaben sollen Schlagwörter (Tags) erhalten, nach denen man filtern kann.

## Betroffene Dateien

- `taskhub/models.py`: neues letztes Feld `tags` in `Task` (Liste von Texten, Standard leer –
  wie bei `depends_on` über eine `default_factory`).
- `taskhub/store.py`: neue Tabelle, `add`, `get`, `all`, `delete`, `_task`.
- `taskhub/api.py`: `task_out`, `create_task`, `list_tasks`.
- Tests unter `tests/` ergänzen.

## Anforderungen

1. Speicherung in einer eigenen Tabelle, z. B.
   `task_tags(task_id TEXT, tag TEXT, PRIMARY KEY(task_id, tag))`, angelegt mit
   `CREATE TABLE IF NOT EXISTS` im bestehenden `SCHEMA` – so funktionieren auch
   vorhandene Datenbanken ohne die Tabelle.
2. `Store.add` schreibt die Tags in derselben Transaktion wie die Aufgabe;
   `Store.get`/`all` liefern `tags` alphabetisch sortiert; `Store.delete` entfernt die Tags.
3. API-Normalisierung in `create_task`: `tags` muss eine Liste von Texten sein; jeder Tag
   `strip()` + `lower()`; Duplikate zusammenfassen; danach höchstens 10 Tags, jeder passend
   zu `[a-z0-9-]{1,20}` (also keine Leerzeichen, keine Umlaute, nicht leer). Sonst
   `(400, {"error": …})` ohne Speichern.
4. `list_tasks` erhält den Schlüsselwort-Parameter `tag: str | None = None`; Filter nach dem
   (normalisierten) Tag, kombinierbar mit `status`, `total` nach den Filtern.

## Randfälle

- `" Bug"` und `"bug"` sind derselbe Tag.
- Nach dem Löschen und erneuten Anlegen einer Aufgabe mit derselben Id dürfen keine alten
  Tags auftauchen.
- Ein einzelner Text statt einer Liste (`"bug"`) ist ungültig.

## Akzeptanzkriterien

- Bestehende Tests bestehen; neue Tests: Normalisierung, Persistenz, Grenzen, Filter,
  Löschen.
