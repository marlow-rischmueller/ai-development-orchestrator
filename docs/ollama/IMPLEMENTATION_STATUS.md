# Ollama-Integration – Implementierungsstatus (fortlaufend)

**Zuerst lesen bei Wiederaufnahme:** lokaler Auftrag `docs/AIDO_Ollama_Claude_Auftrag_LAN_2026-10-29.md`
(nur lokal, per `.git/info/exclude` von Git ausgeschlossen, enthält LAN-Adresse/Laufwerk),
dann diese Datei, dann `AKTUELLER_STAND.md` und die Kampagnenordner im externen
Ergebnisordner (Pfad steht in der lokalen, nicht versionierten Konfiguration
`%LOCALAPPDATA%\AIDO\ollama-bench\aidobench.local.json`).

Diese Datei enthält bewusst **keine** LAN-Adressen, Netzfreigabepfade, Prompts oder
Modellantworten.

## Kurzstand (30.10.2026, nachts)

| Bereich | Stand |
|---|---|
| Produkt: Ollama als Anbieter für Planer/Worker/Reviewer | **implementiert**; alle drei Rollen mit Fake-Server durch Scheduler, Gate und Planung nachgewiesen (`tests/test_ollama_provider.py`, `tests/test_ollama_web.py`) |
| Gate | lokale Reviews beratend; bindend nur mit Projektschalter + exakter `tag@digest` + Review mit den bewerteten Standard-Profiloptionen (Fingerabdruck) + PASS-Nachweis (objektiv + Claude + Codex) auf allen drei Stufen |
| Warten auf Ollama | `RunState.WAITING_PROVIDER`, Backoff 1→15 min, `ollama.max_wait_minutes` (Std. 180, 0 = unbegrenzt), danach „wartet auf Sie“; keine technischen Wiederholungen verbraucht; kein Anbieterwechsel |
| GUI/CLI | Anbieterwahl „Ollama (lokal)“ mit Profilen, Statuskarte (Server, Modelle, GPU laut Server, Eignung), Projektschalter; `aido ollama status`, `aido ollama import-assessments` (unter der Update-Koordination) |
| Benchmark-Harness | Protokoll 2.0 ([BENCHMARK_PROTOCOL.md](BENCHMARK_PROTOCOL.md)): Einmal-Regel (Ledger), A/B disjunkt, GPU-Gate vor jedem Aufruf, adaptive Stufen; blind/handoff/export; `AKTUELLER_STAND.md` |
| Live-Benchmark | `live-20261029b` (105 Aufrufe) + **`live-20261030a`** (gemma4-Nachmessung, 40 Aufrufe) = **145** einmalige bewertete GPU-Aufrufe; Übersicht [LIVE_BENCHMARK_STATUS.md](LIVE_BENCHMARK_STATUS.md) |
| Hybrid-Kurztest | Profil H (eigene Kampagnen, nie mit A/B vermischt); `hybrid-20261030a`: 1 Aufruf (nemotron, P-E1) – [HYBRID_SHORT_TEST.md](HYBRID_SHORT_TEST.md) |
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
| Letzter Code-Stand | `4674c97` (Harness: Profil H); Produktcode unter `src/` unverändert seit `e2f08c0` |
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
| `e2f08c0` (eigener Worktree) | 654 passed, 30 skipped | 213 passed |
| `4674c97` (Profil H, Worktree `aot7`, aus Bash) | **658 passed, 30 skipped** | **213 passed** |

Hinweis 30.10.2026: aus der PowerShell-Werkzeugsitzung (Konsolen-Codepage 65001) schlägt
`tests/test_cli.py::test_python_module_entry_point` fehl (Kindprozess-Ausgabe als cp1252
dekodiert) – identisch auf `e2f08c0`, also Umgebungseffekt, keine Regression; aus Bash grün.

**Wiederaufnahme:** Harness-Stand `4674c97` (Profil H; nicht unabhängig reviewt), Produktcode `e2f08c0`; A/B darauf siehe Tabelle. Keine laufende Review-Runde. Nächste Schritte hängen an Nutzerangaben (unten). Eine spätere neue Review-Runde wäre mit `review-request-15.md` im Worktree `C:\Users\Darts\aorv` (auf `e2f08c0`) möglich.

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

