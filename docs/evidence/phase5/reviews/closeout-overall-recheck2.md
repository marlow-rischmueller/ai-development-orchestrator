VERDICT: CHANGES_REQUESTED

| Befund | Status | Evidenz und Bewertung |
|---|---|---|
| **major: Schutz rücksetzbarer Nutzereingaben** | **PARTIALLY** | Neu eintreffende Schreibanfragen werden in beiden geschützten Zuständen abgewiesen. Bereits eingelassene Anfragen und der eigenständige CLI-Scheduler bleiben jedoch ungeschützt; siehe unten. |
| **minor: Falsche Startzusage / Befund 3** | **FIXED** | [UPDATER.md:140](C:/rv/closeout/docs/UPDATER.md:140) unterscheidet jetzt korrekt zwischen dauerhaftem Lesefehler und fehlgeschlagenem Schreiben bei verlässlich gelesenem, sicherem Zustand. Der Lesefehler führte erneut zu Exit 3 ohne Serverstart. |
| **Befund 1: Arbeitsannahme vor dauerhafter Wechselbestätigung** | **PARTIALLY** | Der eingebettete Scheduler und neue HTTP-Schreibanfragen sind geschützt. Die Sperre gilt aber weiterhin nicht für alle ausführenden Prozesse und Schreibzeitpunkte. |
| **C3-Befund 1: Unbestätigter Server arbeitet weiter** | **PARTIALLY** | Die Prozessbeendigung bei gescheiterter Bestätigung bleibt wirksam. Zwischenzeitlich entstandene Änderungen können über die verbleibenden Wege weiterhin verloren gehen. |

**[major] [src/aido/web/app.py:175](C:/rv/closeout/src/aido/web/app.py:175) – Bereits eingelassene Schreibanfrage umgeht nachträglich gesetzte Schutzsperre**

Die Middleware prüft den Wartungszustand einmal, bevor `call_next()` unter anderem den Anfragekörper einliest. Während der gewöhnlichen Update-Vorbereitung darf eine Schreibanfrage diese Stelle passieren. Wartet sie anschließend noch auf ihren Körper, kann inzwischen `_abort()` wegen unlesbarer Metadaten nach `WITHDRAW_FAILED` wechseln. Die bereits eingelassene Anfrage erreicht danach trotzdem den schreibenden Router.

Im vollständigen FastAPI-/Starlette-ASGI-Pfad reproduziert: POST für eine neue Aufgabe während der Vorbereitung eingelassen, Anfragekörper verzögert, ursprüngliche Stornierungslogik durch fünf Lesefehler in `WITHDRAW_FAILED` gebracht, Körper anschließend geliefert. Ergebnis: **HTTP 201 und gespeicherte Aufgabe trotz aktiver Schutzsperre**. Eine anschließende Wiederherstellung des vorherigen Datenbankstands entfernte diese Aufgabe.

Bleibt dabei eine bestätigte Datenrücksetzung vorgemerkt, kann der nächste Launcherstart die erfolgreich angenommene Eingabe verlieren. Die Schutzprüfung muss deshalb auch den tatsächlichen Schreibzeitpunkt absichern und mit dem Zustandswechsel koordiniert werden.

**[major] [src/aido/cli.py:201](C:/rv/closeout/src/aido/cli.py:201) – Eigenständiger Scheduler ignoriert die Updatesperre**

`aido scheduler` baut einen eigenen Orchestrator mit `maintenance = None`, ruft Plan-Recovery auf und startet den Scheduler. Er initialisiert weder die Bestätigungssperre noch eine gemeinsame Sperre gegen die Datenwiederherstellung.

Reproduziertes Szenario: Der Webserver verwendet `scheduler_enabled: false` und steht in `UNCONFIRMED` beziehungsweise `WITHDRAW_FAILED`. Im selben Datenordner startet anschließend `aido scheduler`. Mit der ursprünglichen CLI-Funktion, Schedulerlogik und dem Mock-Planer im Speicher übernahm er die freie Lease, setzte einen wartenden Run fort und stellte einen fälligen Plan fertig. Die Wiederherstellung des gespeicherten Datenbankstands löschte das neue Planergebnis. Dies funktionierte auch mit gesetzten Installations-, Versions- und Token-Umgebungsvariablen eines aktuellen Launchers.

Eine gehaltene Webserver-Lease verhindert die Übernahme vorübergehend; sie schützt weder den dokumentierten Betrieb ohne eingebetteten Scheduler noch die Wiederherstellung nach Freigabe der Lease. Der Schutz muss auch diesen CLI-Prozess und den Launcher übergreifen.

Die übrigen geprüften HTTP-Router werden von der Middleware erfasst: Alle **34 schreibenden Route-/Methodenkombinationen** wurden in beiden Schutzständen abgewiesen. Einen zusätzlichen Nutzereingabepfad über GET fand ich nicht; WebSocket- und Streaming-Routen sind nicht implementiert. Health- und Lesezugriffe bleiben erreichbar. Pause, Stop und Planabbruch erhalten ebenfalls 409; im geschützten Webprozess fand ich dadurch keinen eigenständigen major-Fehler. Während der normalen Vorbereitung bleiben diese Aktionen erreichbar. Erfolgreiche Bestätigung, gewöhnlicher Start und Entwicklungsstart zeigten keine neue unnötige Sperre.

**Eignung für spätere Integration in main:** Es bleiben **zwei major-Befunde mit möglichem Verlust erfolgreich angenommener Eingaben beziehungsweise neuer Arbeitsergebnisse** offen; einen critical-Befund habe ich nicht festgestellt. Commit `0e27be2` ist aus Review-Sicht derzeit **nicht für eine spätere Integration in `main` geeignet**.

Prüfumfang: Korrekturdiff, betroffene Originalpfade, Tests und Dokumentation gelesen sowie gezielte SQLite-, CLI-, Zustandswechsel- und vollständige ASGI-Prüfungen im Speicher unter Python 3.13.16 ausgeführt; keine Dateiänderungen, kein Netzwerk, keine Agenten, keine vollständige Testsuite und keine Live-Serverläufe.