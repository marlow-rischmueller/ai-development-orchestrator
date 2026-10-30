# Atomarer, prüfbarer Export und Import

`taskhub.export` schreibt alle Aufgaben in eine JSON-Datei und liest sie wieder ein. Ein
Fehler mitten im Schreiben zerstört heute eine vorhandene Exportdatei; beschädigte Dateien
werden teilweise importiert.

## Ziel und Akzeptanzkriterien

1. `export_json(store, path)`: Die Zieldatei ist danach entweder unverändert (bei einem Fehler,
   auch mitten im Schreiben) oder die neue, vollständige Datei – nie ein Zwischenstand. Es
   bleiben keine temporären Dateien zurück. (Die Tests simulieren einen vollen Datenträger
   beim Schreiben über Pythons `open`/`Path.open`.)
2. Dateiformat: `{"format": "taskhub-export", "version": 1, "sha256": …, "tasks": [...]}`.
   Jeder Eintrag enthält **alle** Felder einer Aufgabe: `id`, `title`, `priority`, `status`,
   `depends_on`, `attempts`, `last_error`. `sha256` ist der SHA-256 (hex) des UTF-8-Texts
   `json.dumps(tasks, sort_keys=True, separators=(",", ":"), ensure_ascii=False)`.
3. `import_json(store, path)` prüft Format, Version, Prüfsumme und jeden Eintrag (genau die
   genannten Felder mit passenden Typen – nicht leere Id, Text, ganze Zahl ohne
   Wahrheitswerte, bekannter
   Status, Liste von Texten, `attempts` ≥ 0; nichts wird umgewandelt). Abgeschnittene,
   veränderte, fremde oder unlesbare Dateien und ungültige Einträge führen zu
   `taskhub.export.ExportError` (neue Ausnahme, Unterklasse von `ValueError`).
4. Der Import fügt alle Aufgaben ein oder keine: existiert eine Id bereits, wird nichts
   importiert (`ExportError`). Alle Felder bleiben nach Export und Import erhalten.
