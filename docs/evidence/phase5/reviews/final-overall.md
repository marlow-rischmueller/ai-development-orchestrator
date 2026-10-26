VERDICT: CHANGES_REQUESTED

| Abschnitt | Status | Evidenz und Ehrlichkeit der Dokumentation |
|---|---|---|
| 1. Vertrauenswürdige Projektregeln | Implementiert | Rollenfilter, Vorschau und eingefrorene Regeln in `agents/rules.py`, Scheduler und Planer; Tests und dokumentierte CLI-Kanarienproben. Aktuelle Phase-5-Dokumentation beschreibt dies zutreffend. |
| 2. Verlässliche große Reviews | Teilweise | Pflichtdiffs, Kontextausschnitte, Nachladen und Coverage-Gate vorhanden. Beim Wiederanlauf bereits auf `integrating` stehender Altaufgaben greift die neue Coverage-Pflicht jedoch nicht. Die Aussage, alte Reviews würden wiederholt, ist damit zu pauschal. |
| 3. Anbietergebundene Modellwahl und Lernen | Teilweise | Anbieterbindung, Verfügbarkeitsprüfung, automatische Floors und Entscheidungsprotokolle vorhanden. Gemischte manuelle/automatische Entscheidungen verfälschen weiterhin Lernregeln; Wiederverwendung kann eine Effort-Grenze umgehen. Die Dokumentation überschätzt diese Garantien. |
| 4. Verbesserter KI-Planer | Implementiert | Eigene Rollensteuerung, gespeicherte Anbieter-/Modellwahl, Regel-Snapshot, editierbare Entwürfe und bestehender Import erhalten. Echter Planerlauf dokumentiert. Integration mit der Updater-Sperre bleibt fehlerhaft. |
| 5. Testzuverlässigkeit und Freigabegates | Teilweise | Watchdog, Fehlerprotokoll sowie Release-Gates A/B/Lint/Format vorhanden. Ursache des sporadischen Fehlers unbekannt; vollständiger Endstand nicht getestet. README benennt diese Grenzen ehrlich. |
| 6. Kontrollierte Eigenentwicklung | Teilweise | Getrennte Installation und echter GUI-Durchlauf bis Integrationscommit `807fa8b` belegt. Umgebung B auf diesem Ergebnis fehlt ausdrücklich. Zusätzlich besteht die unten beschriebene Wiederanlauflücke im Review-Gate. |
| 7. Ein-Klick-Updater | Teilweise | Release-Vertrauensprüfung, getrennte Versionen, Sicherungen und normale Update-/Schema-Rollback-Abläufe vorhanden und durch GUI-Evidenz belegt. Mehrere Wiederherstellungs- und Nebenläufigkeitsfehler bleiben. README nennt offene Punkte; `UPDATER.md` und `SECURITY.md` formulieren Schutzgarantien zu uneingeschränkt. |
| 8. Unabhängige Reviews und Abschlussqualität | Teilweise | R1–R3 und R4–R6 freigegeben; R7–R9 ausdrücklich nicht freigegeben. Die letzte Sicherheitsänderung ist ebenfalls nicht freigabefähig. Frühere fehlende Freigaben werden im README ehrlich ausgewiesen. |
| 9. Abschlussbericht und Erfolgskriterien | Teilweise | Featurestatus, E2E-Nachweise und offene Punkte vorhanden. Vollständige Endstandtests und belastbare Updater-Freigabe fehlen. Lokales `main` steht unverändert auf `7f876b3`; Remote-Status wurde ohne Netzwerk nicht verifiziert. |

**Prüfumfang:** 23 vorhandene Testfunktionen direkt und rein lesend erfolgreich aufgerufen; Migration 4→5 einschließlich Wiederholung im Speicher erfolgreich; Ruff und Formatprüfung bestanden. Fehlerpfade wurden mit Prozess-/Dateisystem-Doubles im Speicher reproduziert. Keine vollständige pytest-Suite und keine neuen Live-Agentenläufe. Keine Dateien geändert, kein Netzwerk genutzt.

**Regressionseinordnung:** Die folgenden Befunde betreffen neue Phase-5-Funktionen beziehungsweise deren Integration mit bestehenden Wiederanlaufpfaden. Eine Verschlechterung eines zuvor erfüllten Verhaltens gegenüber `4cc49d1` wurde damit nicht nachgewiesen.

