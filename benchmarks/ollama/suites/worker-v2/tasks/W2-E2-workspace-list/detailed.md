# Dateien eines Workspace auflisten

`taskhub.workspace.Workspace` braucht eine Methode, die die vorhandenen Dateien auflistet.

## Betroffene Dateien

- `taskhub/workspace.py`: neue Methode in `Workspace`.
- Wiederverwenden: `taskhub.paths.safe_join(root, relative)` (wirft `UnsafePath` bei
  absoluten Pfaden und `..`), wie in `write_text`/`read_text`.

## Anforderungen

1. Signatur `list_files(self, prefix: str = "") -> list[str]`.
2. Ergebnis: relative Pfade (relativ zu `self.root`, nicht zum Präfix) aller **Dateien**
   unterhalb des Workspace bzw. des Ordners `prefix`, rekursiv, aufsteigend sortiert.
3. Trennzeichen immer `/` (auch unter Windows), z. B. `"a/b/c.txt"`.
4. `prefix` bezeichnet einen Ordner: `"a"` und `"a/"` liefern dasselbe; Dateien im Ordner
   `ab/` oder die Datei `a.txt` gehören nicht dazu.
5. Existiert `self.root` oder der Ordner `prefix` nicht, ist das Ergebnis `[]` (kein Fehler).
6. Ein `prefix` mit `..` oder ein absoluter Pfad führt zu `UnsafePath`.

## Hinweise

- Ein reiner Zeichenketten-Vergleich `startswith(prefix)` erfüllt Punkt 4 nicht.
- `Path.relative_to(...).as_posix()` liefert die gewünschte Schreibweise.
- Ordner (auch leere) werden nicht aufgeführt.

## Akzeptanzkriterien

- Bestehende Tests bestehen; neue Tests decken Rekursion, Sortierung, Präfix als Ordner,
  fehlende Ordner und das Ablehnen unsicherer Präfixe ab.
