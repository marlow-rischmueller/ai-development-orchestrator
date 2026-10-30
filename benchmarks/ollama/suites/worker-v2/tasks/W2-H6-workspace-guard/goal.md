# Workspace-Pfade unter Windows absichern

`taskhub.workspace.Workspace` liest und schreibt Dateien anhand relativer Pfade, die aus
Aufgabenbeschreibungen stammen und daher nicht vertrauenswürdig sind. Die bisherige Prüfung
(`safe_join`) übersieht mehrere Wege aus dem Workspace hinaus.

## Ziel und Akzeptanzkriterien

1. `write_text`, `read_text` und die neue Methode `delete(relative)` lehnen mit
   `taskhub.paths.UnsafePath` ab: alles, was außerhalb des Workspace landen könnte (absolute,
   laufwerks- oder netzwerkbezogene Pfade, `..` – auch mit `\` geschrieben), Windows-
   Gerätenamen (z. B. `CON`, `NUL`, `COM1`, `LPT1`, auch mit Dateiendung), Namen mit `:`,
   Namen mit abschließendem Punkt oder Leerzeichen, leere Pfade und Nullzeichen.
2. Auch über einen symbolischen Link oder eine Junction im Workspace darf keine Datei
   außerhalb gelesen oder geschrieben werden.
3. `\` ist als Trennzeichen erlaubt; normale Namen wie `console.txt` oder `com10.txt`
   funktionieren weiterhin. Bei einer Ablehnung wird nichts geschrieben.
