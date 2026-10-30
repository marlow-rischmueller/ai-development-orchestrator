# Anhänge sicher entpacken

`taskhub.attachments.extract_zip` entpackt Zip-Anhänge, die von außen kommen. Bisher kann ein
manipuliertes Archiv Dateien außerhalb des Zielordners schreiben, vorhandene Dateien
überschreiben oder den Datenträger füllen.

## Betroffene Dateien

- `taskhub/attachments.py` (nur diese Datei); Tests unter `tests/` ergänzen.

## Anforderungen

1. Neue `UnsafeArchive(ValueError)`; Signatur
   `extract_zip(archive, dest, *, max_files=1000, max_bytes=50_000_000) -> list[str]`.
2. **Vor** dem ersten Schreiben alle Einträge (ohne Ordner) prüfen:
   - Anzahl ≤ `max_files`, Summe von `file_size` ≤ `max_bytes`,
   - kein symbolischer Link: `stat.S_ISLNK(info.external_attr >> 16)`,
   - Name: `\` wie `/` behandeln; abgelehnt werden leere Namen, `\0`, führendes `/`,
     Laufwerksbuchstaben (`C:/…` und `C:…`), jeder Teil `..`, `.` oder leer (`a//b`), jeder
     Teil mit `:` (alternative Datenströme unter Windows),
   - doppelte Namen nach `casefold()`,
   - Zieldatei existiert bereits → ablehnen (nichts überschreiben),
   - im Ziel vorhandene Links/Junctions: `(dest / name).resolve()` muss innerhalb von
     `dest.resolve()` liegen – vor dem Entpacken und erneut beim Verschieben prüfen.
3. Alles oder nichts: zuerst in einen temporären Ordner innerhalb von `dest` entpacken, beim
   tatsächlichen Lesen die Bytes mitzählen (Header können lügen) und bei Überschreitung
   abbrechen; erst wenn alles gelungen ist, die Dateien an ihren Platz verschieben. Den
   temporären Ordner in jedem Fall entfernen.
4. `zipfile.extractall` nicht verwenden.

## Randfälle

- `ok/../../evil.txt`, `a/b/../../../evil.txt`, `dir/./x.txt`, `file.txt:stream`.
- Ein gültiger und ein ungültiger Eintrag im selben Archiv → keine Datei im Ziel.
- `Readme.txt` und `README.txt` im selben Archiv.

## Akzeptanzkriterien

- Bestehende Tests bestehen; neue Tests für jede Ablehnungsart, Grenzen und Alles-oder-nichts.
