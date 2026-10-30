# Fälligkeitsdatum mit Datenbankmigration

Aufgaben sollen ein optionales Fälligkeitsdatum erhalten. Bestehende Datenbanken von
Nutzern müssen dabei ohne Datenverlust weiter funktionieren.

## Betroffene Dateien

- `taskhub/models.py`: `Task` um `due_at: str | None = None` erweitern (als letztes Feld,
  damit bestehende positionsbasierte Aufrufe gültig bleiben).
- `taskhub/store.py`: `SCHEMA_VERSION`, `SCHEMA`, `Store.__init__`, `add`, `_task`.
- `taskhub/api.py`: `task_out`, `create_task`.
- Tests unter `tests/` ergänzen.

## Anforderungen

1. Schema Version 2: Spalte `due_at TEXT` (NULL erlaubt) in `tasks`. Neue Datenbanken werden
   direkt mit Version 2 angelegt.
2. Migration in `Store.__init__`:
   - `PRAGMA user_version` lesen; ist sie größer als `SCHEMA_VERSION`, eine eigene Ausnahme
     (z. B. `SchemaError(RuntimeError)`) werfen, **bevor** etwas geschrieben wird.
   - Fehlt die Spalte (Version 1), `ALTER TABLE tasks ADD COLUMN due_at TEXT` ausführen;
     danach `user_version = 2`. Prüfen über `PRAGMA table_info(tasks)`, damit ein zweites
     Öffnen nichts doppelt anlegt.
   - Möglichst in einer Transaktion; vorhandene Zeilen und die Tabelle `events` bleiben.
3. `add` schreibt `due_at`, `_task` liest es.
4. API: `create_task` nimmt `"due_at"` an. Gültig ist `None` oder ein Text, der exakt dem
   Muster `\d{4}-\d{2}-\d{2}` entspricht **und** ein echtes Datum ist (`2026-02-30` ist
   ungültig; `datetime.date.fromisoformat` hilft). Sonst `(400, {"error": …})`, ohne zu
   speichern. `task_out` enthält `"due_at"`.

## Randfälle

- `executescript` beendet offene Transaktionen; für eine atomare Migration einzelne
  `execute`-Aufrufe innerhalb von `BEGIN IMMEDIATE … COMMIT` verwenden.
- `date.fromisoformat` akzeptiert in Python 3.11+ auch andere Formate (z. B. `20261101`) –
  daher zusätzlich das Muster prüfen.
- Zahlen statt Text (`20261101`) sind ungültig.

## Akzeptanzkriterien

- Bestehende Tests bestehen; neue Tests: Migration einer Version-1-Datenbank mit Daten,
  zweimaliges Öffnen, neue Datenbank, Ablehnung einer neueren Version, API-Validierung.
