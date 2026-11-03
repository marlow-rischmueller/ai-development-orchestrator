# WSB13/14 – vorbereitete Windows-Gegenproben (NICHT ausgeführt, Freigabe nötig)

Stand 03.11.2026, nachts. Alles hier ist vorbereitet, aber **nicht gestartet**. Jeder Schritt
braucht die ausdrückliche Nutzerfreigabe; Reihenfolge einhalten, nach jedem Schritt nur
weiter, wenn `stopped=true`, `client_ended=true`, `cleanup_complete=true` und `wsb list` leer.

Voraussetzungen: alle AIDO-Instanzen beendet, keine andere Sandbox, Arbeitsbaum auf dem
geprüften Commit (Kopf des Branches `feat/windows-sandbox-pilot-20261030`, SHA im Handoff),
`%LOCALAPPDATA%\AIDO-WSB-Pilot` als Pilot-Wurzel. Abbruchplan: Strg+C im Terminal; danach
`wsb list` prüfen; bei sichtbarer Sandbox `wsb stop --id <id>` – nie andere Prozesse beenden.

| # | Schritt | Starts | Befehl (PowerShell, Repo-Wurzel) | Erwartung |
|---|---|---|---|---|
| 0 | Bestandsprüfung | 0 | `.venv\Scripts\python.exe -m aido.sandbox.wsb_pilot check --root $env:LOCALAPPDATA\AIDO-WSB-Pilot` | Werkzeug-Digest = Manifest, `wsb list` leer |
| 1 | Regression der Standardfälle auf neuem Code | 8 | `… wsb_pilot run --root … ` (Standardauswahl) | alle `as_expected`, neue Felder `client_ended`/`cleanup_complete` je Lauf `true` |
| 2 | Strg+C-Fall | 1 | wie WSB10-Plan (`wsb_cancel_live.py`), Strg+C während des Laufs | `on_result` zeigt `cancelled`, nie `completed`; `cleanup_complete=true` |
| 3 | **Oplock-Probe (WSB13-2)** | 1 | `… wsb_pilot run --root … --cases oplock-probe` | `oplock_probe_safe`: entweder `completed` (Host nicht blockiert) oder `io_stalled` mit verifiziertem Stopp; **kein Hängen**. Bei `io_stalled` endet der Pilot danach (gewollt); Prozess beenden und prüfen, ob er sich beendet (Hinweis auf weiter blockierten Thread) |
| 4 | Referenz-Probelauf des Treibers | 4 | s. unten | beide Referenzantworten `passed`, `plausible=true`, je 2 Sandbox-Läufe, Journal vollständig |

Schritt 4 (vertrauenswürdiger Code, prüft die ganze Kette inkl. Werkzeugkette im Gast):

```powershell
cd benchmarks\ollama
$d = "C:\Users\Darts\Projects\AIDO-Reviews\DRYRUN_20261103"   # vorbereitet, enthält Antworten + Manifest
# Manifest ergänzen: "approval": {"by": "<Name>", "date": "<Datum>", "scope": "Referenz-Probelauf, 2 Antworten"}
# und "expected_hidden_total": {"W-E1-slugify": 11, "W2-E1-config-env": 18}
..\..\.venv\Scripts\python.exe -m aidobench answers plan --manifest $d\manifest-reference.json --answers $d\answers
..\..\.venv\Scripts\python.exe -m aidobench answers run --manifest $d\manifest-reference.json --answers $d\answers `
  --root $env:LOCALAPPDATA\AIDO-WSB-Pilot --journal $d\journal.jsonl --execute
```

Nicht abgedeckt (bleibt offen, s. WSB10-EXT §8): echte SMB-Gegenprobe, erfolgreiche
Symlink/Junction-Anlage im Gast unter anderen Rechten, isolierte Hardlink-/ADS-Einzelfälle,
Unicode-Namen aus dem Gast. Diese sind für den ersten Coding-Workflow nicht erforderlich,
solange die Sandbox nur synthetische/benchmark-Projekte mit den drei auditierten Freigaben
nutzt; sie bleiben vor einer breiteren Freigabe nötig.
