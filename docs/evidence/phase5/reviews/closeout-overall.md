VERDICT: CHANGES_REQUESTED

| C3-Befund | Status | Evidenz und Bewertung |
|---|---|---|
| Abschlussbestätigung nicht schreibbar; unbestätigter Server läuft weiter | **PARTIALLY** | `launcher.py:549–570` wiederholt die Bestätigung und beendet den Zielprozess bei endgültigem Schreib- oder Lesefehler mit Exit 3. Das dauerhafte Weiterlaufen ist behoben. Vor dem Stopp kann der Server jedoch weiterhin Arbeit annehmen, die die anschließende Recovery löscht; siehe Befund 1. |
| Lesefehler von `install.json` wirkt beim Launcher wie „nichts offen“ | **FIXED** | `install_strict()` und seine Verwendung in `_run()`, `switch()` und `_rollback()` verhindern das Überspringen aufgezeichneter Transaktionen bei den geprüften Lesefehlern. Vorübergehende Fehler werden wiederholt; anhaltende Fehler führen ohne weiteren Serverstart zum Abbruch. Derselbe Fehlertyp bleibt allerdings im serverseitigen Stornierungspfad offen; siehe Befund 2. |

| Abschnitt | Status | Evidenz und Ehrlichkeit der Dokumentation |
|---|---|---|
| **1. Vertrauenswürdige Projektregeln** | **Implementiert** | Unverändert; R1–R3 und bisheriges Gesamtreview tragen die Bewertung. Keine Abschlussänderung greift in Regeln oder deren Übergabe ein. Darstellung weiterhin zutreffend. |
| **2. Verlässliche große Reviews** | **Implementiert** | Coverage-Gate einschließlich Wiederanlauf bei `integrating` laut bisherigen Nachprüfungen geschlossen. Seitdem unverändert; keine neue Beeinträchtigung festgestellt. |
| **3. Modellwahl und Lernen** | **Implementiert** | Frühere Korrekturen zu vollautomatischer Lernevidenz und aktuellen Effort-Grenzen bleiben unberührt. Echte Rollenwahl und lediglich simulierte Lerneffekte werden zutreffend unterschieden. |
| **4. KI-Planer** | **Implementiert** | Rollenwahl, Regel-Snapshot, editierbare Entwürfe und Import unverändert. Das erneute Anlaufen während eines unbestätigten Versionswechsels ist ein offenes Integrationsproblem des Updaters, siehe Befund 1. |
| **5. Testzuverlässigkeit und Freigabegates** | **Teilweise** | Watchdog, Fehlerprotokoll und Gates vorhanden. README nennt 632 bestandene Tests auf `8c98ef2`; eine vollständige Suite auf `e138b20` ist darin nicht nachgewiesen. Ursache des sporadischen B-Fehlers bleibt ausdrücklich unbekannt. |
| **6. Kontrollierte Eigenentwicklung** | **Implementiert** | Getrennte stabile Installation und GUI-Durchlauf bis `807fa8b` dokumentiert; inzwischen auch Umgebung B mit 188 bestandenen Tests angegeben. Der widersprechende ältere Satz „noch nicht gelaufen“ muss bereinigt werden. Die Übernahme des Ergebnisses ist eine Nutzerentscheidung. |
| **7. Ein-Klick-Updater** | **Teilweise** | Token-Entzug, Launcher-Serialisierung und Konfigurationsprobe schließen Item 1 und NEU-4 unter den dokumentierten Versionsvoraussetzungen. GUI-E2E auf dem Abschlussstand ist hinterlegt. Zwei weiterhin reproduzierbare Datenverlustpfade verhindern die Freigabe. |
| **8. Unabhängige Reviews und Abschlussqualität** | **Teilweise** | Reviewhistorie einschließlich fehlender Freigaben ist vorhanden. Dieses Review bestätigt wesentliche Korrekturen, findet aber weiterhin major-Probleme. README nimmt die erfolgte erneute Gesamtprüfung bereits vorweg, ohne dort deren Ergebnis anzuführen. |
| **9. Abschlussbericht und Erfolgskriterien** | **Teilweise** | Featurestatus, Bedienung und E2E-Nachweise vorhanden; Abschluss- und Übergabedokumente widersprechen sich. Lokales `main` steht weiterhin auf `7f876b3`; Remote-Status ohne Netzwerk nicht geprüft. |

Die durch `install_strict()` neu verweigerten Starts bei dauerhaft unlesbaren oder ungültigen Metadaten sind sachlich erforderlich. In den geprüften gewöhnlichen Start- und Abbruchfällen fand ich keine unnötige Startsperre: Insbesondere startet eine transaktionsfreie Installation weiterhin bei nicht schreibbaren Metadaten, während nicht sicher zurückgezogene Datenrücksetzungen den Start verhindern.

**[major] [src/aido/updater/launcher.py:554](C:/rv/closeout/src/aido/updater/launcher.py:554) – Arbeitsannahme vor dauerhafter Wechselbestätigung bleibt möglich**

