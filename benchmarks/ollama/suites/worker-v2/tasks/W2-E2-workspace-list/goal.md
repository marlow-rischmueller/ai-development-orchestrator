# Dateien eines Workspace auflisten

`taskhub.workspace.Workspace` braucht eine Methode, die die vorhandenen Dateien auflistet.

## Ziel und Akzeptanzkriterien

1. `Workspace.list_files(prefix="")` liefert die relativen Pfade aller Dateien im Workspace
   (auch in Unterordnern), sortiert, immer mit `/` als Trennzeichen.
2. Mit `prefix` werden nur Dateien in diesem Unterordner geliefert (`"a"` und `"a/"` sind
   gleichwertig; `"a"` umfasst nicht den Ordner `"ab"`). Pfade bleiben relativ zum Workspace.
3. Ordner selbst erscheinen nicht. Fehlt der Workspace oder der Unterordner, ist das
   Ergebnis eine leere Liste.
4. Ein `prefix`, der den Workspace verlassen würde, wird wie bei den anderen Methoden mit
   `UnsafePath` abgelehnt.
