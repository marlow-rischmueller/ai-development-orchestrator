VERDICT: CHANGES_REQUESTED

| Anforderung | Bewertung | Evidenz |
|---|---|---|
| Installierte und verfügbare Version, Quelle und Änderungen anzeigen; nur verifizierte Releases anbieten | Teilweise erfüllt | GUI zeigt die Informationen; Tagtyp, Branch und Codeversion werden geprüft. Der Gate-Nachweis wird jedoch unzureichend validiert. |
| Genau den geprüften Commit installieren | Erfüllt | `prepare()` verwendet die Commit-ID und kontrolliert anschließend `HEAD`. Ein nachträglich verschobenes Tag ersetzt diesen Commit nicht. |
| Vertrauenswürdige Git-Quelle und sichere Git-Aufrufe | Erfüllt im dokumentierten Vertrauensmodell | Quellenfilter, deaktivierte Hooks, keine Übernahme der Git-Konfiguration des Quellrepositories. `--prune-tags` betrifft den eigenen Mirror. Ohne Signaturpflicht wird den Schreibberechtigten der Quelle vertraut. |
| Ein bestätigter Knopf führt bis zur wieder nutzbaren Anwendung; verständliche Fortschritts- und Fehleranzeige | Teilweise erfüllt | Normalablauf und Exit-Code 75 vorhanden; mehrere Fehlerpfade beenden den Launcher oder hinterlassen dauerhafte Fortschrittszustände. |
| Daten, Einstellungen und laufende Entwicklungsarbeit schützen | Teilweise erfüllt | SQLite-Backup-API, geschlossene Backup-Verbindungen und POSIX-Dateirechte vorhanden. Keine durchgehende Schreibsperre; Konfiguration wird nicht wiederhergestellt. |
| Sicherer Rückweg, ausdrückliche Entscheidung bei Datenverlust | Teilweise erfüllt | Automatischer Startfehler-Rollback und Schemawarnung vorhanden. Sicherungszuordnung und Wiederaufnahme nach Launcher-Abbruch sind fehlerhaft. |
| Installation und Entwicklung trennen; keine Main-Merges, kostenpflichtigen Dienste oder stillen Zusatzinstallationen | Erfüllt | Eigene Quellkopien und venvs; Abhängigkeiten werden vor der Bestätigung angekündigt. |
| Pflicht-Gates einschließlich Umgebung B; ohne bestandene Gates keine automatische Freigabe | Teilweise erfüllt | A, B, Lint und Format sind definiert. Der Updater akzeptiert auch fehlende oder fehlgeschlagene Einzel-Gates. |
| Kein `shell=True`, nur Loopback, Schutz gegen fremde Webseiten und beliebige Befehlsausführung | Erfüllt | Bestehender Host-/Origin-/Fetch-Site-Schutz umfasst den neuen Router; Quelle und Befehle sind nicht frei über die API wählbar. |

[major] [src/aido/updater/releases.py:191](C:/rv/r7-updater/src/aido/updater/releases.py:191) – Pflicht-Gates werden nicht validiert

`_gates_ok()` prüft lediglich Präfix und ein enthaltenes `commit=<sha>`. Sowohl eine Zeile ohne Einzelergebnisse als auch `A=ok B=FAILED lint=ok format=ok` werden akzeptiert; im Speicher reproduziert. Ein entsprechend annotiertes Tag auf `main` mit passender Codeversion wird damit als reguläres Update angeboten, obwohl Umgebung B fehlt oder fehlschlug. Die vollständigen Pflichtfelder und die Commit-ID müssen exakt geprüft werden.

[major] [src/aido/updater/service.py:175](C:/rv/r7-updater/src/aido/updater/service.py:175) – Während der Vorbereitung neu gestartete Arbeit wird ungeprüft unterbrochen

