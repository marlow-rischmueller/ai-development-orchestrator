# Ollama-Integration – Implementierungsstatus (fortlaufend)

**Zuerst lesen bei Wiederaufnahme:** lokaler Auftrag `docs/AIDO_Ollama_Claude_Auftrag_LAN_2026-10-29.md`
(nur lokal, per `.git/info/exclude` von Git ausgeschlossen, enthält LAN-Adresse/Laufwerk),
dann diese Datei, dann `AKTUELLER_STAND.md` und die Kampagnenordner im externen
Ergebnisordner (Pfad steht in der lokalen, nicht versionierten Konfiguration
`%LOCALAPPDATA%\AIDO\ollama-bench\aidobench.local.json`).

Diese Datei enthält bewusst **keine** LAN-Adressen, Netzfreigabepfade, Prompts oder
Modellantworten.

## Kurzstand (29.10.2026, abends)

| Bereich | Stand |
|---|---|
| Produkt: Ollama als Anbieter für Planer/Worker/Reviewer | **implementiert**; alle drei Rollen mit Fake-Server durch Scheduler, Gate und Planung nachgewiesen (`tests/test_ollama_provider.py`, `tests/test_ollama_web.py`) |
| Gate | lokale Reviews beratend; bindend nur mit Projektschalter + exakter `tag@digest` + Review mit den bewerteten Standard-Profiloptionen (Fingerabdruck) + PASS-Nachweis (objektiv + Claude + Codex) auf allen drei Stufen |
| Warten auf Ollama | `RunState.WAITING_PROVIDER`, Backoff 1→15 min, `ollama.max_wait_minutes` (Std. 180, 0 = unbegrenzt), danach „wartet auf Sie“; keine technischen Wiederholungen verbraucht; kein Anbieterwechsel |
| GUI/CLI | Anbieterwahl „Ollama (lokal)“ mit Profilen, Statuskarte (Server, Modelle, GPU laut Server, Eignung), Projektschalter; `aido ollama status`, `aido ollama import-assessments` (unter der Update-Koordination) |
| Benchmark-Harness | Protokoll 2.0 ([BENCHMARK_PROTOCOL.md](BENCHMARK_PROTOCOL.md)): Einmal-Regel (Ledger), A/B disjunkt, GPU-Gate vor jedem Aufruf, adaptive Stufen; blind/handoff/export; `AKTUELLER_STAND.md` |
| Live-Benchmark | Kampagne `live-20261029b` **abgeschlossen** (16:42 UTC, Exit 0): 105 einmalige bewertete Aufrufe; Übersicht [LIVE_BENCHMARK_STATUS.md](LIVE_BENCHMARK_STATUS.md) |
| Unabhängiger Codex-Review | Runden 1–14 jeweils CHANGES_REQUESTED, alle Befunde bearbeitet (Tabelle in `docs/evidence/ollama-impl-20261029/README.md`); ab Runde 9 betrafen sie **nur noch** das Entfernen von Zugangsdaten vor dem Senden (sonst kein Blocker). **Nutzerentscheidung 29.10.2026 (Option b):** der Zugangsdatenschutz gilt als dokumentierte Best-Effort-Sicherung, weitere Runden sind eingestellt (Runde 15 auf `e2f08c0` abgebrochen, kein Bericht). **Keine formale unabhängige Freigabe.** |
| Sandbox | **BLOCKED** (Codex CLI 0.165.0): Worker-Testausführung/-Bewertung offen |

### Bekannte Grenzen (bewusst, dokumentiert)

