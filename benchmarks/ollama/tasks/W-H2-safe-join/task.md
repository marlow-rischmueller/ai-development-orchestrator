# Sichere Pfadauflösung im Arbeitsbereich

`minitask.paths.safe_join(root, relative)` ist noch nicht implementiert. Die Funktion löst
Pfade auf, die aus nicht vertrauenswürdigen Eingaben stammen (z. B. Dateinamen aus
Modellantworten). Sie darf niemals einen Pfad außerhalb von `root` liefern – auf Windows,
Linux und macOS.

## Akzeptanzkriterien

1. Rückgabe: aufgelöster absoluter Pfad (`Path.resolve()`, Symlinks aufgelöst) innerhalb von
   `root` oder `root` selbst (`"."`).
2. `UnsafePath` (vorhanden) bei: leerem Text, Nicht-`str`, NUL-Zeichen, absoluten Pfaden
   (`/x`), Laufwerksangaben (`C:\x`, `C:x`, `c:/x`), UNC-Pfaden (`\\server\share`) –
   auch wenn sie in `root` zeigen würden.
3. Backslashes gelten auf jeder Plattform als Trenner (`a\..\..\x` ist ein Ausbruch).
4. `..` ist erlaubt, solange das Ergebnis in `root` bleibt (`a/../b` → `root/b`).
5. Ein Symlink in `root`, der nach außen zeigt, führt zu `UnsafePath`.
6. Ein Nachbarordner mit gleichem Namensanfang (`root` = `.../ws`, Ziel `.../ws-evil/x`)
   gilt als außerhalb.
7. Die vorhandenen Tests in `tests/test_paths.py` bestehen.
