VERDICT: CHANGES_REQUESTED

| Punkt | Status | Evidence |
|---|---|---|
| 2 | PARTIALLY | Laufende Pläne werden erneut geprüft (`service.py:113–124,215`). Ohne gemeinsame Sperre kann `PlanningService.start()` jedoch vor Maintenance passieren und den Plan erst nach dieser Prüfung anlegen (`planning.py:53–75`). |
| 3 | FIXED | Mirror und erster Progress-Write liegen im freigebenden `try/except` (`service.py:184–204`). |
| 5 | PARTIALLY | PID wird gespeichert und beim Wiederanlauf beendet. Zwischen Prozessstart und PID-Speicherung bleibt ein Fenster; außerdem wird ein erfolgloser `taskkill` vor dem Restore nicht erkannt (`launcher.py:73–85,290–295,340–341`). |
| 7 | FIXED | Schreibfehler im Snapshot-Fehlerhandler werden abgefangen; Rückkehr zum alten Server bleibt möglich (`launcher.py:246–259`). |
| 8 | PARTIALLY | Freigabe erfolgt in `finally`. Scheitert `cancel_switch()` ebenfalls am Schreiben, bleibt `pending` trotz aufgehobener Maintenance bestehen (`service.py:231–241`, `install.py:221–225`). |
| NEW-1 | PARTIALLY | Launcher-Datei wird atomar ersetzt (`install.py:227–241`). Der laufende Launcher lädt sie auch bei weiteren GUI-Updates nicht neu; die Metadaten-Einschränkung gilt bis zum tatsächlichen Launcher-Neustart, nicht zwingend nur beim ersten Wechsel (`launcher.py:351–359`). |
| NEW-2 | PARTIALLY | Backup-Adresse wird verwendet (`launcher.py:262–279`). Geänderte `AIDO_HOST`/`AIDO_PORT` überschreiben jedoch die restaurierte Konfiguration: Server startet beispielsweise auf 8001, Health-Check prüft historische 8000 (`config.py:244–245,268–274`). |

- **NEW / Major: Restore bei laufendem neuen Server nach fehlgeschlagener PID-Speicherung.** In [launcher.py:290](C:/rv/r9-updater-recheck2/src/aido/updater/launcher.py:290) startet der Prozess; schlägt der anschließende Write etwa durch eine temporäre Windows-Dateisperre fehl, ruft der Handler `_rollback()` ohne vorheriges Stoppen auf. Ein schreibfreier In-Memory-Reproducer bestätigt: neuer Server startet → PID-Write scheitert → Restore bei lebendem Server → alter Server startet. Folgen: mögliche Datenbeschädigung und Portkonflikt. Vor dem Restore muss der bereits gestartete Prozess beendet werden.

- **NEW / Major: Wiederverwendete PID beendet fremde Prozesse.** [launcher.py:73](C:/rv/r9-updater-recheck2/src/aido/updater/launcher.py:73) vertraut ausschließlich der gespeicherten Zahl. Nach unterbrochenem Wechsel und Windows-Neustart kann diese PID inzwischen einem Editor oder anderen Dienst gehören; der nächste Launcher-Start beendet dessen gesamten Prozessbaum mit `/T /F`. Vor dem Beenden muss die Prozessidentität einschließlich Erstellungszeit verifiziert werden.