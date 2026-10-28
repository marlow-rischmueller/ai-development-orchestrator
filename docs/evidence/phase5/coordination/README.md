# Update-Koordination – Sicherheitskorrektur vom 27.–28.10.2026

Arbeitsbranch: `fix/update-write-coordination`, Ausgangspunkt **49af1fb** auf
`fix/phase5-closeout`. Ausgangsarbeitsbaum sauber. `main` = `7f876b3`, bestehende
Integrations- und Entwicklungsbranches unverändert. Kein Merge, Push, Release oder
Git-Aufräumen Bestandteil dieser Arbeit.

## Ursachen und Reproduktion

Die beiden Major-Befunde aus `../reviews/closeout-overall-recheck2.md` haben dieselbe
Ursache: Ein prozesslokales Wartungsflag ist keine Synchronisation zwischen einer
angenommenen Operation und einer späteren Sicherung/Wiederherstellung.

* HTTP: Die bisherige Middleware prüfte vor dem Einlesen des Bodys. Ein anschließend
  verzögerter Request konnte nach dem Wechsel in `WITHDRAW_FAILED` noch schreiben.
* CLI: `aido scheduler` initialisierte/migrierte die DB, führte Plan-Recovery aus und
  erwarb seine Scheduler-Lease ohne gemeinsame Updatesperre. Die Lease allein schützt
  nicht vor später startenden Prozessen oder der Wiederherstellung.

Vor der Produktänderung wurden zwei Regressionstests ausgeführt: eine vollständige
ASGI-Anfrage mit kontrolliert zurückgehaltenem Body und eine Ausführung der originalen
Scheduler-CLI mit instrumentiertem Start/Stop. Beide scheiterten an den erwarteten
Sicherheitsbedingungen: `_reserve()` akzeptierte den Wechsel während der Anfrage;
die CLI startete trotz bereits reserviertem Update. Keine echte Benutzerdatenbank
wurde verwendet. Ein erster Testaufbaufehler (`EngineStore.db` statt `.database`)
wurde vorher korrigiert und zählt nicht als Fehlerreproduktion.

## Gewählte Lösung

Ein gemeinsames Protokoll im Datenordner, unabhängig von Installationsumgebungsvariablen:

1. `update-coordination.lock`: gemeinsame OS-Sperren für vollständige Operationen,
   exklusive Sperren für Wartungsübergänge, Migration, Snapshot und Restore. Windows:
   `LockFileEx`; POSIX: `flock`. Datei und Handle werden nicht an Agenten vererbt;
   die Sperrdatei wird niemals ersetzt oder gelöscht.
2. `update-coordination.json`: atomar ersetzter, vor Ersetzung geflushter Wartungszustand
   mit Protokollversion, Installationszuordnung und Generation. Er liegt **außerhalb**
   des DB-Backups. Ein Prozessabbruch gibt OS-Sperren frei, öffnet aber keine Wartung.
3. Generation: Ein Versionswechsel oder Recovery invalidiert alte DB-Handles und
   Prozesse. Sie müssen neu gestartet werden und können nicht versehentlich gegen den
   restaurierten Datenstand weiterarbeiten.

Die Update-Reservierung versucht eine exklusive Sperre ohne Wartezeit. Ist eine
Schreibanfrage oder ein Arbeitsschritt noch unterwegs, wird das Update abgelehnt.
Nach erfolgreicher Reservierung sind **alle neuen Schreibanfragen schon während der
Vorbereitung gesperrt**. Lesezugriffe halten ebenfalls kurze gemeinsame Sperren;
SQLite-Verbindungen sind während Wartung zusätzlich `query_only`.

HTTP-Leases umfassen den vollständigen ASGI-Lebenszyklus, einschließlich Body, Antwort
und etwaiger Hintergrundarbeit. Nur Install-/Rollback-Endpunkte reservieren selbst
exklusiv nach dem Einlesen ihres Bodys. Run-Start, Recovery und Scheduler-Tick halten
eine Lease über den ganzen Schritt einschließlich Git/Agent/Test/Ergebnisspeicherung.
Planer-Leases werden vor `Thread.start()` übernommen und erst nach Ergebnis/Fehler-
Speicherung freigegeben. Plan-Recovery erfolgt beim Web- und CLI-Start unter einer
exklusiven Datensperre, auch ohne eingebetteten Scheduler. Eine lebende Planung
verhindert diese Recovery; ein unbestätigter Zielserver verändert keine Pläne.
Der Erwerb der Scheduler-Lease allein ist kein Nachweis für verwaiste HTTP-Planer.

