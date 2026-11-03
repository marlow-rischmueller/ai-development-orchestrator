# WSB13–WSB16: Korrekturzyklus nach WSB10-EXT, Ausführungstreiber, Kampagnen (03.11.2026, Nacht)

Branch `feat/windows-sandbox-pilot-20261030` (lokal, nicht gepusht). Keine Sandbox-Starts,
keine Modellaufrufe, keine gespeicherte Worker-Antwort gelesen oder ausgeführt, kein Zugriff
auf RTX-PC/DevShare. `main` = `fa22d4b` unverändert.

## Reviews und Befunde

| Runde | Art | Ziel-SHA | Ergebnis | Behandlung |
|---|---|---|---|---|
| WSB10-EXT | extern (ChatGPT), Bericht `C:\Users\Darts\Projects\AIDO-Reviews\WSB10-EXT_20261102\REVIEW_RESULT_WSB10-EXT.md` | `4455537` (Code `3c13416`) | CHANGES_REQUESTED: WSB13-1…4 medium, -5 low, -6 info; `CONTEXT_COMPLETE: false` (WSB1–WSB7-Akten fehlen; keine unabhängigen Windows-/SMB-/Symlink-/Blockier-Nachweise) | `3722f5a` |
| WSB13-CODEX | Codex, read-only, Worktree `aw13c` | `3722f5a` | CHANGES_REQUESTED: WSB14-1/2/3 medium, -4/5/6 low, -7 info; WSB13-1/4/6 FIXED, -2/3/5 PARTIALLY | `3f0ee5e` |
| WSB14-CODEX | Codex, read-only, Worktree `aw14c` | `0b4ced5` | CHANGES_REQUESTED: WSB14-2…7 FIXED, -1 PARTIALLY; neu WSB15-1…4 medium (Inspector-Fenster, Neustart-Sperre, Infrastruktur als Fehlschlag, verlorene Stoppnachweise), -5…8 low; Treiber „not ready“ | `02038e6` |
| WSB15-CODEX | Codex, read-only, nur WSB15-Korrekturen | `02038e6` | CHANGES_REQUESTED: WSB15-1…8 FIXED; neu WSB16-1 medium (Oplock-Probe falsch-positiv) + `git diff --check` | `d048898` (nicht erneut von Codex geprüft) |
| SUB | **Claude-Subagent** (Sonnet), kein Codex/extern | `02038e6..d048898` | SUB-1 medium (Doppelzählung in `summary`), SUB-2…5 low; WSB16-1 für `completed` geschlossen | `8b4b5b4` (SUB-5 dokumentiert) |

Codex-Berichte liegen wörtlich in diesem Ordner. Alle Codex-Runden sind **interne
Codex-Prüfungen**, kein externes Review und keine Freigabe zur Ausführung echter Antworten.

## Was umgesetzt ist (Kern)

- **WSB13-1:** kein pfadbasierter Ergebnisleser mehr; `read_result` nur nach bestandenem
  `final_audit` desselben gehaltenen Ordnerobjekts.
- **WSB13-2:** `Inspector`-Thread für alle Aufrufe auf die Ausgabe ab dem Start; Überwachung
  wartet je Aufruf ≤ `inspect_timeout` (30 s), stoppt dann über `wsb.exe` und meldet
  `io_stalled`; Frist vor Fertig-Markierung; auch unterbrochene Wartezeiten gelten als hängend.
  **Offen:** blockierter nativer Aufruf wird verlassen, nicht abgebrochen; reale
  Blockierbarkeit ungemessen (Oplock-Probe vorbereitet). Kein „harter Timeout“ behauptet.
- **WSB13-3/WSB14-2/3:** `client_ended`, `client_state`, `cleanup_complete`; `stop_failed` vor
  jeder weitergereichten Unterbrechung; `completed` erst nach Aufräumen, Audit und gültigem
  Ergebnis (Zwischenstatus `incomplete`).
- **WSB13-4:** Hardlinks beim Staging abgelehnt; Antworten nur als Text importiert.
- **WSB13-5/WSB14-5:** Rekorder mit Zugriffsmasken, Beginnzeitpunkten, `ReadFile`,
  `VERIFIED`-Marke; Mutations- und synthetische Grenzkontrollen.
- **Treiber** `aidobench/wsbdriver.py` + CLI `aidobench answers plan|run|calibrate|reference-manifest|export`.
- **Kampagnen:** `worker-v2` mit Profil W und eingefrorener Fassung je Fall; W2-M5 getrennt.

## Gegenproben (neue Tests scheitern am jeweiligen Vorstand)

- `3c13416`: 12 von 18 WSB13-Tests scheitern (6 prüfen vorhandenen Schutz/Rekorder).
- `3722f5a`: 6 von 8 WSB14-Tests scheitern (2 Kontroll-/Rekordertests).
- `0b4ced5`: 13 von 13 WSB15-Tests scheitern.
- WSB16-1/SUB-Korrekturen: neue Tests, keine eigene Gegenprobe am Vorstand dokumentiert.

## Tests (Windows 11, `.venv` Python 3.13.16, Bash)

- Suite A `3722f5a`: 1222 passed / 33 skipped / 214 deselected (12:06 min).
- Suite A `0b4ced5`: 1268 passed / 33 skipped / 214 deselected (12:48 min).
- Suite A `02038e6`: abgebrochen (überholt durch den Endstand).
- Suite A `8b4b5b4` (Code-Endstand): 1288 passed / 33 skipped / 214 deselected (12:16 min).
- WSB-/Treiber-/Kampagnendateien auf `8b4b5b4`: 470 passed / 3 skipped.
- Ruff, Format (`src tests`), `git diff --check`: sauber. Suite B nicht ausgeführt (keine
  `loopback`/`git_transport`-Tests berührt).
