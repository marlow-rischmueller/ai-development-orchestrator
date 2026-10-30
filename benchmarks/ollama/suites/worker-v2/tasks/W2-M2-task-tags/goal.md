# Schlagwörter für Aufgaben

Aufgaben sollen Schlagwörter (Tags) erhalten, nach denen man filtern kann.

## Ziel und Akzeptanzkriterien

1. `Task` erhält `tags` (Liste von Texten, Standard leer). Tags werden dauerhaft
   gespeichert und beim Lesen sortiert geliefert; `task_out` gibt `"tags"` aus.
2. `create_task` akzeptiert optional `"tags"`: Tags werden getrimmt und kleingeschrieben,
   Doppelte entfallen. Erlaubt sind höchstens 10 Tags aus `a-z`, `0-9`, `-` mit 1–20 Zeichen;
   sonst 400 und es wird nichts gespeichert.
3. `list_tasks(..., tag=...)` liefert nur Aufgaben mit diesem Tag; `total` zählt nach dem
   Filter.
4. Wird eine Aufgabe gelöscht, verschwinden auch ihre Tags. Bestehende Datenbanken ohne Tags
   funktionieren weiter.
