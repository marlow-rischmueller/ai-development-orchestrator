# Store dauerhaft und absturzsicher speichern

Der Store lebt nur im Speicher. Aufgaben sollen einen Neustart überleben, ohne dass ein
Absturz während des Speicherns oder eine beschädigte Datei Daten zerstört.

## Akzeptanzkriterien

1. Neues Modul `minitask/persist.py` mit `save(store, path: Path) -> None`,
   `load(path: Path) -> Store` und der Ausnahme `CorruptStateError(Exception)`.
2. Format: UTF-8-JSON `{"version": 1, "tasks": [...]}`; jede Aufgabe mit allen Feldern von
   `Task` (Status als Text). Ein Speichern und Laden ergibt gleiche Aufgaben in gleicher Reihenfolge.
3. Atomar: `save` schreibt in eine temporäre Datei im **selben Ordner** und ersetzt das Ziel mit
   **`os.replace`** (über das Modul `os` aufgerufen). Scheitert irgendein Schritt, ist die
   bisherige Datei unverändert, es bleibt keine temporäre Datei zurück und die Ausnahme wird
   weitergegeben.
4. `load` einer fehlenden Datei ergibt einen leeren Store. Ungültiges JSON, falsche Struktur
   (`tasks` keine Liste, Einträge keine Objekte), fehlende Felder, unbekannter Status oder eine andere `version` → `CorruptStateError` mit dem
   Dateipfad in der Meldung; die Datei wird dabei nie verändert.
5. Wiederherstellung: Aufgaben, die beim Speichern `RUNNING` waren, werden beim Laden zu
   `QUEUED` (der Versuch wurde unterbrochen); `attempts` bleibt erhalten.
6. Vorhandene Module verhalten sich unverändert; alle Tests in `tests/` bestehen.
