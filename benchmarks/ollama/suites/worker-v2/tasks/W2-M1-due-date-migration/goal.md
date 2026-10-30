# Fälligkeitsdatum mit Datenbankmigration

Aufgaben sollen ein optionales Fälligkeitsdatum erhalten. Bestehende Datenbanken von
Nutzern müssen dabei ohne Datenverlust weiter funktionieren.

## Ziel und Akzeptanzkriterien

1. `Task` erhält das Feld `due_at` (Text `YYYY-MM-DD` oder `None`, Standard `None`). Es wird
   gespeichert, gelesen und von der API (`task_out`) als `"due_at"` ausgegeben.
2. `create_task` akzeptiert optional `"due_at"`; nur gültige Kalenderdaten im Format
   `YYYY-MM-DD` sind erlaubt, sonst 400 – und es wird nichts gespeichert.
3. Das Datenbankschema bekommt Version 2 (`PRAGMA user_version`). Eine Datenbank der
   Version 1 wird beim Öffnen automatisch migriert; alle Aufgaben und Ereignisse bleiben
   erhalten. Mehrfaches Öffnen ist unschädlich.
4. Eine Datenbank mit einer höheren Version als 2 wird nicht verändert, sondern mit einem
   Fehler abgelehnt.
