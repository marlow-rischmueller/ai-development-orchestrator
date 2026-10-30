# Anhänge sicher entpacken

`taskhub.attachments.extract_zip` entpackt Zip-Anhänge, die von außen kommen. Bisher kann ein
manipuliertes Archiv Dateien außerhalb des Zielordners schreiben, vorhandene Dateien
überschreiben oder den Datenträger füllen.

## Ziel und Akzeptanzkriterien

1. `extract_zip(archive, dest, *, max_files=1000, max_bytes=50_000_000)` lehnt mit der neuen
   Ausnahme `UnsafeArchive` (Unterklasse von `ValueError`) ab: Einträge, die den Zielordner
   verlassen oder absolut bzw. laufwerksbezogen sind, Namen mit `:` oder überflüssigen
   Pfadteilen (`.`, leer), symbolische Links, mehr als `max_files` Dateien, mehr als
   `max_bytes` entpackte Bytes, Namen, die sich nur in der Groß-/Kleinschreibung
   unterscheiden, Dateien, die im Ziel schon existieren, und Einträge, die über einen im
   Ziel vorhandenen symbolischen Link bzw. eine Junction nach außen führen würden.
2. Alles oder nichts: Wird abgelehnt, entsteht im Ziel keine Datei.
3. Bei Erfolg werden alle Dateien geschrieben und ihre Namen (mit `/`) sortiert
   zurückgegeben.