Die Blockerprüfung erfolgt nur vor Fetch und Installation. Während der minutenlangen Vorbereitung können andere GUI-Tabs Runs oder Planungen starten; wartende Arbeit kann automatisch fortgesetzt werden. Danach fordert der Worker ohne erneute Prüfung den Neustart an. Das anschließende `service.stop()` storniert laufende Agentenaufrufe; Planungsthreads werden dabei nicht geordnet beendet. Im Speicher reproduziert: Nach Beginn neuer Arbeit erfolgen trotzdem Switch und Restart.

Auch andere Datenbankschreiber, etwa ein separat gestarteter Scheduler, werden nicht ausgeschlossen. Ein konsistenter SQLite-Snapshot verhindert keinen Verlust ihrer späteren Änderungen bei einem Restore. Benötigt wird eine verbindliche Wartungssperre über Prüfung, Umschaltung und Wiederherstellung.

[major] [src/aido/updater/service.py:149](C:/rv/r7-updater/src/aido/updater/service.py:149) – Parallele Update-Aufträge sind nicht atomar ausgeschlossen

Zwei Installationsanfragen können beide die Blockerprüfung passieren, während die jeweils andere noch in `check()` steht. `_worker` wird erst anschließend gesetzt; `_lock` schützt diesen Ablauf nicht. Beide Worker bearbeiten dann dasselbe Versionsverzeichnis. `prepare()` kann dabei das Verzeichnis des anderen Workers löschen, während dieser installiert oder bereits die Umschaltung anfordert. Zusätzlich konkurrieren die festen JSON-Temporärdateien. Update und Rollback müssen als atomar reservierte Operation serialisiert werden.

[major] [src/aido/updater/service.py:212](C:/rv/r7-updater/src/aido/updater/service.py:212) – Schema-Rollback verwendet eine flüchtige, möglicherweise falsche Sicherung

Die Sicherung wird ausschließlich aus dem letzten Fortschrittszustand gelesen. Beispiel: v1 verwendet Schema 1, v2 migriert erfolgreich auf Schema 2. Bereits die Vorbereitung von v3 löscht durch `reset=True` den Verweis auf die Sicherung mit Schema 1. Scheitert die Vorbereitung, ist der GUI-Rollback zu v1 deshalb gesperrt.

Scheitert stattdessen der Start von v3, zeigt `state.backup` anschließend auf eine Sicherung mit Schema 2, während `previous` weiterhin v1 ist. Ein bestätigter Rollback spielt dann das für v1 unlesbare Schema zurück. Diese Zuordnung wurde im Speicher nachvollzogen. Sicherungen müssen dauerhaft an Quellversion, Zielversion und Schema gebunden sein.

[major] [src/aido/updater/launcher.py:206](C:/rv/r7-updater/src/aido/updater/launcher.py:206) – Launcher-Abbruch verliert die noch ausstehende Gesundheitsprüfung

`pending` wird entfernt und `current` auf die neue Version gesetzt, bevor diese gestartet und geprüft wurde. Stirbt der Launcher danach, erkennt der nächste Start keine unvollständige Umschaltung: `run()` startet lediglich `current`, ohne Gesundheitsprüfung oder automatischen Rückweg.

Bei einer defekten neuen Version endet damit auch der erneute Start, obwohl vorherige Version und Sicherung vorhanden sind. Der Neustartpfad wurde im Speicher nachvollzogen. Die Umschaltung braucht einen dauerhaften Transaktionszustand bis zur bestätigten Funktionsfähigkeit beziehungsweise abgeschlossenen Wiederherstellung.

[major] [src/aido/updater/launcher.py:159](C:/rv/r7-updater/src/aido/updater/launcher.py:159) – Gesicherte Einstellungen werden nie wiederhergestellt

`snapshot()` kopiert `config.yaml`; `restore()` stellt ausschließlich die Datenbank wieder her. Migriert eine neue Version die Konfiguration in ein für die vorherige Version inkompatibles Format und scheitert anschließend, startet der automatische Rückweg mit dieser inkompatiblen Konfiguration. Der alte Server kann dann ebenfalls ausfallen.

