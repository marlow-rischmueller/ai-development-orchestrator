# Ollama-Integration – Implementierungsstatus (fortlaufend)

**Zuerst lesen bei Wiederaufnahme:** lokaler Auftrag `docs/AIDO_Ollama_Claude_Auftrag_LAN_2026-10-29.md`
(nur lokal, per `.git/info/exclude` von Git ausgeschlossen, enthält LAN-Adresse/Laufwerk),
dann diese Datei, dann `AKTUELLER_STAND.md` und die Kampagnenordner im externen
Ergebnisordner (Pfad steht in der lokalen, nicht versionierten Konfiguration
`%LOCALAPPDATA%\AIDO\ollama-bench\aidobench.local.json`).

Diese Datei enthält bewusst **keine** LAN-Adressen, Netzfreigabepfade, Prompts oder
Modellantworten.

## Stand 30.10.2026 abends – lokale Worker und Reviewer

Siehe [RESUME_20261030.md](RESUME_20261030.md) (Erledigtes, nächste Schritte, Befehle),
[SANDBOX_DECISION_20261030.md](SANDBOX_DECISION_20261030.md),
[ADVISORY_REVIEWS.md](ADVISORY_REVIEWS.md), [LOCAL_WORKER_TASKS.md](LOCAL_WORKER_TASKS.md),
`benchmarks/ollama/suites/{reviewer-order-v2,worker-v2}/README.md`,
Prüfberichte `docs/evidence/ollama-next-20261030/` (L1–L10, W1–W4).
Die folgenden Abschnitte beschreiben den Stand davor.

## Kurzstand (30.10.2026, zweite Sitzung)

| Bereich | Stand |
|---|---|
| Produkt: Ollama als Anbieter für Planer/Worker/Reviewer | **implementiert**; alle drei Rollen mit Fake-Server durch Scheduler, Gate und Planung nachgewiesen (`tests/test_ollama_provider.py`, `tests/test_ollama_web.py`) |
| Gate | lokale Reviews beratend; bindend nur mit Projektschalter + exakter `tag@digest` + Review mit den bewerteten Standard-Profiloptionen (Fingerabdruck) + PASS-Nachweis (objektiv + Claude + Codex) auf allen drei Stufen |
| Warten auf Ollama | `RunState.WAITING_PROVIDER`, Backoff 1→15 min, `ollama.max_wait_minutes` (Std. 180, 0 = unbegrenzt), danach „wartet auf Sie“; keine technischen Wiederholungen verbraucht; kein Anbieterwechsel |
| GUI/CLI | Anbieterwahl „Ollama (lokal)“ mit Profilen, Statuskarte (Server, Modelle, GPU laut Server, Eignung), Projektschalter; `aido ollama status`, `aido ollama import-assessments` (unter der Update-Koordination) |
| Benchmark-Harness | Protokoll 2.0 ([BENCHMARK_PROTOCOL.md](BENCHMARK_PROTOCOL.md)): Einmal-Regel (Ledger), A/B disjunkt, GPU-Gate vor jedem Aufruf, adaptive Stufen; blind/handoff/export; `AKTUELLER_STAND.md` |
| Live-Benchmark | `live-20261029b` (105 Aufrufe) + **`live-20261030a`** (gemma4-Nachmessung, 40 Aufrufe) = **145** einmalige bewertete GPU-Aufrufe; Übersicht [LIVE_BENCHMARK_STATUS.md](LIVE_BENCHMARK_STATUS.md) |
| Hybrid-Kurztest | Profil H (eigene Kampagnen, nie mit A/B vermischt), Harness unabhängig freigegeben (Codex H2 `b28846d`); `hybrid-20261030a` 1 + `hybrid-20261030b` 4 Aufrufe (nemotron, alle einfachen Planer-/Reviewer-Aufgaben) – [HYBRID_SHORT_TEST.md](HYBRID_SHORT_TEST.md) |
| Messungen gesamt | **150** einmalige Aufrufe (145 GPU + 5 Hybrid), Ledger ↔ Falldateien geprüft: 0 Befunde |
| Blinde Bewertung | Runde `blind-20261030` **abgeschlossen**: Claude 154/154 und Codex 154/154 gültig (Codex mit 6 genehmigten Korrekturen), `evalround collect` 300 kopiert / 0 Konflikte; Gesamtauswertung im Ergebnisordner `auswertung-20261030/` (siehe Abschnitt unten) |
| AIDO-Export | `campaign export --id live-20261030a` 130 gültige Einträge (0 Worker-PASS/FAIL, 0 Hybrid, keine bindenden Reviews möglich); **nicht** in die Nutzerdaten importiert (Freigabe offen) |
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
| Letzter Code-Stand | `a4ef12f` (Harness: Profil H + Bewertungsrunden); Produktcode unter `src/` unverändert seit `e2f08c0` |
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
| `4674c97` (Profil H, Worktree `aot7`, aus Bash) | 658 passed, 30 skipped | 213 passed |
| `a3cdd31` (Worktree `aot7`, aus Bash) | 663 passed, 30 skipped | 213 passed |
| `240ebef` (Worktree `aot7`, aus Bash) | 666 passed, 30 skipped | 213 passed |
| `a4ef12f` (Code-Endstand, Worktree `aot7`, aus Bash) | **667 passed, 30 skipped** | **213 passed** |

