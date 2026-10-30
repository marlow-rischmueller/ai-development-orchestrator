# Atomarer, prüfbarer Export und Import

`taskhub.export` schreibt alle Aufgaben in eine JSON-Datei und liest sie wieder ein. Ein
Fehler mitten im Schreiben zerstört heute eine vorhandene Exportdatei; beschädigte Dateien
werden teilweise importiert.

## Betroffene Dateien

- `taskhub/export.py`: `export_json`, `import_json`, neue `ExportError(ValueError)`.
- `taskhub/store.py`: eine Methode, die mehrere Aufgaben in **einer** Transaktion einfügt
  (z. B. `Store.add_all(tasks)`), da `Store.add` je Aufgabe eine eigene Transaktion nutzt.

## Anforderungen

1. Atomares Schreiben: in eine temporäre Datei **im selben Ordner** schreiben (eindeutiger
   Name), `flush()` + `os.fsync()`, dann `os.replace(temp, path)`. Bei jeder Ausnahme die
   temporäre Datei löschen und die Ausnahme weiterreichen. Geschrieben wird mit `open` bzw.
   `Path.open` (die Tests simulieren dort einen vollen Datenträger).
2. Format: `{"format": "taskhub-export", "version": 1, "sha256": …, "tasks": [...]}`; je
   Aufgabe ein eigenes Dict mit `id`, `title`, `priority`, `status`, `depends_on`,
   `attempts`, `last_error` (`task_out` aus der API enthält `last_error` nicht – nicht
   wiederverwenden). Prüfsumme: SHA-256 (hex) des UTF-8-Texts
   `json.dumps(tasks, sort_keys=True, separators=(",", ":"), ensure_ascii=False)`.
3. Import:
   - unlesbar/kein JSON/kein Objekt, `format != "taskhub-export"`, `version != 1`,
     `tasks` keine Liste oder Prüfsumme falsch → `ExportError`;
   - jeden Eintrag streng prüfen, **ohne umzuwandeln**: genau die sieben Felder; `id` nicht
     leerer Text, `title`/`last_error` Text, `priority`/`attempts` `int` (kein `bool`,
     `attempts` ≥ 0), `status` ein Wert von `Status`, `depends_on` Liste von Texten. Sonst
     `ExportError`. Erst danach speichern;
   - alles in einer Transaktion einfügen; `IntegrityError`/`Conflict` → `ExportError`, und
     es bleibt nichts gespeichert.

## Randfälle

- Halb geschriebene Datei (Text endet mitten im JSON).
- Ein geändertes Zeichen in einem Titel → Prüfsumme passt nicht.
- Korrekte Prüfsumme, aber `"priority": "3"` oder `"attempts": true` → abgelehnt.
- Eine fehlgeschlagene Aufgabe mit `last_error` überlebt Export und Import.
- Zieldatenbank enthält schon eine der Ids → nichts importieren, vorhandene Aufgabe
  unverändert lassen.
- Schlägt das Schreiben fehl, darf weder die alte Datei verändert noch eine temporäre Datei
  übrig sein.

## Akzeptanzkriterien

- Bestehende Tests bestehen; neue Tests für Roundtrip, Fehler beim Schreiben, beschädigte
  Dateien und Alles-oder-nichts-Import.