Der Zielserver läuft bereits, während der Launcher die Abschlussbestätigung wiederholt. Seine neue Orchestrator-Instanz hat keine Wartungssperre; `switching` blockiert in `UpdateService.blockers()` ausschließlich weitere Update-/Rollback-Aufträge.

Konkretes Szenario: Ein Update startet erfolgreich. Die Abschlusswrites scheitern wiederholt mit `PermissionError`. Während der Wiederholung nimmt der Server Änderungen an oder setzt einen wartenden Plan fort. Anschließend stoppt e138b20 den Server korrekt mit Exit 3. Beim nächsten Start restauriert `_rollback()` jedoch die Sicherung vor dem Update und verwirft diese inzwischen entstandenen Änderungen.

Im Speicher reproduziert, zusätzlich mit dem unveränderten Methodenrumpf von `PlanningService.resume_due()`: Ein wartender Plan wurde bei vorhandenem `switching` als `running` aufgenommen; seine modellierten Datenänderungen verschwanden beim Wiederanlauf.

**Regressionseinordnung:** Die fehlende Arbeitsbarriere bestand bereits vorher. e138b20 beseitigt das unbegrenzte Weiterlaufen, lässt aber die Datenverlustklasse bestehen und fügt ausdrückliche Wiederholungswartezeiten hinzu. Bis zur dauerhaften Bestätigung müssen mutierende Arbeit und automatische Planwiederaufnahme gesperrt bleiben.

**[major] [src/aido/updater/install.py:223](C:/rv/closeout/src/aido/updater/install.py:223) – Lesefehler bei der Stornierung hebt die Wartungssperre trotz vorgemerkter Datenrücksetzung auf**

`cancel_switch()` verwendet weiterhin `data()` → fehlertolerantes `read_json()`. Ein Lesefehler ergibt `{}`; die Methode meldet dadurch implizit erfolgreiche Stornierung, ohne `pending` entfernt zu haben. `UpdateService._abort()` hebt anschließend die Wartungssperre auf.

Mit den Originalmethoden reproduziert:

1. Ein bestätigter Schema-Rollback schreibt `pending.restore_backup`.
2. Der nachfolgende Fortschrittswrite scheitert.
3. Beim Abbruch schlägt genau das Lesen von `install.json` einmal fehl.
4. Ergebnis: `maintenance=None`, `_busy=False`, Datenrücksetzung weiterhin vorgemerkt.
5. Nach weiterer Arbeit führt der nächste Launcherstart die Rücksetzung aus und entfernt diese Änderungen.

**Regressionseinordnung:** Bereits in `8c98ef2` vorhanden; durch e138b20 nicht eingeführt. Die strikte Leseentscheidung wurde bislang nur im Launcher ergänzt. Auch die Stornierung muss einen verlässlich gelesenen Zustand voraussetzen und bei Unsicherheit die Wartungssperre behalten.

**[minor] [docs/UPDATER.md:133](C:/rv/closeout/docs/UPDATER.md:133) – Dokumentierter Wiederherstellungs- und Abschlussstand widerspricht dem Code**

Die Aussage, der Launcher starte bei fehlenden oder veralteten Statusdateien trotzdem die funktionierende Version, widerspricht den beabsichtigten Exit-3-Abbrüchen. Auch der Probe-Abbruch startet bei nicht zurückziehbarem Restore ausdrücklich keinen Server.

Zusätzlich nennt `docs/evidence/phase5/README.md:75` den entfernten Zeilenparser und die inzwischen abgesicherte Startverzögerung weiterhin als aktuelle offene Probleme. Zeile 29 erklärt Umgebung B für ausstehend, Zeile 70 für bestanden; Zeile 64 behauptet eine erneute Gesamtprüfung ohne das angekündigte Ergebnis. Checkpoint und Handoff führen ebenfalls ältere offene Stände. Diese Zusammenfassungen müssen auf einen konsistenten Abschlussstand gebracht werden.

**Regressionseinordnung:** Überwiegend fortgeschriebene Alttexte; die vorweggenommene Gesamtprüfungsbehauptung kam mit den Abschlussarbeiten hinzu.

**Eignung für spätere Integration in main:** Der Stand ist derzeit aus Review-Sicht nicht freigabefähig: Es bleiben zwei major-Befunde zum Schutz zwischenzeitlich angenommener Arbeit offen; einen critical-Befund habe ich nicht festgestellt. Die wesentlichen Abschlusskorrekturen sind wirksam, benötigen aber eine Arbeitsbarriere bis zur Wechselbestätigung und eine verlässlich bestätigte serverseitige Stornierung. Integration, Release-Tags und Übernahme des Selbstentwicklungsbranches bleiben Nutzerentscheidungen und sind selbst keine Mängel.

Prüfumfang: Anforderungen, Reviewhistorie, Abschlussdiff und Nachweise gelesen; unter Python 3.13.16 insgesamt 60 In-Memory-Matrixfälle, gezielte Reproduktionen mit Originalmethoden und Doubles sowie zwei vorhandene Testfunktionen ausgeführt, ohne Dateien zu ändern, Netzwerk oder Agenten zu nutzen; keine vollständige Testsuite und keine eigenen Live-Serverläufe.