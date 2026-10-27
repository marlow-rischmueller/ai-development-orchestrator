VERDICT: CHANGES_REQUESTED

| Punkt | Status | Evidenz |
|---|---|---|
| Befund 1 | **FIXED** | `launcher.py:585` nimmt die Sperre vor `_record_code()` und allen weiteren Schreibzugriffen. Ein konkurrierender neuer Launcher schreibt nichts. Bei der Übergabe (`:657`) kann ein dritter Launcher gewinnen; die geprüften Abläufe bleiben serialisiert und erhalten Versionsstand und Sicherungsliste. Alte Launcher bleiben die dokumentierte Kompatibilitätsgrenze. |
| Befund 2 | **PARTIALLY** | Der Zeilenparser ist entfernt; zwei erfolglose Probes brechen vor Sicherung und Restore ab (`:447–454`). Schlägt jedoch das Entfernen von `pending` fehl, startet die aktuelle Version mit weiterhin vorgemerktem Restore, siehe neuen Befund. |
| Befund 3 | **FIXED** | `docs/UPDATER.md:119–127` nennt Voraussetzungen auf beiden Seiten, tokenlose Starts und die Grenze alter Launcher. |
| Item 1 | **FIXED** | Für tokenisierte Starts mit sperrkundigen Launchern bleibt der Token nach dem Entzug zurückgezogen. Konkurrierende Wiederanläufe wurden während Überlebendenprüfung und Restore abgewiesen; ein fehlgeschlagener Entzug endet weiterhin mit Exit 3 ohne Restore oder Start. |
| NEU-4 | **FIXED** | Die Zielversion bestimmt die Adresse mit ihrem Konfigurationsloader; YAML und Umgebungsüberschreibungen bleiben maßgeblich. Probe-Fehler führen zu keiner geratenen Adresse mehr. |

**[major] [src/aido/updater/launcher.py:324](C:/rv/closeout/src/aido/updater/launcher.py:324) – Fehlgeschlagener Probe-Abbruch lässt einen späteren Daten-Restore vorgemerkt**

Die neue Probe-Abbruchstrecke ignoriert Schreibfehler beim Entfernen von `pending` (`:331–332`). Anschließend startet `_run()` die aktuelle Version regulär (`:640–645`).

Reproduktion mit Originalmethoden und simulierten Datei-/Prozesszugriffen:

1. `current=v2`, bestätigte Rückkehr auf v1 mit `restore_backup`; beide Adress-Probes scheitern.
2. Genau der Schreibzugriff zum Entfernen von `pending` wirft `PermissionError`. Weitere Schreibzugriffe funktionieren wieder.
3. v2 startet mit gültigem Token. `launch()` schreibt dabei den weiterhin vorhandenen `pending`-Restore erneut zurück. Der Status bleibt `switching`, ohne Fehlergrund; ein `install.json.switching`-Eintrag fehlt.
4. Der neu gestartete Server hat deshalb weder Maintenance noch einen entsprechenden Blocker und kann neue Arbeit annehmen.
5. Beim nächsten Start gelingt die Probe. Der vorgemerkte Restore wird ausgeführt und setzt auch inzwischen angenommene Änderungen auf den alten Sicherungsstand zurück.

Im Speicher ergab der erste Lauf Exit **0**, gestartete Version **v2** und weiterhin `pending.to=v1`; der nächste Lauf stellte die alten Daten wieder her. Der neue Abbruchpfad übernimmt damit die unsichere Fehlerbehandlung des bisherigen Sicherungsabbruchs.

Kann `pending` nicht dauerhaft entfernt werden, muss der Launcher vor einem regulären Serverstart abbrechen, beispielsweise mit `RecoveryError`/Exit 3.

Prüfumfang: lokal unter Python 3.13.16 wurden der angegebene Diff, gezielte In-Memory-Abläufe einschließlich Sperrübergabe mit altem/neuem Eltern- und drittem Launcher, Probe-/Schreibfehler, YAML/Umgebung und Token-Entzug sowie echte Windows-Sperren über lesende Handles zwischen zwei Python-Prozessen geprüft; keine Dateien geändert, kein Netzwerk, keine Agenten und keine vollständigen Dateisystem- oder realen Servertests.