- Ein beratendes lokales Review, das freigibt, hält die Aufgabe an (`blocked`, Grund im Gate); kein manueller Bestätigungsweg – Reviewer auf Claude/Codex stellen oder Modell nach Nachweis aktivieren.
- Ein nicht erreichbarer Server beim **Planen** lässt den Plan mit Meldung scheitern (kein Warten); erneut planen.
- **Akzeptierte Grenze (Nutzerentscheidung 29.10.2026):** Zugangsdaten werden vor dem Senden entfernt (`[ENTFERNT]`): private Schlüssel, Token-Formate, URL-Passwörter und nach Schlüsseln wie `…PASSWORD`/`…TOKEN`/`…SECRET`/`API_KEY` mit `=`/`:` der Rest der Zeile samt Fortsetzungen – erkennt nach Schlüsselnamen, kein vollständiger Secret-Scanner (z. B. ein Passwort in einer Variablen namens `x` wird nicht erkannt); Fehltreffer verbergen nur einen Zeilenrest, nichts wird verweigert.
- Worker-Kontext W1: im Auftrag genannte Dateien zuerst, dann kleinste Dateien im Budget des Profils; keine Werkzeugschleife (W2).
- GPU-Nachweis nur über `/api/ps`; `nvidia-smi`/`ollama ps` sind vom AIDO-PC nicht abrufbar.
- Ein Benchmark-Läufer je Computer (OS-Sperre); Läufer auf anderen Computern gegen denselben Server werden nicht verhindert.

## Git

| | |
|---|---|
| Entwicklungsbranch | `feat/ollama-integration-20261029` (nur lokal, nicht gepusht) |
| Basis | `prep/ollama-phase2-20261029` @ `8b1fdf5` (enthält Qualitätsphase 1) |
| Letzter Code-Stand | `e2f08c0` |
| main | unverändert, keine Änderung ohne Freigabe |

## Tests (Host Windows 11, Python 3.13.16, keine AIDO-Instanz; A auf dem Host ist kein Sandbox-Nachweis)

| SHA | A (`not loopback and not git_transport`) | B (`loopback or git_transport`) |
|---|---|---|
| `3072c66` | 620 passed, 30 skipped | 213 passed |
| `72b0c03` | 631 passed, 30 skipped | ungültig (lief teilweise während Quelländerungen; 2 Serverstart-Fehler) |
| `7500706` (eigener Worktree) | 637 passed, 30 skipped | 213 passed |
| `606ab85` (eigener Worktree) | 640 passed, 30 skipped | 213 passed |
| `fb5c35f` (eigener Worktree) | 645 passed, 30 skipped | 213 passed |
| `4c91fad` (eigener Worktree) | 648 passed, 30 skipped | 213 passed |
| `8d7ce13` (eigener Worktree) | 649 passed, 30 skipped | 213 passed |
| `2da2b3f` (eigener Worktree) | 650 passed, 30 skipped | 213 passed |
| `5ebe7b7` (eigener Worktree) | 651 passed, 30 skipped | 213 passed |
| `5e11314` (eigener Worktree) | 652 passed, 30 skipped | 213 passed |
| `03c0700` (eigener Worktree) | 653 passed, 30 skipped | 213 passed |
| `e2f08c0` (Code-Endstand, eigener Worktree) | **654 passed, 30 skipped** | **213 passed** |

**Wiederaufnahme:** Code-Stand `e2f08c0`; A/B darauf siehe Tabelle. Keine laufende Review-Runde. Nächste Schritte hängen an Nutzerangaben (unten). Eine spätere neue Review-Runde wäre mit `review-request-15.md` im Worktree `C:\Users\Darts\aorv` (auf `e2f08c0`) möglich.

Ollama-Tests auf `de7056d` (`tests/test_ollama_*.py`): Provider 47 passed/1 skipped (Symlink-Recht fehlt), Kampagne/Benchmark/Web grün. Ruff, Format, `git diff --check` sauber.

## Live-Voraussetzungen und Befunde

| Voraussetzung | Status | Nachweis |
|---|---|---|
| Ollama-API am LAN-Endpunkt | bestätigt | `GET /api/version` → `0.40.12` |
| Modellinventar | alle 13 Tags vorhanden, keine Cloud-Modelle | `/api/tags` + `/api/show`; Digest-Präfixe = gemeldete CLI-IDs |
| Ergebnisablage (Netzfreigabe) | bestätigt | UNC-Freigabe hinter dem Laufwerk, Unterordner `AIDO\OllamaBenchmarks` neu angelegt; Schreiben/Lesen/Hardlink/kein Überschreiben geprüft |
| Prozesssicht auf Freigabe | Einschränkung | Bash-Werkzeugumgebung sieht den UNC-Pfad nicht; aus PowerShell gestartete Prozesse schon |
| AIDO-Sandbox | **BLOCKED** | siehe unten |

