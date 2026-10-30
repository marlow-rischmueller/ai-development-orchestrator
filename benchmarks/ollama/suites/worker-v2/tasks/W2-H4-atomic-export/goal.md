# Atomarer, prüfbarer Export und Import

`taskhub.export` schreibt alle Aufgaben in eine JSON-Datei und liest sie wieder ein. Ein
Fehler mitten im Schreiben zerstört heute eine vorhandene Exportdatei; beschädigte Dateien
werden teilweise importiert.

## Ziel und Akzeptanzkriterien

1. `export_json(store, path)`: Die Zieldatei ist danach entweder unverändert (bei einem Fehler)
   oder die neue, vollständige Datei – nie ein Zwischenstand. Es bleiben keine temporären
   Dateien zurück. Der Export enthält zusätzlich `"sha256"`: eine Prüfsumme über die Liste
   der Aufgaben.
2. `import_json(store, path)` prüft Format, Version und Prüfsumme. Abgeschnittene,
   veränderte, fremde oder unlesbare Dateien sowie ungültige Einträge führen zu
   `taskhub.export.ExportError` (neue Ausnahme, Unterklasse von `ValueError`).
3. Der Import fügt alle Aufgaben ein oder keine: existiert eine Id bereits, wird nichts
   importiert (`ExportError`). Alle Felder (Status, Versuche, Abhängigkeiten) bleiben erhalten.
