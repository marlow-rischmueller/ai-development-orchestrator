VERDICT: CHANGES_REQUESTED

| Punkt | Status | Evidenz |
|---|---|---|
| C2-Befund: Restore bleibt nach fehlgeschlagenem Abbruch vorgemerkt | **FIXED** | `launcher.py:324–334`: Scheitert das Entfernen von `pending.restore_backup`, folgt `RecoveryError`/Exit 3 ohne Restore oder Serverstart. Für Probe- und Sicherungsfehler mit einmaligen sowie dauerhaften Schreibfehlern reproduziert. |
| „switch not recorded“ bei Datenrücksetzung | **FIXED** | `launcher.py:500–509`: Fehlgeschlagene Transaktionsaufzeichnung endet ebenfalls mit Exit 3 ohne Serverstart. |
| Einfaches Update ohne Datenrücksetzung | **Kein Rückschritt festgestellt** | Bei fehlgeschlagener Sicherung oder Transaktionsaufzeichnung startet weiterhin die aktuelle Version; es bleibt kein `switching` zurück. |
| Bereits behobene Punkte, soweit berührt | **Kein Rückschritt festgestellt** | Auch beim Wiederanlauf über Exit 75 greifen die neuen Abbrüche; die Launchersperre wird freigegeben. Token-Entzug und Recovery-Abbruch bleiben wirksam. |
| Weitere gefährliche Startpfade | **OFFEN** | Zwei unten beschriebene major-Befunde; beide bestehen bereits im Ausgangsstand und wurden durch die Korrektur nicht eingeführt. |

**[major] src/aido/updater/launcher.py:532 – Fehlgeschlagene Abschlussaufzeichnung lässt den Zielserver mit vorgemerktem Restore weiterlaufen**

Szenario: Ein normales Update wechselt von v2 auf v3. Sicherung, Transaktionsaufzeichnung, Serverstart und Healthcheck gelingen. Genau der anschließende Schreibzugriff, der `switching` entfernen und v3 als `current` bestätigen soll, wirft `PermissionError`.

Die Ausnahme verlässt `run()`. Der bereits gestartete Zielprozess wird weder beendet noch sein Token entzogen; auf dem Datenträger bleibt `switching` samt Sicherung bestehen. Der neue Server hat keine Maintenance-Sperre. Der Blocker in `updater/service.py:97` verhindert lediglich weitere Updates und Rollbacks, während die Arbeitsaufnahme weiterhin möglich ist.

In der In-Memory-Reproduktion blieb v3 mit gültigem Token aktiv. Nach zusätzlich angenommener Arbeit, anschließendem Serverende und erneutem Launcherstart stellte die Recovery die Sicherung vor dem Update wieder her und entfernte diese Arbeit. Derselbe Ablauf gelingt bei einem bestätigten Datenrollback.

Ein fehlgeschlagener Abschluss muss verhindern, dass der unbestätigte Server weiter Arbeit annimmt, solange dessen spätere Rücksetzung vorgemerkt bleibt.

**[major] src/aido/updater/launcher.py:623 – Ein vorübergehender Lesefehler umgeht die Prüfung auf vorgemerkte Rücksetzungen**

Szenario: `install.json` enthält entweder einen bestätigten `pending.restore_backup` oder einen unterbrochenen `switching`-Vorgang. Genau das Lesen für die Verzweigung in `_run()` schlägt einmal mit `PermissionError` fehl; spätere Lese- und Schreibzugriffe gelingen.

`read_json()` übersetzt den Fehler in `{}` (`:56–60`). Dadurch überspringt `_run()` beide Transaktionspfade. Der erneute Zugriff bei `:657` findet jedoch `current`, und `launch()` (`:292–303`) schreibt einen gültigen neuen Token unter Beibehaltung der weiterhin vorhandenen Rücksetzung. Anschließend startet die aktuelle Version regulär.

Mit der ursprünglichen `read_json()`-Methode für beide Transaktionsarten reproduziert: erster Lauf Exit **0**, gestartete Version **v2**, Rücksetzung weiterhin vorhanden; beim nächsten Lauf wurden danach angenommene Änderungen zurückgesetzt. Die Entscheidung zum regulären Start muss auf einem erfolgreich gelesenen und auf offene Rücksetzungen geprüften Installationszustand beruhen.

Prüfumfang: lokal unter Python 3.13.16 den Diff `89a1f25..fd45ffb -- src tests`, Originalmethoden mit simulierten Datei-/Prozesszugriffen sowie gezielte In-Memory-Fehler-, Wiederanlauf- und Recovery-Abläufe geprüft; keine Dateien geändert, kein Netzwerk, keine Agenten und keine vollständigen Dateisystem-, Server- oder Testsuite-Läufe.