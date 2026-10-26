VERDICT: CHANGES_REQUESTED

| Finding | FIXED/PARTIALLY/NOT FIXED | Evidenz |
|---|---|---|
| 1. Überlebendes Kind | PARTIALLY | [launcher.py:413](/C:/rv/final-recheck/src/aido/updater/launcher.py:413): Sind Lock und Port zunächst frei, erfolgt sofort die Freigabe. Keine Karenzzeit für ein noch importierendes Kind; Restore und dessen späterer Datenbankstart können überlappen. |
| 2. Schreibfehler verhindern Recovery | PARTIALLY | Status- und genannte Transaktionswrites werden abgefangen; das verbleibende `switching` verursacht jedoch NEU-1. |
| 3. `pending` ohne Maintenance | FIXED | [service.py:109](/C:/rv/final-recheck/src/aido/updater/service.py:109): `_abort()` behält Maintenance bei fehlgeschlagener Stornierung; beide Fehlerpfade verwenden es. |
| 4. Atomarer Arbeitsstart | PARTIALLY | `start_run()`, `PlanningService.start()` und `_reserve()` verwenden dieselbe Sperre. `resume_due()` bleibt ungeschützt: NEU-2. |
| 5. Gate bei `integrating` | FIXED | [scheduler.py:1747](/C:/rv/final-recheck/src/aido/engine/scheduler.py:1747): Gate wird vor dem ersten Fast-forward erneut geprüft. |
| 6. Lernen aus festen Modellen | FIXED | `learning.evaluate()` berücksichtigt ausschließlich `selection == "auto"`; zugehöriger Test besteht. |
| 7. Launcher-Erneuerung | PARTIALLY | [launcher.py:465](/C:/rv/final-recheck/src/aido/updater/launcher.py:465) delegiert. Ein bereits laufender Launcher aus `177c02f` besitzt diese Logik jedoch nicht und führt auch weitere GUI-Wechsel selbst aus; schreibfrei bestätigt. |
| 8. Effektive Health-Adresse | PARTIALLY | Vorhandene Umgebungsvariablen gewinnen. Nach Entfernen eines früheren Overrides können historische Backup-Adressen weiterhin falsch sein: NEU-3. |
| 9. Wiederverwendeter Effort | FIXED | `routing.decide()` verwirft Wiederverwendung oberhalb des aktuellen Limits beziehungsweise nach entfernter Task-Ausnahme; Regressionstest besteht. |

- **NEU-1 · major: Datenverlust durch wiederholten Restore.** [launcher.py:394](/C:/rv/final-recheck/src/aido/updater/launcher.py:394): Restore gelingt, Schreiben von `install.json` scheitert temporär. Der alte Server startet und nimmt neue Arbeit an. Beim nächsten Start löst das verbliebene `switching` denselben Restore erneut aus und löscht diese neuen Daten. Schreibfrei reproduziert. Schreibarbeit erst nach dauerhaft abgeschlossenem Recovery zulassen.

- **NEU-2 · major: Wartender Plan startet während des Wechsels.** [planning.py:135](/C:/rv/final-recheck/src/aido/engine/planning.py:135): `resume_due()` passiert den Maintenance-Check, pausiert etwa bei der Kontingentprüfung; inzwischen reserviert der Updater und passiert seinen letzten Arbeitscheck. Danach startet der Plan ohne `work_lock` während Maintenance und wird vom Neustart unterbrochen. Schreibfrei reproduziert. Auch Wiederaufnahmen müssen atomar zugelassen werden.

- **NEU-3 · major: Entferntes Port-Override verhindert Schema-Rollback.** [launcher.py:334](/C:/rv/final-recheck/src/aido/updater/launcher.py:334): Beim Update gilt `AIDO_PORT=8001`, die gesicherte YAML enthält 8000. Nach Entfernen des Overrides startet der bestätigte Rollback korrekt auf 8000; der Health-Check verwendet trotzdem Backup-Port 8001 und macht den Rollback rückgängig. Schreibfrei reproduziert. Maßgeblich muss die restaurierte Konfiguration mit der aktuellen Umgebung sein.