**[major] [src/aido/updater/launcher.py:332](C:/rv/final-overall/src/aido/updater/launcher.py:332) - Freier Port erlaubt Restore trotz überlebendem Kindprozess**

Die letzte Änderung `2d674c0` ersetzt den unsicheren PID-Kill durch eine Portprobe. Ein nach dem Launcher-Abbruch überlebender Python-Prozess kann aber noch importieren und seinen Port erst anschließend binden. Der neue Launcher sieht dann einen freien Port, restauriert die Datenbank und startet die alte Version, während der neue Prozess weiterläuft. Damit sind konkurrierende Migrationen, Datenbankzugriffe und Portkonflikte weiterhin möglich. Im Speicher reproduziert: `port_answers=False` führt unmittelbar zu Restore und Altstart, ohne Nachweis des Prozessendes. Benötigt wird eine belastbare Prozess-/Installationssperre oder ein kontrollierter Stopp vor dem Restore.

**[major] [src/aido/updater/launcher.py:304](C:/rv/final-overall/src/aido/updater/launcher.py:304) - Statusschreibfehler verhindern die eigentliche Wiederherstellung**

`_rollback()` schreibt zuerst den Status und restauriert beziehungsweise startet erst danach. Bei vollem Datenträger oder einer Windows-Dateisperre beendet dieser Write den Launcher vor jeder Wiederherstellung. Auch der erste Statuswrite in `switch()` an Zeile 226 liegt außerhalb des Snapshot-Fehlerhandlers: Der alte Server ist bereits beendet, wird dann aber nicht neu gestartet. Beide Abläufe sind im Speicher reproduziert. Die abgefangenen Snapshotfehler schließen diese Lücke nicht; Statusprotokollierung darf den Rückweg nicht verhindern.

**[major] [src/aido/updater/service.py:254](C:/rv/final-overall/src/aido/updater/service.py:254) - Fehlgeschlagener Auftrag lässt wirksames `pending` ohne Wartungssperre zurück**

Beim Rollback wird `pending` an Zeile 294 gespeichert, anschließend kann `progress()` scheitern. Der äußere Handler hebt dann ausschließlich die Wartungssperre auf; er storniert den Wechsel nicht. Reproduziert: Auftrag fehlgeschlagen, `pending` vorhanden, `_busy=False`, `maintenance=None`.

Der Nutzer kann weiterarbeiten; beim nächsten Launcher-Start wird trotzdem der vermeintlich fehlgeschlagene Rollback ausgeführt. Bei Schema-Rückkehr kann dies zwischenzeitlich entstandene Aufgaben und Ergebnisse durch die historische Sicherung ersetzen. Der Updatepfad besitzt dieselbe Gefahr, wenn `cancel_switch()` ebenfalls nicht schreiben kann. Ohne dauerhaft bestätigte Stornierung darf die Sperre nicht aufgehoben werden.

**[major] [src/aido/engine/planning.py:53](C:/rv/final-overall/src/aido/engine/planning.py:53) - Planstart und Updater-Wartung sind weiterhin nicht atomar**

`start()` prüft Maintenance vor Routing, Katalog-/Quotenprüfung und Plananlage. Diese Arbeiten teilen keine Sperre mit `UpdateService._reserve()`. Ein bereits eingetretener Planstart kann deshalb erst nach der letzten `_work_in_flight()`-Prüfung seinen Datensatz und Thread anlegen.

Mit den tatsächlichen Methoden im Speicher reproduziert: Vorbereitung → `pending` → Neustartanforderung → Plananlage → Planstart. Die daemonisierten Planungsthreads werden beim Serverende nicht geordnet abgeschlossen. Die zusätzliche Abschlussprüfung verkleinert das Rennfenster lediglich; Planaufnahme und Wartungsreservierung müssen gemeinsam synchronisiert werden.

**[major] [src/aido/engine/scheduler.py:1727](C:/rv/final-overall/src/aido/engine/scheduler.py:1727) - Altaufgaben im Zustand `integrating` umgehen das neue Coverage-Gate**