**GPU:** nemotron-cascade-2 bei 12k–32k Kontext **HYBRID** → `GPU_NOT_ELIGIBLE` (am 30.10. erneut bestätigt). gemma4:31b, gemma4:12b, gemma4:e4b: `/api/ps` meldet nur 0,3–2 GB bei 6,6–20 GB Modelldatei → **UNVERIFIABLE**; seit 30.10. per Nutzerbestätigung (Serverlog „offloaded N/N layers“, `ollama ps`, `nvidia-smi`, Ollama **0.40.13**) als `gpu_attestations` hinterlegt: 31b nur 16k (32k: 59/61 Schichten = hybrid), 12b und e4b 16k + 32k → `GPU_FULL_ATTESTED`. gemma4:26b-a4b plausibel `GPU_FULL`. Alle übrigen 9 Modelle `GPU_FULL` in A (16k) und B (32k). Ollama-Version jetzt 0.40.13 (`live-20261029b` lief unter 0.40.12).

## Live-Lauf `live-20261029b` (abgeschlossen)

- Eingefrorene Harness `b1a6e1b` (Worktree `C:\Users\Darts\aobw`), Start 15:30:23 UTC, Ende 16:42:28 UTC, Exit 0.
- **105 bewertete Aufrufe** (je Modell/Aufgabe höchstens einmal): 83 objektiv bewertet + 4 abgeschnitten (zählen als nicht bestanden) = 87, davon **36 vorläufig bestanden, 51 vorläufig nicht bestanden**; 18 Worker-Antworten warten auf die Sandbox; 0 Infrastrukturfehler.
- 4 Modelle ohne Aufruf (1× Hybrid, 3× nicht verifizierbar) – **nicht getestet**, nicht „ungeeignet“.
- Audit gegen die Review-Befunde zur alten Harness (#4/#9/#10): **alle 105 Fälle** mit genau dem erwarteten Digest allein auf der GPU, Kontext = Profil, `size_vram == size`; **keine** Stufe ohne vollständig bewertete Vorstufe.
- Blinde Bewertungspakete (105), Review-Starttexte `REVIEW_START_CLAUDE.md`/`REVIEW_START_CODEX.md` und `assessments-provisional.json` liegen im Kampagnenordner; Bewertungen durch Claude/Codex **noch nicht** erfolgt.
- `AKTUELLER_STAND.md` (Wurzel und Kampagnenordner) zuletzt nach Kampagnenende aktualisiert; die 10-Minuten-Aktualisierung hat sich mit dem Kampagnenende beendet.
- Vorgänger `live-20261029`: vor dem ersten Aufruf abgebrochen (keine Ledger-Einträge). Korrektur: der erste Ladevorgang lief ~4–5 min, nicht „> 20 min“ (Commit `b1a6e1b`, `ABANDONED.md`; Korrekturdatei daneben).

## Live-Lauf `live-20261030a` – gemma4-Nachmessung (abgeschlossen 30.10.2026)

- Eingefrorene Harness `e2f08c0` (Worktree `C:\Users\Darts\aobw`, Harness-Digest
  `d882295da3c6`), gleiche Modellreihenfolge, A/B-Zuordnung und Aufgaben-Hashes wie
  `live-20261029b` (geprüft). Start 22:18:45 UTC (29.10.), Ende 22:47:20 UTC, Exit 0;
  Läufer-PID 12228 (Kind 6396).
- **40 Aufrufe** (gemma4:31b 16, gemma4:12b 13, gemma4:e4b 11): 34 objektiv bewertet –
  **19 vorläufig bestanden, 15 nicht bestanden** (davon 1 abgeschnitten: 12b/P-H2 in B);
  6 Worker-Antworten `PENDING_SANDBOX`; 0 Infrastrukturfehler. Alle anderen Modelle: Ledger
  übersprang ihre gemessenen Aufgaben; nemotron erneut `HYBRID` in A und B (nichts gesendet).
- **Profilbedingung:** gemma4:31b in **B mit 16k** (32k nicht attestiert, Leiter
  32k→24k→16k); B-Ergebnisse von 31b daher mit 16k Kontext, aber Sampling/Denken von B.
- Audit (`residency_before` je Fall + `decide` je Vorstufe): alle 40 Fälle
  `GPU_FULL_ATTESTED` mit genau dem erwarteten Digest allein, Kontext = Profil, attestierte
  Kontextgröße, `size_vram == size`; keine Stufe ohne qualifizierte Vorstufe → 0 Befunde.
- `campaign status --public` → [LIVE_BENCHMARK_STATUS.md](LIVE_BENCHMARK_STATUS.md) (145
  Aufrufe; mit Harness `4674c97` erzeugt, damit nemotron/P-E1 als `HYBRID_MEASURED` erscheint);
  `campaign blind` (40 neue Pakete), `handoff`, `export` → `assessments-provisional.json`
  (130 Einträge, alle vorläufig) im Kampagnenordner.

## Hybrid-Kurztest `hybrid-20261030a` (Nutzerfreigabe 29.10.2026)

- Profil H ([Protokoll §7](BENCHMARK_PROTOCOL.md)): 16k, Sampling wie A, Denken aus; gemessen
  nur bei `HYBRID` mit plausibler Größe; eigener Bericht; Export gesperrt. Harness `4674c97`
  (Worktree `C:\Users\Darts\aohy`, Digest `1541d04625b9`). Start 22:56:21 UTC, Ende
  22:57:53 UTC, Exit 0.
- **nemotron-cascade-2:30b-a3b-q4_K_M / P-E1-csv-export:** GPU-Anteil **91 %** (`/api/ps`:
  23,3 von 25,6 GB), Laden **81,8 s** (GPU-Modelle in A: 4–17 s), Warm-up 0,5 s, Wandzeit
  **6,3 s**, 1 028 Prompt-Token (1 179 tok/s), 603 Ausgabe-Token mit **113,8 tok/s**, normal
  beendet; objektiv **nicht bestanden** (Score 67,5: 2 von 4 Pflichtthemen, Teilaufgabenzahl
  außerhalb der Vorgabe; Schema/Abhängigkeiten/Risiken in Ordnung, nicht sicherheitskritisch).
- Vergleich P-E1 auf der GPU (12 Modelle, A oder B): Wandzeit 4,6–69 s (Median 12,4 s),
  Ausgabe 54–189 tok/s. Die Hybridausführung ist für dieses MoE-Modell (3B aktiv) nicht
  langsam; teuer ist nur das Laden.
- gemma4:31b bei 32k: **kein Hybridtest** – alle einfachen Aufgaben sind verbraucht
  (Einmal-Regel) und `/api/ps` liefert für gemma4 keinen auswertbaren GPU-Anteil.
- Blindpaket (1) und Starttexte im Kampagnenordner; Bericht: [HYBRID_SHORT_TEST.md](HYBRID_SHORT_TEST.md).

## Offene Nutzerangaben

1. **Weitere Hybridtests nemotron** (empfohlen: übrige einfache Aufgaben P-E2, R-E1–R-E3 in H;
   je Aufgabe Sekunden bis wenige Minuten plus einmalig ~1,5 min Laden) – nur nach erneuter Freigabe.
2. **Sandbox**: Entscheidung, wie nachweisbare Isolation für Worker-Tests hergestellt wird
   (z. B. andere Codex-Version; jede Variante braucht erneut `verify_sandbox`).
3. Blinde Bewertungen in neuen Claude-/Codex-Sitzungen (Starttexte in den Kampagnenordnern
   `live-20261029b`, `live-20261030a`, `hybrid-20261030a`).
4. Unabhängiger Review der Harness-Änderung `4674c97` (Profil H) steht aus.

## Nächster ausführbarer Schritt

1. Nach Nutzerentscheidung: weitere Hybridaufgaben für nemotron (neue Kampagne `hybrid-…` mit
   `--hybrid --models nemotron-cascade-2:30b-a3b-q4_K_M --tasks <ungemessene Aufgaben>`).
2. Blinde Bewertungen (Starttexte), danach `campaign export` (nur GPU-Kampagnen) →
   `aido ollama import-assessments`.
3. Status/Export älterer GPU-Kampagnen ab jetzt nur mit Harness ≥ `4674c97` erzeugen (kennt
   `HYBRID_MEASURED`).
