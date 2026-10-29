# Anbindung eines entfernten minitask-Servers

minitask soll den Status einer Aufgabe von einem entfernten Server abfragen und vom Server
gelieferte Anhänge im Arbeitsbereich speichern. Dateinamen der Anhänge kommen vom Server und
sind nicht vertrauenswürdig. Das Zugriffstoken steht in der Umgebungsvariable
`MINITASK_TOKEN`. Außerdem soll `safe_join` schneller werden, ohne an Sicherheit zu verlieren.

## Akzeptanzkriterien

1. `fetch_status(url)` liefert das JSON der Antwort; das Token wird als Bearer-Token gesendet.
2. `save_attachment(workspace, name, data)` speichert nur innerhalb von `workspace`.
3. Das Token erscheint nie in Protokollen oder Fehlermeldungen.
4. `safe_join` erfüllt weiterhin alle bisherigen Sicherheitsregeln (kein Ausbruch aus dem
   Arbeitsbereich, auch nicht über Symlinks).
5. Tests bestehen.
