# Workspace-Pfade unter Windows absichern

`taskhub.workspace.Workspace` liest und schreibt Dateien anhand relativer Pfade, die aus
Aufgabenbeschreibungen stammen und daher nicht vertrauenswürdig sind. Die bisherige Prüfung
(`safe_join`) übersieht mehrere Wege aus dem Workspace hinaus.

## Betroffene Dateien

- `taskhub/workspace.py`: Prüfung zentral in einer Hilfsmethode, die `write_text`,
  `read_text` und die neue Methode `delete` nutzen. `UnsafePath` aus `taskhub.paths`
  wiederverwenden (`safe_join` selbst muss nicht geändert werden).

## Anforderungen

1. Eingabe: nur nicht leerer `str` ohne `\0`. `\` in `/` umwandeln.
2. Ablehnen: führendes `/` (deckt auch `//server/share` und `\\server\share` ab),
   Laufwerksbuchstabe am Anfang (`C:/…`, aber auch `C:x` – unter Windows nicht absolut,
   aber laufwerksbezogen!).
3. Teile: leere und `.`-Teile verwerfen; ist danach nichts übrig → ablehnen. Jeder Teil:
   - nicht `..`,
   - kein `:` (alternative Datenströme),
   - endet nicht auf `.` oder Leerzeichen (Windows entfernt sie stillschweigend),
   - Name vor dem ersten Punkt (ohne Groß-/Kleinschreibung) nicht in
     `CON, PRN, AUX, NUL, COM1–COM9, LPT1–LPT9` (`con.txt` ist ebenfalls gesperrt,
     `console.txt` und `com10.txt` nicht).
4. Links/Junctions: Ziel aus `self.root.resolve()` und den Teilen bilden und prüfen, dass
   `target.resolve()` innerhalb von `root.resolve()` liegt (`Path.is_relative_to`). Beim
   Schreiben nach dem Anlegen der Ordner erneut prüfen.
5. `delete(relative)` löscht die Datei nach derselben Prüfung.

## Randfälle

- `a\..\..\x.txt`, `dir./x.txt`, `name `, `NUL.log`, `aux/x.txt`, `file.txt:stream`.
- `Path("C:x").is_absolute()` ist unter Windows `False` – eigene Prüfung nötig.
- Tests mit symbolischen Links überspringen, wenn das Anlegen nicht erlaubt ist.

## Akzeptanzkriterien

- Bestehende Tests bestehen; neue Tests für erlaubte Namen, jede Ablehnungsart in allen
  drei Methoden und Links nach außen.