Der Launcher schließt die gemeinsame Sperre vor jeder Sicherung/Wiederherstellung.
Nur der von `serve` nach Server-Lock und Starttokenprüfung ausdrücklich zugelassene
Zielstart darf unter exklusiver Sperre migrieren. Seine normalen Arbeitszugriffe
bleiben gesperrt bis `install.json` bestätigt ist. Eine Scheduler-CLI erhält diese
Bootstrap-Ausnahme auch mit geerbten Launcher-Variablen nicht.

Abgebrochene Vorbereitung ohne offene Wechselabsicht kann der Launcher sicher lösen;
vorher muss unter `server.lock` feststehen, dass kein alter Webserver die Vorbereitung
noch ausführt. Auch gewöhnliche Neustarts schreiben Startmetadaten unter dieser Sperre;
verspätete alte Starts verlieren ihr Token vor der Freigabe.
offene oder unlesbare Wechselabsicht hält die Sperre geschlossen. Freigaben warten
höchstens zwei Sekunden auf kurze Leser; normale Operationen und Update-Reservierung
warten nicht auf OS-Sperren. Kein Lease-TTL entscheidet über die Sicherheit eines
noch laufenden Schreibers. Zusätzliche zufällige Backup-Namen verhindern Kollisionen
mehrerer Wechsel innerhalb derselben Sekunde.

## Alternativen und Abwägung

| Ansatz | Grund für Ablehnung |
|---|---|
| Nur erneute Prüfung vor jedem SQL-Write | Wieder neues Zeitfenster zwischen Prüfung und Write; schützt Git/Agentenarbeit nicht |
| Lange SQLite-Schreibtransaktion | Serialisiert unnötig und hält Stop/Pause auf; Restore ersetzt die DB-Datei außerhalb dieser Transaktion |
| Zeitlich ablaufende Lease/PID-Datei | Langsame oder überlebende Prozesse können nach Ablauf weiterarbeiten; PID-Wiederverwendung |
| Exklusive Sperre für jeden vollständigen Schritt | Lange Agentenaufrufe blockieren normale API-Steuerung |
| Sperre über gesamte Prozesslaufzeit | Ein leer laufender Scheduler verhindert jede koordinierte Wartung; unnötig grob |
| Gemeinsame Operations-Leases + dauerhafte Sperre + Generation | Parallelität im Normalbetrieb, geschlossen bei Unklarheit, begrenzte und verständliche Recovery |

Keine neue Dependency, kein neues Datenbankschema. Das gemeinsame Modul bleibt im
stdlib-Launcher, damit kopierter Launcher und Anwendung keine zweite Implementierung
des Protokolls benötigen. Das erhöht dessen Umfang, vermeidet aber Protokolldrift.

## Tests und Grenzen der Nachweise

Neue Tests: `tests/test_update_coordination.py` und
`tests/test_update_planning_recovery.py`. Bestehende Updater-Tests wurden um
Protokollversionen ihrer ausdrücklich simulierten Releases ergänzt. Eine alte Zusage
(Start trotz nicht zurücknehmbarem einfachen Update) wurde absichtlich verschärft:
offene Wechselabsichten bleiben geschlossen. Vorhandene Tests wurden nicht entfernt.

| Szenario | Nachweisart |
|---|---|
| Bereits eingelassene, verzögerte HTTP-Anfrage | Vollständiger ASGI-Stack, kontrollierte Body-Verzögerung, kein TCP für diesen Einzeltest |
| Normale parallele API-Eingaben | Echter uvicorn-Prozess, TCP/HTTP, 12 parallele erfolgreiche Aufgabenwrites |
| Zielserver vor Wechselbestätigung | Echter Server/Health-Check; POST 409; echte Scheduler-CLI wird abgewiesen |
| Separater Scheduler ohne/mit Launcher-Umgebung | Echte CLI-Kindprozesse mit eigenem temporärem Datenordner |
| Bereits initialisierter Scheduler | Eigener Prozess; Barriere zwischen Initialisierung und Lease-Erwerb |
| Mehrprozess-Sperre und Prozessabbruch | Echte OS-Leases, tatsächliches erzwungenes Ende des Lock-Halters |
| Dauerhafte Sperre nach Abbruch | Halterprozess wird beendet; neuer Start bleibt abgewiesen; Launcher-Recovery löst sichere Vorbereitung |
| Fehlmigration und Restore | Echter Kindprozess verändert SQLite absichtlich und endet mit Fehler; echter Launcher stellt Backup wieder her; alle 13 bestätigten Aufgaben erhalten |
| Generation/Neustart | Alte Handles abgewiesen; frisch initialisierte DB nutzbar |
| Unlesbarer Zustand, gesperrte Metadaten, voller Datenträger | Fehler injiziert bzw. beschädigte temporäre Zustandsdatei; keine reale volle Systemplatte |
| Normale Entwicklungszyklen | Vorhandene Engine-/Planer-/Git-/GUI-Suite mit Mock-Agenten; keine zusätzlichen realen Modellaufrufe |
| Verwaiste Planung beim Web-/CLI-Start | Persistierter `running`-Plan simuliert den zurückgebliebenen Zustand; kein Prozessabbruch in diesen Einzeltests |
| Lebender HTTP-Planer bei Scheduler-Erwerb/Recovery | Echter Hintergrundthread und echte Operationslease; Planerarbeit kontrolliert simuliert |

