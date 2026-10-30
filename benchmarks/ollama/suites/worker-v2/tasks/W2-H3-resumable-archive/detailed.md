# Archivierung wiederaufnehmbar machen

`taskhub.archive.archive_done` verschiebt erledigte Aufgaben in eine JSON-Lines-Datei und
löscht sie danach aus der Datenbank. Wird der Vorgang unterbrochen (Absturz, Fehler beim
Löschen, abgebrochener Schreibvorgang), entstehen doppelte oder kaputte Einträge.

## Betroffene Dateien

- `taskhub/archive.py` (`archive_done`, `read_archive`); Tests unter `tests/` ergänzen.
- `Store.delete` wirft `NotFound`, wenn die Aufgabe schon fehlt.

## Anforderungen

1. Idempotenz beim Schreiben: vor dem Anhängen die Ids der schon archivierten Datensätze
   lesen und nur fehlende anhängen (eine Aufgabe, die archiviert, aber wegen eines Absturzes
   nicht gelöscht wurde, darf nicht doppelt erscheinen).
2. Reihenfolge: erst vollständig schreiben und mit `flush()` + `os.fsync()` sichern, dann
   löschen. Beim Löschen `NotFound` als „bereits erledigt“ behandeln.
3. Abgeschnittene letzte Zeile (keine abschließende Zeilenschaltung):
   - `read_archive` liest nur den Teil bis zur letzten `\n` und ignoriert den Rest,
   - `archive_done` kürzt die Datei vor dem Anhängen auf diesen vollständigen Teil
     (sonst würde der nächste Datensatz an das Bruchstück angehängt).
4. Rückgabe: Anzahl der in diesem Lauf tatsächlich gelöschten Aufgaben; zweiter Lauf → 0
   und Datei bytegleich.

## Randfälle

- Fehler beim zweiten von drei Löschvorgängen → zweiter Lauf beendet die Arbeit ohne
  Duplikate.
- Archiv enthält bereits `{"id": "a", …}`, Aufgabe `a` steht noch als DONE in der Datenbank.
- Archivdatei endet mit `{"id": "a", "tit` (ohne Zeilenschaltung).
- Bytes statt Text verwenden, um die Kürzung exakt zu machen (Zeilenenden unter Windows).

## Akzeptanzkriterien

- Bestehende Tests bestehen; neue Tests simulieren Abstürze beim Löschen, bereits
  archivierte Aufgaben und abgeschnittene Zeilen.