Die Konfiguration muss Bestandteil der Wiederherstellung sein, einschließlich ihres ursprünglichen Zielpfads und des Zustands „Datei vorher nicht vorhanden“.

[major] [src/aido/updater/launcher.py:195](C:/rv/r7-updater/src/aido/updater/launcher.py:195) – Sicherungsfehler lassen die bereits gestoppte Anwendung ohne Rückkehr zurück

Zu diesem Zeitpunkt ist der alte Server beendet. Schlägt die Sicherung beispielsweise wegen eines durch die neue venv gefüllten Datenträgers fehl, läuft die Exception ungefangen aus dem Launcher. Es gibt weder einen Neustart der bisherigen Version noch einen abschließenden Fehlerstatus. Beim nächsten Launcher-Start wird wegen `pending` dieselbe Sicherung erneut versucht.

Der Fehler muss die bisherige Anwendung wieder verfügbar machen und verständlich gemeldet werden; die eigentliche Versionsumschaltung hat hier noch nicht stattgefunden.

[major] [src/aido/updater/service.py:183](C:/rv/r7-updater/src/aido/updater/service.py:183) – Vorbereitungs-Timeout hinterlässt dauerhaft „preparing“

`subprocess.run()` in `install._run()` kann `TimeoutExpired` auslösen. Diese Exception ist weder `SourceError` noch `OSError` und wird vom Worker nicht behandelt. Beispielsweise beendet ein nach 900 Sekunden abgebrochener Pip-Aufruf den Thread, während der Status `preparing` bleibt. Die GUI pollt weiter und deaktiviert die Update- und Rollbackknöpfe dauerhaft.

Mit dem unveränderten Klassen-Code und gemocktem Installer reproduziert: Worker beendet, unbehandelte `TimeoutExpired`, Phase weiterhin `preparing`.

[major] [src/aido/updater/launcher.py:110](C:/rv/r7-updater/src/aido/updater/launcher.py:110) – Gesundheitsprüfung ignoriert die konfigurierte Loopback-Adresse

Der Server unterstützt beispielsweise `host: "::1"` und `127.0.0.2`; der Launcher prüft immer `127.0.0.1`. Bei diesen erlaubten Konfigurationen wird eine funktionierende neue Version nach 120 Sekunden gestoppt und zurückgerollt.

Die verwendete Bindeadresse muss mit dem Port in die Umschaltanforderung übernommen werden. Während dieser falschen Prüfung bereits angenommene Änderungen können außerdem durch den automatischen Restore verloren gehen.

[minor] [src/aido/web/static/js/update.js:44](C:/rv/r7-updater/src/aido/web/static/js/update.js:44) – Neustartanzeige wartet bei dauerhaft ausgefallenem Server unbegrenzt

Die Prüfung der 180 Sekunden steht hinter zwei erfolgreichen API-Aufrufen. Bleibt der Server nach einem Launcher- oder Wiederherstellungsfehler unerreichbar, springt jeder Versuch vorher in `catch`; die Frist greift nie. Die GUI zeigt dauerhaft „AIDO startet neu“ ohne Fehler oder Wiederherstellungshinweis. Die Frist muss auch im Fehlerpfad ausgewertet werden.

Die vorhandenen Tests und E2E-Artefakte belegen den normalen GUI-Wechsel, einfache Tagfilter, einen frühen Server-Startfehler und einen manuellen Rückwechsel. Alle drei E2E-Versionen verwenden Schema 5; die defekte Version beendet `serve` vor der Datenbankinitialisierung. Damit sind weder Schema-Rollback noch Wiederherstellung nach Änderungen durch die defekte Version, konkurrierende Schreiber, Launcher-Abbruch oder voller Datenträger nachgewiesen. Die vollständige Testsuite wurde hier nicht erneut ausgeführt; die genannten gezielten Reproduktionen liefen ausschließlich im Speicher. Keine Dateien geändert, kein Netzwerkzugriff.