Die echten Servertests verwenden den Interpreter dieses Checkouts statt neu per pip
installierter Release-venvs. Sie prüfen nicht Download, Releaseveröffentlichung oder
eine Aktualisierung der vorhandenen stabilen Benutzerinstallation. Kein Stromausfall
oder kompletter Rechnerneustart wurde provoziert. POSIX-Verhalten ist unter Windows
nicht live belegt. OS-Sperren setzen ein lokales Dateisystem mit verlässlichen Locks
voraus. Prozesse vor Einführung des Protokolls und fremde direkte SQLite-Schreiber
können nicht nachträglich zur Kooperation gezwungen werden.

### Windows-Testumgebung

Ein Batch paralleler Shellstarts scheiterte viermal im selben Batch mit
`CreateProcessSecurityEnvironment failed (HRESULT = 0x80070020)`, bevor die Befehle
ausgeführt wurden. Danach keine parallelen Shellstarts und keine Änderung an
Windows-Sicherheitseinstellungen, keine Installation weiterer Sandbox-Systeme.
Notwendige Git-Ref-Änderungen und Host-Tests wurden über die vorhandene Freigabegrenze
angefordert. Kurze pytest-Pfade `.pt`/`.p2` vermeiden die dokumentierten Git-Pfadprobleme.

Der abschließende Host-Testaufruf auf `3bef448` wurde am 27.10. von der automatischen
Freigabeprüfung **nicht ausgeführt**, weil deren Nutzungslimit erreicht war
(`Automatic approval review failed: You've hit your usage limit`). Dies war keine
Sicherheitsbewertung des Befehls. Keine Umgehung und kein Wiederholungsversuch am
selben Tag. Der am 28.10. erneut autorisierte Aufruf wurde regulär gestartet.

Zwischenläufe wurden ausgewertet: falscher Testdatenpfad, nicht geschlossene SQLite-
Testverbindung und die Unterscheidung zwischen Windows-venv-Starter und tatsächlichem
Prozess beim Crash-Test wurden korrigiert. Die Crash-Probe verwendet den tatsächlichen
Basisinterpreter und eine begrenzte Wartezeit für OS-Lock-Cleanup. Kein Fehler wurde
durch Überspringen des Tests verdeckt.

### Abschließende Ergebnisse

* Erster vollständiger Host-Lauf: **668 passed, 28 skipped, 1 failed**, 622,61 s.
  Fehler: `test_complete_user_journey` erwartete „Erste Schritte“ innerhalb von 5 s;
  die Systemansicht hatte noch keine Inhalte. Kein SQLite-/Koordinationsfehler im Log.
  Die genaue Ursache dieses einzelnen GUI-Timeouts ist nicht nachgewiesen.
* Gezielter Nachlauf einschließlich GUI, aller neuen Koordinationstests und Updater:
  **59 passed**, 98,27 s. Kein Timeout verlängert und kein Test übersprungen; bei einem
  erneuten GUI-Fehler werden jetzt Browserfehler und offene Requests mit Dauer protokolliert.
* Der bestehende best-effort HTTP-Weckruf einer beendeten Testserver-Fixture schließt
  jetzt seine Antwort und behandelt erwartete Verbindungsfehler; zuvor erschien dafür
  eine unbehandelte Thread-Warnung, ohne fehlerhaften Produktzustand.
* Zweiter vollständiger Host-Lauf: **669 passed, 28 skipped**, 649,38 s; GUI bestanden.
  JUnit: lokal `.agent-output/coordination-final.xml` (nicht eingechecktes Laufartefakt).
  Während dieses Laufs wurde die zusätzliche Server-Sperre für Launcher-Neustarts
  ergänzt; ihre gesonderte abschließende Prüfung folgt im nächsten Eintrag.
