VERDICT: CHANGES_REQUESTED

| Item | Status | Evidenz |
|---|---|---|
| 1 | PARTIALLY | [launcher.py:439](C:/rv/final-recheck2/src/aido/updater/launcher.py:439): 10 s Karenz, anschließend Lock-/Portprüfung und gegebenenfalls Exit 2. Später importierende Kinder bleiben ein Restrisiko. |
| 2 / NEU-1 | FIXED | [launcher.py:422](C:/rv/final-recheck2/src/aido/updater/launcher.py:422): Fehlgeschlagene Protokollierung führt zu Exit 3 ohne Serverstart; schreibfrei bestätigt. |
| 4 / NEU-2 | FIXED | [planning.py:156](C:/rv/final-recheck2/src/aido/engine/planning.py:156): Claim und Maintenance-Prüfung unter `work_lock`; konkurrierende Reservierung schreibfrei geprüft. |
| 7 | FIXED | Launcher-Hash, Statusvergleich und GUI-Neustarthinweis vorhanden; Hashvergleich schreibfrei geprüft. |
| 8 / NEU-3 | PARTIALLY | [launcher.py:67](C:/rv/final-recheck2/src/aido/updater/launcher.py:67): Restaurierte Konfiguration wird berücksichtigt, aber abweichend vom regulären YAML-Lader interpretiert. |
| Watchdog | FIXED | [conftest.py:33](C:/rv/final-recheck2/tests/conftest.py:33): Standarddateiname enthält Prozess-ID. |

**NEU-4 · Major: Gültige YAML verhindert Schema-Rollback.** [launcher.py:73](C:/rv/final-recheck2/src/aido/updater/launcher.py:73) erkennt beispielsweise `port : 8001` oder `"port": 8001` nicht und verwendet 8000. Szenario ohne Umgebungsoverride: Der bestätigte Schema-Rollback restauriert diese Konfiguration, die alte Version startet korrekt auf 8001; der Health-Check prüft 8000 und macht den erfolgreichen Rollback wieder rückgängig. Unter Python 3.13.16 vollständig schreibfrei reproduziert. Die Health-Adresse muss dieselbe YAML-Semantik wie `load_config()` verwenden.