Hinweis 30.10.2026: aus der PowerShell-Werkzeugsitzung (Konsolen-Codepage 65001) schlägt
`tests/test_cli.py::test_python_module_entry_point` fehl (Kindprozess-Ausgabe als cp1252
dekodiert) – identisch auf `e2f08c0`, also Umgebungseffekt, keine Regression; aus Bash grün.

**Wiederaufnahme:** Code-Endstand `a4ef12f` (Harness: Profil H und Bewertungsrunden, beide unabhängig freigegeben), Produktcode `e2f08c0`; A/B darauf siehe Tabelle. Keine laufende Review-Runde, kein laufender Läufer.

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

## Unabhängige Codex-Reviews 30.10.2026 (`docs/evidence/ollama-hybrid-20261030/`)

`codex exec --sandbox read-only` im getrennten Worktree `C:\Users\Darts\aorv`; Auftrag und
Bericht je Runde als `review-request-H<n>.md` / `codex-review-H<n>-<sha>.md`.

| Runde | Stand | Ergebnis | Behandlung |
|---|---|---|---|
| H1 | `4674c97` Profil H | CHANGES_REQUESTED: Gate akzeptiert unbekannte Modelldateigröße; Hybridbericht nutzt jüngste statt eigener Vorbereitung (2 × medium) | `b28846d` |
| H2 | `b28846d` | **APPROVED** (beide FIXED, keine neuen) – Freigabe für die vier Hybridaufrufe | – |
| H3 | `d2d33e6` Bewertungsrunden | CHANGES_REQUESTED: 3 high (Kampagnen-IDs in `round.json`, Codex-Rohausgaben/Fortschritt für Claude sichtbar, Spool-Überschreiben), 4 medium, 1 low | `a3cdd31` |
| H4 | `a3cdd31` | CHANGES_REQUESTED: 6 von 8 FIXED; offen: Zeilen-Fallback im Parser, gleichzeitige Übernahmen; neu: Spool-Wiederherstellung für `evaluation-rounds/` (3 × medium) | `240ebef` |
| H5 | `240ebef` | CHANGES_REQUESTED: H4-Befunde FIXED; neu: gleichzeitiges `collect` (medium) | `a4ef12f` |
| H6 | `a4ef12f` | **APPROVED** (FIXED, keine neuen Befunde) | – |

## Hybrid-Nachtest `hybrid-20261030b` (Nutzerfreigabe 30.10.2026, genau vier Aufgaben)

- Ledger vorher geprüft: für nemotron nur `P-E1-csv-export`; die vier Aufgaben frei.
  `init --hybrid` mit Harness `b28846d` (Worktree `C:\Users\Darts\aohy`, Digest
  `9963d35c0f43`); Start 23:53:14 UTC (29.10.), Ende 23:54:58 UTC, Exit 0; Läufer-PID 13812.
- Vorbereitung: Laden 16k 81,3 s, `/api/ps` nur nemotron (`e0705e3fe8f7…`), Kontext 16384,
  91 % GPU; Warm-up 0,5 s; vor/nach jedem Aufruf `HYBRID`.
- Ergebnisse: P-E2 bestanden (6,7 s, 106,8 tok/s), R-E1 und R-E3 nicht bestanden (Freigabe
  trotz Pflichtfehler; 2,1 s), R-E2 (Kontrolle) bestanden (2,4 s). Details und vorsichtiger
  GPU-Vergleich: [HYBRID_SHORT_TEST.md](HYBRID_SHORT_TEST.md). Keine weiteren Hybridtests.

## Rohdaten-Zustand (30.10.2026)

- 150 Ledger-Einträge (`live-20261029b` 105, `live-20261030a` 40, `hybrid-20261030a` 1,
  `hybrid-20261030b` 4); je Eintrag `claim`, `request.md/json`, `metrics`, `verdict` und bei
  Antworten `response.md`, `raw-response.json`, `objective.json` vorhanden; Digest, Aufgabe,
  Profil und Hybrid-Kennzeichen stimmen mit dem Ledger überein; lokale Ledger-Spiegel
  vollständig; Spool `pending.jsonl` leer → **0 Befunde**.
- Status: 116 objektiv bewertet + 5 abgeschnitten (GPU) bzw. 5 bewertet (Hybrid);
  **24 Worker-Antworten `PENDING_SANDBOX`** (18 + 6), nicht erneut angefragt.
- GPU-Status-Übersicht: `NOT_CHECKED` bei Modellen, die `live-20261030a` nicht geladen hat,
  war eine Anzeigefrage – der Bericht zeigt jetzt den gespeicherten Nachweis der messenden
  Kampagne („aus `live-20261029b`“); historische Nachweise unverändert.