* Prüfung nach Wiederaufnahme (Koordination, Updater, Server): **75 passed, 1 skipped,
  1 failed**, 84,40 s. Der einzelne Test verlangte noch einen direkten tokenlosen
  Start bei unlesbarer `install.json`; die nun auch im direkten Startpfad strikte
  Prüfung verweigert ihn korrekt. Test auf keinen Start und unveränderte Datei
  angepasst. Gezielte Prüfung dieser Startpfade: **6 passed**, 2,78 s.
* `ruff check .`, `ruff format --check src tests` und `git diff --check`: bestanden.
* Vollständiger Host-Lauf auf **`ed75e58`**, ohne Produktänderungen während des Laufs:
  **670 passed, 28 skipped**, 604,41 s. JUnit: lokal
  `.agent-output/coordination-ed75e58.xml`.
* Unabhängige [Review R1](review-r1.md), frischer Codex-Agent mit GPT-6.1 Sol / High:
  ursprüngliche Befunde A/B **FIXED**, aber **CHANGES_REQUESTED** wegen zweier
  neuer Plan-Recovery-Probleme (verwaiste Pläne ohne Scheduler; laufende HTTP-Planer
  fälschlich unterbrochen). Die vollständige Suite allein war keine Freigabe.
* Vier gezielte Regressionstests für R1: vor Korrektur **3 failed, 1 passed**,
  2,91 s; danach **4 passed**, 4,87 s. Korrektur: exklusive Startup-Recovery statt
  Recovery beim Scheduler-Lease-Erwerb. Unbestätigte Ziele ändern weiterhin keine Pläne.
* Erweiterte Korrekturprüfung (Plan-Recovery, gesamte Koordination, Quotenpausen,
  Engine-Erweiterung, Updater und Serverstart): **126 passed, 1 skipped**, 168,27 s;
  Host-Lauf mit lokalen HTTP-Verbindungen, JUnit lokal
  `.agent-output/coordination-r1-targeted.xml`. Ruff, Formatprüfung und Diffprüfung sauber.
* Unabhängige [Nachprüfung R2](review-r2.md) auf **`3bef448`**: **APPROVED**,
  A/B/F1/F2 **FIXED**, keine offenen Befunde. Eigene zusätzliche Mehrprozessprobe
  schützt lebenden Planer vor Recovery; alte Generation wird abgewiesen.
* Vollständiger Lauf am 28.10. auf `3bef448` nach einem Fehler vorzeitig beendet,
  daher kein vollständiges Ergebnis: bestehender Test
  `test_period_report_keeps_the_historical_correction_count` mischte die feste
  Testuhr (25.10.) mit einem Berichtsfenster ab realem Heute minus zwei Tagen.
  Seit 28.10. fiel der Run aus dem Fenster (`StopIteration`). Testuhr nur in diesem
  Test auf dessen Echtzeitfenster ausgerichtet; Produktcode unverändert.
  Gezielte Prüfung danach: **1 passed**, 7,29 s. Keine Tests entfernt/übersprungen.
* **Abschließender vollständiger Host-Lauf auf `e357032`: 674 passed, 28 skipped,
  3 warnings**, 601,24 s (28.10.). JUnit lokal
  `.agent-output/coordination-e357032.xml`: 702 Fälle, keine Fehler/Failures.
  Übersprungen: 19 POSIX-Berechtigungsfälle, 9 hier nicht erlaubte Symlink-Fälle.
  Warnungen: bestehende Starlette/httpx-Abkündigung und zweimal Nicht-Sammeln der
  Datenklasse `TestRecord`; kein neuer Produktbefund. Keine Produkt-/Teständerung
  während des Laufs; danach ausschließlich Dokumentationsabschluss.
  Kein erster Fehllauf wird als bestanden gezählt.

## Abschluss und Git-Stand

**Bereit für die anschließende Git-Konsolidierung in einer separaten Sitzung.**
Keine offenen Befunde aus R2; vollständige Suite erfolgreich. Dies ist keine
Bereitstellung in der stabilen Installation. Die untenstehenden Einführungsvoraussetzungen
und Grenzen bleiben gültig.

* Verifizierte Basis: `49af1fbeec714c0b5541f84b7d590b8b8f3c985e`.
* Koordinationsimplementierung: `ed75e58cfddda323b998f8bf0dd0be848f7c48fb`.
* Unabhängig freigegebener Produktstand: `3bef44845029e47d334b8f013372b3951e96f422`.
* Vollständig getesteter Stand einschließlich unabhängig geprüfter Testkorrektur:
  `e357032a2d4eae4351de87c5611cd2138514c540`. Produktdiff gegenüber `3bef448` leer.
