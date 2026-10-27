VERDICT: CHANGES_REQUESTED

| Punkt | Status | Evidenz |
|---|---|---|
| Item 1 | **PARTIALLY** | `cli.py:119` nimmt die Sperre vor der Token-Prüfung; `launcher.py:585` entzieht die Freigabe vor der Überlebendenprüfung. Das schließt das ursprüngliche Rennen bei einem einzelnen Launcher. Ein konkurrierender `_record_code()`-Write kann den entzogenen Token jedoch zurückschreiben, siehe Befund 1. Schreibfehler beim Entzug führen korrekt zu Exit 3 ohne Restore/Start. |
| NEU-4 | **PARTIALLY** | `launcher.py:103` verwendet den Interpreter der Zielversion mit `-P`; ungewöhnliches gültiges YAML und Umgebungsüberschreibungen werden korrekt ausgewertet. Bei einem Probe-Timeout aktiviert `launcher.py:305` erneut den fehlerhaften Zeilenparser, siehe Befund 2. |
| d829b99 | **OK mit d4e3f81** | `service.py:74` akzeptiert `switching.to` als verwaltete Version. Der passende Interpreterpfad bleibt erforderlich; im Speicher geprüft. |
| d4e3f81 | **OK** | `service.py:97` erkennt den laufenden Wechsel; `_reserve()` verweigert bei `service.py:110` Update und Rückkehr vor Reservation und Maintenance. Nach Bestätigung werden beide wieder freigegeben. |

**[major] [src/aido/updater/launcher.py:291](C:/rv/closeout/src/aido/updater/launcher.py:291) – Konkurrierende Launcher überschreiben Wechsel und können entzogene Tokens wieder freigeben**

`launch()` schreibt einen zuvor gelesenen vollständigen Installationsstand zurück, ohne konkurrierende Änderungen abzusichern.

Reproduktion mit Originalmethoden und simulierten Datei-/Prozesszugriffen: Installation `current=v2`, `previous=v1`; ein zweiter normaler Start B liest diesen Stand. Vor dessen Schreibzugriff schließt Launcher A ein Update auf v3 erfolgreich ab. B schreibt anschließend seinen alten Stand zurück und scheitert danach selbst an der Server-Sperre. Ergebnis:

- **8c98ef2:** `current=v3`, `previous=v2`, eine Sicherung.
- **d4e3f81:** `current=v2`, `previous=v1`, keine Sicherungsliste.

Damit passen die Metadaten nicht mehr zum laufenden Server; beim nächsten Start wird die alte Version gegen die möglicherweise migrierte Datenbank gestartet.

Auch Item 1 bleibt dadurch offen: Bei veraltetem `launcher_sha` kann ein zweiter Wiederanlauf in `_record_code()` (`launcher.py:558`) einen Snapshot mit dem alten Start-Token zurückhalten. Launcher A entfernt den Token und prüft Sperre und Port als frei. Schreibt B danach seinen Snapshot zurück, wird der verspätete Zielserver wieder zugelassen, während A bereits den Restore beginnt. Die nachgestellte Token-Prüfung wechselte dabei von `False` auf `True`.

Atomisches `os.replace()` verhindert veraltete Schreibzugriffe nicht. Konkurrierende Launcher müssen installationsweit serialisiert und Änderungen an `install.json` gegen verlorene Aktualisierungen abgesichert werden.

**[major] [src/aido/updater/launcher.py:305](C:/rv/closeout/src/aido/updater/launcher.py:305) – Probe-Fehler reaktiviert NEU-4**

Ein Timeout der Probe nach 60 Sekunden beweist nicht, dass der anschließend gestartete Server seine Konfiguration nicht laden kann. Trotzdem verwendet `restored_address()` dann wieder den alten Zeilenparser.

Reproduktion im Speicher: Gesicherte Konfiguration `"port": 8001`, keine Port-Überschreibung; `subprocess.run()` der Probe wirft `TimeoutExpired`. Das echte `load_config()` liefert weiterhin **8001**, `restored_address()` dagegen **8000**. Mit den Originalmethoden ergibt sich anschließend:

`alte Sicherung herstellen → alte Version starten → Health auf 8000 → stoppen → Rückkehr rückgängig machen → neue Version starten`.

Das kann beispielsweise nach einem langsamen ersten Import auftreten, während der spätere Server innerhalb seines Health-Fensters erfolgreich startet. Die Aussage in `docs/UPDATER.md:124`, bei gescheiterter Probe starte auch der Server nicht, ist daher falsch. Ohne verlässliche Adresse sollte der Launcher vor dem Restore abbrechen oder die Probe wiederholen.

**[minor] [docs/UPDATER.md:119](C:/rv/closeout/docs/UPDATER.md:119) – Token-Garantie benötigt Voraussetzungen auf beiden Seiten**

Das Alter der Zielversion allein genügt nicht: `cli.py:126` überspringt die Freigabeprüfung vollständig, wenn kein Token vorhanden ist. Das betrifft einen alten Launcher mit neuem Server sowie ausdrücklich die best-effort-Starts aus `launcher.py:293`.

Im Speicher lief der neue Server ohne Token trotz fehlendem `launch`-Eintrag bis zum Datenbankzugriff. Die Kompatibilität ist beabsichtigt; die Dokumentation muss die Garantie jedoch auf tokenisierte Starts beschränken und die verbleibenden Grenzen aus den beiden major-Befunden berücksichtigen.

Prüfumfang: lokal unter Python 3.13.16 wurden der angegebene Diff, gezielte In-Memory-Abläufe einschließlich `renewed()` mit altem und neuem Eltern-Launcher, YAML/Umgebung, belegtem Port und Fehlerpfaden sowie echte `msvcrt`-Exklusivität und Freigabe über lesende Handles geprüft; vollständige Dateisystemtests scheiterten an der Schreibsperre unter `%TEMP%`, reale Server-, Netzwerk- und gleichzeitige `os.replace()`-Tests wurden nicht ausgeführt, Checkout-Dateien nicht geändert und keine Agenten gestartet.