VERDICT: CHANGES_REQUESTED

| Befund | Status | Evidenz und Bewertung |
|---|---|---|
| **1: Arbeitsannahme vor dauerhafter Wechselbestätigung** | **PARTIALLY** | [`service.py:80`](C:/rv/closeout/src/aido/updater/service.py:80) setzt die Sperre vor dem Schedulerstart. Run-Starts, Schritte, Planerstarts und Planwiederaufnahmen werden blockiert; nach Bestätigung fällt die Sperre selbstständig. Schreibende GUI-Aktionen bleiben jedoch möglich und ihre Ergebnisse können bei Recovery verloren gehen; siehe major-Befund. |
| **2: Lesefehler bei Stornierung hebt Wartungssperre auf** | **FIXED** | [`install.py:229`](C:/rv/closeout/src/aido/updater/install.py:229) liest strikt. Vorübergehende Fehler werden wiederholt; anhaltende Lesefehler erreichen [`_abort()`](C:/rv/closeout/src/aido/updater/service.py:158), das die Sperre behält. In der Fehlermatrix blieben die ursprünglichen Metadaten erhalten; kein Stub wurde gespeichert. Auch `prepare`, `request_switch` und `bootstrap` verwenden für ihre Metadatenänderungen `data_for_update()`. |
| **3: Widersprüchliche Abschlussdokumentation** | **PARTIALLY** | README, Checkpoint und Handoff sind konsolidiert; Umgebung B und die dokumentierte Suite mit **655 passed, 28 skipped** sind eingeordnet. Der angekündigte Reviewplatzhalter behauptet kein Ergebnis. Eine falsche Startzusage in [`UPDATER.md:137`](C:/rv/closeout/docs/UPDATER.md:137) bleibt jedoch bestehen. |
| **C3-Befund 1: Nicht schreibbare Abschlussbestätigung; unbestätigter Server arbeitet weiter** | **PARTIALLY** | [`launcher.py:558`](C:/rv/closeout/src/aido/updater/launcher.py:558) wiederholt die Bestätigung und stoppt den Zielprozess bei endgültigem Fehler. Die neue Sperre verhindert inzwischen automatische Run-/Planarbeit. Der vollständige Schutz zwischenzeitlich angenommener Änderungen fehlt weiterhin. |

In den geprüften Startfällen und Konkurrenzabläufen fand ich keine neue unnötige Startsperre und kein fehlerhaftes Überschreiben der Sperre durch Bestätigungs-Thread, `_reserve()` oder `_release()`. Normaler Start und Entwicklungsbetrieb ohne Installation bleiben frei; nach erfolgreicher Bestätigung können wartende Runs und Pläne weiterlaufen. Nach Rückkehr oder bei weiterhin unlesbaren Metadaten bleibt die Bestätigungssperre erwartungsgemäß bestehen.

**[major] src/aido/updater/service.py:90 – Bestätigungssperre schützt weiterhin nicht alle rücksetzbaren Nutzereingaben**

Die gesetzte Wartungssperre verhindert beispielsweise weder das Anlegen von Aufgaben ([`engine_api.py:615`](C:/rv/closeout/src/aido/web/engine_api.py:615)) noch das Ändern von Projektregeln ([`engine_api.py:579`](C:/rv/closeout/src/aido/web/engine_api.py:579)) oder die Übernahme fertiger Pläne ([`planning.py:295`](C:/rv/closeout/src/aido/engine/planning.py:295)).

Reproduziertes Szenario mit Originalmethoden und SQLite im Speicher: Der Zielserver startet mit aktiver `UNCONFIRMED`-Sperre. Während der ersten fehlschlagenden Abschlussbestätigung nehmen die Routerfunktionen eine neue Aufgabe und geänderte Projektregeln erfolgreich an. Nach drei `PermissionError` stoppt `Launcher.switch()` den Zielprozess korrekt. Die anschließende ursprüngliche `_rollback()`-Logik restauriert die Sicherung; Aufgabe und Regeländerung verschwinden. Auch die Übernahme eines fertigen Plans wurde unter der Sperre akzeptiert.

Damit bleibt ein Teil von G1/C3 offen; dies ist keine neu eingeführte Regression. Ebenso reicht die bei einem unsicheren Abbruch behaltene Wartungssperre für solche Eingaben allein nicht aus. Bis zur sicheren Bestätigung beziehungsweise Stornierung müssen auch diese Änderungen an rücksetzbaren Daten geschützt werden.

**[minor] docs/UPDATER.md:137 – Startzusage bei unlesbaren Metadaten bleibt falsch**

Der Absatz verspricht bei nicht lesbarer oder schreibbarer `install.json` einen Start, sofern keine Transaktion offen ist. Bei dauerhaftem Lesefehler bricht jedoch bereits `install_strict()` auch einen gewöhnlichen Start ohne offene Transaktion ab; `run()` liefert Exit 3. Dieser sichere Abbruch wurde im Speicher bestätigt. Die Startzusage muss auf fehlgeschlagene Schreibzugriffe bei zuvor verlässlich gelesenem, sicherem Zustand begrenzt werden.

**Eignung für spätere Integration in main:** Es bleibt ein **major-Befund zum Verlust erfolgreich angenommener Nutzereingaben** offen; einen critical-Befund habe ich nicht festgestellt. Die Korrekturen schließen die automatische Arbeitsannahme und den ursprünglichen Stornierungslesefehler wirksam, reichen für eine Freigabe aber noch nicht aus. Commit `236220e` ist deshalb aus Review-Sicht derzeit nicht für eine spätere Integration in `main` geeignet.

Prüfumfang: Korrekturdiff, betroffene Originalpfade, Tests und Dokumentation gelesen sowie unter Python 3.13.16 gezielte In-Memory-Matrizen, Konkurrenzabläufe und Datenverlustreproduktionen ausgeführt; keine Dateiänderungen, kein Netzwerk, keine Agenten, keine vollständige Testsuite und keine eigenen Live-Serverläufe.