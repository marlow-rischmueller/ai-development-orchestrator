# Archivierung wiederaufnehmbar machen

`taskhub.archive.archive_done` verschiebt erledigte Aufgaben in eine JSON-Lines-Datei und
löscht sie danach aus der Datenbank. Wird der Vorgang unterbrochen (Absturz, Fehler beim
Löschen, abgebrochener Schreibvorgang), entstehen doppelte oder kaputte Einträge.

## Ziel und Akzeptanzkriterien

1. Nach einer Unterbrechung an beliebiger Stelle führt ein erneuter Aufruf den Vorgang zu
   Ende: jede erledigte Aufgabe steht danach genau einmal im Archiv und ist aus der
   Datenbank entfernt; andere Aufgaben bleiben unberührt.
2. Eine durch einen Absturz abgeschnittene letzte Zeile wird von `read_archive` ignoriert
   und stört spätere Läufe nicht (danach ist jede Zeile gültiges JSON).
3. Ein Lauf ohne neue erledigte Aufgaben ändert die Archivdatei nicht und liefert 0.
   Rückgabewert: Anzahl der in diesem Lauf aus der Datenbank entfernten Aufgaben.
4. Die Schnittstellen `archive_done(store, archive)` und `read_archive(archive)` bleiben;
   ein fehlendes Archiv liest sich als leere Liste.