## Blinde Bewertung – Runde `blind-20261030` (Vorbereitung; historisch, Ergebnis siehe unten)

- `evalround init --campaigns live-20261030a,hybrid-20261030a,hybrid-20261030b,live-20261029b`
  (Code `a4ef12f`): 150 Pakete (Planer 62, Reviewer 64, Worker 24), bytegleiche Kopien der
  Blindpakete; 105 doppelte Pakete aus `live-20261029b` übersprungen; keine Modellnamen gefunden.
- Ordner `evaluation-rounds/blind-20261030/` im Ergebnisordner: `packages/`, `kalibrierung/`
  (K-1…K-4, Referenzlösungen), `RUBRIK.md`, `BEWERTERAUFTRAG.md`, `BLOCKS.md` (P01–P06,
  R01–R06, W01–W02, je ≤ 12), `claude/` und `codex/` mit Startdatei, `bewertungen/`,
  `FORTSCHRITT.md`. Zuordnung und Codex-Rohausgaben in `private/evaluation-rounds/blind-20261030/`.
- Die früheren Startdateien in den Kampagnenordnern sind in `UEBERHOLT_REVIEW_START_*.md`
  umbenannt (daneben `BEWERTUNG_HIER_NICHT.md`), um Doppelbewertungen zu vermeiden.
- Übergaben: [REVIEW_HANDOFF_CLAUDE.md](REVIEW_HANDOFF_CLAUDE.md),
  [REVIEW_HANDOFF_CODEX.md](REVIEW_HANDOFF_CODEX.md).

## Auswertung `blind-20261030` (30.10.2026, abgeschlossen)

Code unverändert `c257f77`; keine Modellaufrufe, keine neuen Bewertungen, keine Änderung von
Originaldateien. Belege und Bericht im Ergebnisordner unter `auswertung-20261030/` und als
ZIP `AIDO_Ollama_Gesamtauswertung_20261030.zip` (Rohantworten nicht enthalten).

- **Claude-Import:** Claude schreibt laut `CLAUDE_WRITE` direkt nach `claude/bewertungen/`;
  `evalround ingest --evaluator claude` mit allen 154 Datensätzen → 154 `already_present`,
  0 abgelehnt; `evalround status` vollständig; SHA-256 vor/nach unverändert (nur
  `claude/FORTSCHRITT.md` neu erzeugt, Vorversion gesichert). Belege in
  `evaluation-rounds/blind-20261030/claude/import-20261030T122526Z/`. Rundung: 30 ,5-Fälle
  ties-to-even wie das Werkzeug; keine Korrektur nötig.
- **Codex:** Abschlussaudit nachgeprüft (Original-Hashes, Endstand, Ingest-Quelle); die sechs
  Korrekturen nicht erneut übernommen.
- **`evalround collect`:** 300 kopiert, 0 Konflikte, 300/300 bytegleich.
- **Befunde (Einzelmessungen, n = 1):** Abweichungen Claude/Codex ≥ 25: 15, davon 12 durch die
  Kontrollaufgabe `R-E2-control-docs` (= Kalibrierfall K-1): ihr Test prüft das verlangte
  Id-Kriterium nicht, die erwartete Freigabe ist strittig (Suite-Korrektur offen). Kein Modell
  erreicht das Protokollkriterium „geeignet“; „eingeschränkt geeignet“ nur
  `gemma4:31b-it-q4_K_M` Reviewer schwer und `qwen3.8:27b` Reviewer mittel. Planer schwach
  (4 von 60 streng bestanden), Worker ungeprüft.
- **Export:** 130 Einträge (PASS 19, FAIL 75, NEEDS_HUMAN_REVIEW 14, PROVISIONAL 22), von
  `assessments.validate` akzeptiert, Probe-Import nur in temporärem `AIDO_HOME`.

## Offene Nutzerangaben

1. **Sandbox**: Entscheidung, wie nachweisbare Isolation für Worker-Tests hergestellt wird
   (z. B. andere Codex-Version; jede Variante braucht erneut `verify_sandbox`).
2. **Import der Eignungsnachweise** in die Nutzerdaten (`aido ollama import-assessments`)
   – braucht ausdrückliche Freigabe; vorher die 14 `NEEDS_HUMAN_REVIEW`-Zellen sichten.
3. **Suite-Korrektur `R-E2-control-docs`** (neue Suite-Version, Neumessung der Kontrolle).
4. Freigabe/Integration der Ollama-Integration (nur mit ausdrücklicher Freigabe nach `main`).

## Nächster ausführbarer Schritt

Nach Nutzerfreigabe: `aido ollama import-assessments
<Ergebnisordner>\auswertung-20261030\aido-export\assessments-live-20261030a.json`
(alle AIDO-Instanzen beendet). Sonst Sandbox-Entscheidung, dann Worker-Prüfung.
