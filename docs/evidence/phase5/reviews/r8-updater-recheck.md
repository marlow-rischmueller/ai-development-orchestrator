VERDICT: CHANGES_REQUESTED

| Finding | Status | Evidenz |
|---|---|---|
| 1. Gate-Validierung | FIXED | `_gates_ok` verlangt exakten Commit sowie A/B/lint/format jeweils `ok`. |
| 2. Arbeit während Vorbereitung | PARTIALLY | Maintenance-Prüfung und Reservierung sind nicht gemeinsam synchronisiert. Ein zuvor eingetretener Plan kann danach starten; `_work_in_flight()` prüft ausschließlich Runs. Schreibfrei nachgestellt. |
| 3. Parallele Updates | PARTIALLY | Reservierung ist atomar. Scheitert anschließend das initiale `inst.progress()`, bleiben `_busy` und Maintenance gesetzt, ohne Worker (`service.py:186–194`). Nachgestellt. |
| 4. Passendes Schema-Backup | FIXED | Persistente Versionsbindung und Schemaabgleich; E2E belegt beide Schema-Rollbacks mit neuem Launcher. |
| 5. Launcher-Abbruch | PARTIALLY | Transaktion bleibt erhalten. Überlebt unter Windows der gestartete Kindprozess den Launcher-Abbruch, restauriert `run()` beim Wiederanlauf jedoch ohne dessen Beendigung: konkurrierender Datenbankzugriff und belegter Port (`launcher.py:275–304`). |
| 6. Konfiguration restaurieren | FIXED | Snapshot speichert Pfad und Existenz; Restore kopiert die Sicherung beziehungsweise entfernt die neu angelegte Datei. |
| 7. Snapshot-Fehler | PARTIALLY | Füllt die Sicherung dasselbe Laufwerk wie die Installation, kann auch `write_json()` im Fehlerhandler scheitern. Der Launcher bricht vor dem Neustart der alten Version ab (`launcher.py:226–235`). Nachgestellt. |
| 8. Vorbereitungstimeout | PARTIALLY | Timeout wird gefangen. Scheitert aber das Schreiben von `failed`, wird `_release()` übersprungen: Worker beendet, weiterhin `preparing` und Maintenance (`service.py:215–222`). Nachgestellt. |
| 9. Health-Host | FIXED | Request übernimmt Host; `localhost` und IPv6 werden korrekt umgesetzt. |
| 10. GUI-Endlosschleife | FIXED | Wiederholte Verbindungsfehler führen nach fünf Minuten zur erklärenden Fehlermeldung. |

- **NEU, major – Launcher-Fixes erreichen bestehende Installationen nicht.** `install_launcher()` wird ausschließlich beim Bootstrap aufgerufen ([install.py](/C:/rv/r8-updater-recheck/src/aido/updater/install.py:265)). Eine bestehende fc8ac45-Installation behält beim GUI-Update ihren alten Launcher. Dieser schreibt keine `backups`; der neue Service verweigert anschließend jeden schemaübergreifenden Rollback mangels passender Sicherungsmetadaten. Das E2E bootstrapt bereits den neuen Launcher und erfasst diesen Übergang nicht.

- **NEU, major – Restaurierte Konfiguration und Health-Adresse widersprechen sich.** Beispiel: Update-Snapshot enthält Port 8000; später verwendet die Installation 8001. Beim bestätigten Schema-Rollback restauriert der Launcher Port 8000, prüft aber weiterhin den gespeicherten Request-Port 8001 ([launcher.py](/C:/rv/r8-updater-recheck/src/aido/updater/launcher.py:246)). Dadurch wird der korrekt gestartete alte Server beendet und der gewünschte Rollback rückgängig gemacht. Schreibfrei nachgestellt.