**Sandbox (Codex CLI 0.165.0):** `verify_sandbox` → „elevated Windows sandbox requires effective `:root` read access“; `windows.sandbox="unelevated"` → „Restricted read-only access requires the elevated Windows sandbox backend“; `:root`-Lesen + Benutzerprofil gesperrt (nur Experiment mit AIDOs Prüfprogramm) → Proben melden **nicht isoliert** (Lesen außerhalb, 127.0.0.1, DNS, Zugangsdateien). Keine Host-Ausführung, kein Fallback.

**GPU:** nemotron-cascade-2 bei 12k–32k Kontext **HYBRID** → `GPU_NOT_ELIGIBLE`. gemma4:31b, gemma4:12b, gemma4:e4b: `/api/ps` meldet nur 0,3–2 GB bei 6,6–20 GB Modelldatei → **UNVERIFIABLE** (gemma4:26b-a4b dagegen plausibel, `GPU_FULL`). Alle übrigen 9 Modelle `GPU_FULL` in A (16k) und B (32k).

## Live-Lauf `live-20261029b` (abgeschlossen)

- Eingefrorene Harness `b1a6e1b` (Worktree `C:\Users\Darts\aobw`), Start 15:30:23 UTC, Ende 16:42:28 UTC, Exit 0.
- **105 bewertete Aufrufe** (je Modell/Aufgabe höchstens einmal): 83 objektiv bewertet + 4 abgeschnitten (zählen als nicht bestanden) = 87, davon **36 vorläufig bestanden, 51 vorläufig nicht bestanden**; 18 Worker-Antworten warten auf die Sandbox; 0 Infrastrukturfehler.
- 4 Modelle ohne Aufruf (1× Hybrid, 3× nicht verifizierbar) – **nicht getestet**, nicht „ungeeignet“.
- Audit gegen die Review-Befunde zur alten Harness (#4/#9/#10): **alle 105 Fälle** mit genau dem erwarteten Digest allein auf der GPU, Kontext = Profil, `size_vram == size`; **keine** Stufe ohne vollständig bewertete Vorstufe.
- Blinde Bewertungspakete (105), Review-Starttexte `REVIEW_START_CLAUDE.md`/`REVIEW_START_CODEX.md` und `assessments-provisional.json` liegen im Kampagnenordner; Bewertungen durch Claude/Codex **noch nicht** erfolgt.
- `AKTUELLER_STAND.md` (Wurzel und Kampagnenordner) zuletzt nach Kampagnenende aktualisiert; die 10-Minuten-Aktualisierung hat sich mit dem Kampagnenende beendet.
- Vorgänger `live-20261029`: vor dem ersten Aufruf abgebrochen (keine Ledger-Einträge). Korrektur: der erste Ladevorgang lief ~4–5 min, nicht „> 20 min“ (Commit `b1a6e1b`, `ABANDONED.md`; Korrekturdatei daneben).

## Offene Nutzerangaben

1. **GPU-Bestätigung gemma4** (gemma4:31b, gemma4:12b, gemma4:e4b): am Ollama-PC je Modell nach dem Laden `ollama ps` (PROCESSOR) und `nvidia-smi`, ggf. Serverlog „offloaded N/N layers to GPU“; bei vollständiger GPU-Auslagerung Digest + Kontextgrößen als `gpu_attestations` in die lokale Konfiguration, dann neue Kampagne (Ledger verhindert Doppelmessungen).
2. **Sandbox**: Entscheidung, wie nachweisbare Isolation für Worker-Tests hergestellt wird (z. B. andere Codex-Version; jede Variante braucht erneut `verify_sandbox`).
3. **Hybridmessung nemotron** nur auf ausdrückliche Freigabe und getrennt ausgewiesen.
4. Blinde Bewertungen in neuen Claude-/Codex-Sitzungen (Starttexte im Kampagnenordner).

## Nächster ausführbarer Schritt

1. Ergebnis Codex-Review 6 (`docs/evidence/ollama-impl-20261029/codex-review-6-de7056d.md`) auswerten; bei verbleibenden Befunden korrigieren und erneut prüfen lassen.
2. Danach A/B-Suite auf der finalen Code-SHA in eigenem Worktree.
3. Nach Nutzerangaben: Nachfolgekampagne (neue Harness) für gemma4/Worker-Stufen; danach `campaign export` → `aido ollama import-assessments`.