Konkreter Upgradefall: Unter Schema 4 wurde eine große Datei mit gekürztem Kontext freigegeben; nach dem Übergang auf `integrating`, aber vor dem Git-Fast-Forward, stürzt AIDO ab. Nach Migration auf Schema 5 führt der Scheduler direkt `_integrate_step()` aus. Diese Methode prüft weder das Gate noch die Coverage erneut und integriert den alten Commit.

Der Ablauf wurde mit einem Repository-Double ohne jeden Reviewzugriff reproduziert. `_current_reviews()` wiederholt Alt-Reviews nur im Zustand `reviewing`; die Migration korrigiert den Zwischenzustand nicht. Vor dem erstmaligen Fast-Forward muss auch dieser Wiederanlaufpfad die aktuellen Freigabebedingungen erfüllen.

**[major] [src/aido/engine/learning.py:107](C:/rv/final-overall/src/aido/engine/learning.py:107) - Manuell festgelegte Modelle verfälschen weiterhin die automatische Lernregel**

Der R5/R6-Fix schließt `manual` aus, akzeptiert aber `mixed`. Damit gelten Aufgaben mit **manuell festgelegtem Modell und automatischem Effort** weiterhin als Evidenz für die vollständige Modellautomatik.

Reproduziert: Sechs `simple/normal`-Erfolge mit festem **Opus/automatischem Effort** laufen als `opus/low`, tatsächliche Stufe 3. `evaluate()` behauptet Erfolge auf Stufe 2 und erzeugt Offset −1. Die anschließende vollständige Automatik wechselt dadurch von **Sonnet/medium zu Haiku/medium**. Für diese schwächere Modellwahl existiert keine passende Erfolgsevidenz. Manuelle Modellbindung und tatsächliches Auswahlregime müssen bei der Lernzuordnung erhalten bleiben.

**[major] [src/aido/updater/launcher.py:360](C:/rv/final-overall/src/aido/updater/launcher.py:360) - GUI-Updates aktivieren Sicherheitskorrekturen des Launchers nicht**

`install_launcher_from()` ersetzt zwar die Datei, der laufende Supervisor führt nach Exit-Code 75 aber weiterhin `self.switch()` aus seinem alten Speicherabbild aus. Das gilt auch bei weiteren GUI-Updates.

Eine ältere Installation kann somit neue Serverversionen betreiben und dennoch dauerhaft den früheren Launcher ohne die korrigierte Switch-Transaktion oder Sicherungszuordnung verwenden. Erst ein tatsächlicher Launcher-Neustart aktiviert die Korrekturen. Die Behauptung in `install.py`, ein Launcher-Fix erreiche bestehende Installationen mit dem ersten Update, trifft auf die laufende Schutzlogik nicht zu. Der Updateablauf muss den Supervisor kontrolliert erneuern.

**[major] [src/aido/updater/launcher.py:262](C:/rv/final-overall/src/aido/updater/launcher.py:262) - Schema-Rollback prüft eine andere Adresse als der gestartete Server**

Die Health-Adresse stammt aus dem historischen Backup; `start()` übernimmt dagegen weiterhin `AIDO_HOST` und `AIDO_PORT` aus der Launcher-Umgebung. Diese überschreiben die restaurierte Konfiguration.

Reproduziert: Backup-Port 8000, inzwischen gesetztes `AIDO_PORT=8001` → restaurierter Server startet auf 8001, Healthprüfung erfolgt auf 8000. Ein funktionierender Schema-Rollback wird deshalb nach Ablauf des Timeouts verworfen. Der Server kann währenddessen bereits Änderungen annehmen, die der anschließende Restore wieder verliert. Startkonfiguration und Healthprüfung müssen dieselbe effektive Adresse verwenden.

**[minor] [src/aido/engine/routing.py:416](C:/rv/final-overall/src/aido/engine/routing.py:416) - Wiederverwendeter Effort überlebt das Entfernen einer Aufgaben-Ausnahme**

Die Wiederverwendung prüft CLI-Unterstützung und Floor, aber nicht die automatische Effort-Obergrenze. Reproduziert über `RoutingService.worker()`: Projektlimit `medium`, erste Umsetzung mit ausdrücklicher Aufgaben-Ausnahme `high`; anschließend Ausnahme über die Aufgaben-API entfernen. Die Korrektur übernimmt trotzdem `high` und bezeichnet die Auswahl weiterhin als `task`. Nach Entfernen der Ausnahme muss die aktuelle automatische Grenze wieder gelten.