* Branch bleibt `fix/update-write-coordination`; nachfolgender Abschlusscommit enthält
  ausschließlich Dokumentation. Aktuellen Dokumentations-HEAD zeigt `git log -1`.
* `main` bleibt `7f876b345ed52bf40d21e22df2c29cad9d489224`, `fix/phase5-closeout`
  bleibt `49af1fb`, die bestehenden Entwicklungs-/Integrationsbranches bleiben erhalten.
  Kein Merge, Push, Release oder Branch-Löschen.

Die Architektur ergänzt einen gemeinsamen Synchronisationsmechanismus ohne Dependency
oder Schemaänderung. Das vergrößert den stdlib-Launcher, hält das Protokoll aber an
einer Stelle. Normale API-Operationen bleiben parallel; Wartungswechsel erfordern eine
freie exklusive Sperre. Für die Zusatzkosten im Normalbetrieb wurde kein gesonderter
Performancebenchmark durchgeführt.

## Betrieb und verbleibende Einschränkungen

* Einführung in eine bestehende Installation: alle alten Webserver/Scheduler zuerst
  beenden, aktualisierten Launcher und Code gemeinsam bereitstellen. Das wurde am
  vorhandenen stabilen Benutzerbestand bewusst nicht durchgeführt.
* Ein Ziel ohne `coordination_protocol = 1` wird vor Snapshot/Start abgelehnt. Auch
  vorbereitete Altversionen dürfen den Launcher nicht zurückstufen. Eine manuelle
  Rückkehr zu solchen Altversionen benötigt einen gesonderten Offline-Migrationsplan.
* Bei unlesbarer/gesperrter Zustandsdatei Fehlerursache beheben und Launcher erneut
  starten. Die Koordinationsdateien nicht als vermeintlich veraltete Locks löschen.
* Ein vor dem Wechsel initialisierter separater Scheduler muss neu gestartet werden;
  Generationserkennung blockiert ihn absichtlich. Keine automatische Codeaktualisierung
  eines bereits laufenden Fremdprozesses.
* Ein weiterer Web-/CLI-Start benötigt für Initialisierung und Plan-Recovery exklusive
  Datenzulassung. Noch laufende Arbeit kann ihn vorübergehend abweisen. Nach deren Ende
  erneut starten; die Recovery wartet begrenzt und erklärt keinen lebenden Plan für verwaist.
* Bestätigte manuelle Schema-Rückkehr bleibt ausdrücklich destruktiv bezüglich Daten
  seit der ausgewählten Sicherung. Diese vorhandene Benutzerentscheidung wird nicht
  in eine verlustfreie Rückkehr umgedeutet.
* Schutz gegen Prozessabbruch ist geprüft; vollständige Hardware-/Dateisystem-
  Stromausfalldauerhaftigkeit ist damit nicht bewiesen.

## Messdaten

Messbeginn der Sitzung laut Uhrwerkzeug: **2026-10-27 12:32:10 UTC**.
Messpunkt nach erfolgreicher Abschlusssuite: **2026-10-28 17:10:07 UTC**.
Differenz: **28 h 37 min 57 s**, einschließlich der langen Limitunterbrechungen,
Analyse, Ausführung, Wartezeiten und Freigaben; keine aktive Arbeits- oder Modellrechenzeit.
Die Fortsetzung am 28.10. bis zu diesem Messpunkt umfasst **13 min 53 s**.
Der anschließende Dokumentationscommit ist in diesem Messintervall nicht enthalten.
Tokenzahlen und
ChatGPT-Plus-Kontingentverbrauch sind für diese Hauptsitzung über die verfügbaren
Werkzeuge nicht ausgewiesen; keine Schätzung als Messwert. Die Modellkennung der
laufenden Hauptsitzung ist ebenfalls nicht als unabhängig ablesbarer Messwert vorhanden.

Der Nutzer meldete eine Unterbrechung durch das Nutzungslimit und danach dessen Reset.
Wiederaufnahme laut Uhrwerkzeug: **2026-10-27 18:49:58 UTC**. Der exakte Beginn der
Limitunterbrechung wurde nicht gemessen. Eine Nettoarbeitszeit ohne diese Pause lässt
sich daher nicht belastbar ausweisen; die Gesamtdifferenz darf nicht als aktive
Bearbeitungs- oder Modellrechenzeit bezeichnet werden.

Weitere Wiederaufnahme: **2026-10-28 16:56:14 UTC** (Uhrwerkzeug). Die aktuelle
Hauptsitzung ist laut Sitzungsanweisung GPT-6.1 Sol; der Nutzer nennt High Effort.
Für diese Fortsetzung werden ebenfalls keine Token- oder Kontingentzähler angeboten.
