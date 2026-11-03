# Modellbewertung – Vorbereitung und Startprozedur (Stand 03.11.2026, nachts)

**Keine Modellaufrufe, kein Zugriff auf den RTX-PC, keine Ausführung gespeicherter Antworten
in dieser Sitzung.** Alles unten ist vorbereitet; jeder Schritt mit Modellaufruf oder
Sandbox-Start braucht die ausdrückliche Freigabe des Nutzers.

## 1. Bestand und Gültigkeit der Messgrundlagen

| Artefakt | Stand | Als Messgrundlage |
|---|---|---|
| Suite 1.0 (20 Aufgaben), Kampagnen `live-20261029b` (105), `live-20261030a` (40), Hybrid (5) | gemessen; Blindbewertung `blind-20261030` abgeschlossen | Planer/Reviewer: ja (n = 1 je Zelle, kein Modell „geeignet“; nur `gemma4:31b-it-q4_K_M` Reviewer schwer und `qwen3.8:27b` Reviewer mittel „eingeschränkt geeignet“) |
| `R-E2-control-docs` (Suite 1.0) | **fehlerhaft** (Test prüft das verlangte Id-Kriterium nicht, erwartete Freigabe strittig; 12 der 15 großen Bewerterabweichungen) | **nein** – ersetzt durch `reviewer-order-v2` |
| 24 Worker-Antworten | 12 Modelle × `W-E1-slugify` + `W-E2-duration-bug` (nur **leichte** Aufgaben), `PENDING_SANDBOX`, Rohdaten auf der Netzfreigabe (nicht gelesen) | nur **Vorfilter** (je Modell n = 2, leicht) |
| `worker-v2` (18 Aufgaben, 9 Paare, Ziel-/Detailfassung) | `validate` ohne Befund; alle 18 Referenzen lösen, Startstand ungelöst (Suite-A-Selbsttest); Kampagnenanbindung seit `0b4ced5` | **ja**, außer `W2-M5-event-feed` (s. u.) |
| `W2-M5-event-feed` | zwei offene **medium**-Befunde (W7): verdeckter Test prüft „Auswahl in der Datenbank“ nur näherungsweise (falsch-negativ bei korrekten Sonderformen, falsch-positiv bei Laden-dann-Filtern) | **nur eingeschränkt**: wird seit `5e4cc77` in `workerv2.summarize` unter `limited` getrennt ausgewiesen, nie in der objektiven Quote; Inhaltsbewertung entscheidet (Entscheidung umkehrbar, `LIMITED_OBJECTIVE`) |
| `reviewer-order-v2` (`R-E2-control-docs-v2`, `R-E2-negative-id-order-v2`) | Codex L15 APPROVED (`64bde50`); 4 Aufrufe vorbereitet | ja |
| Erwartete Anzahl verdeckter Tests | `docs/ollama/expected_hidden_totals_20261103.json` (Referenzläufe, alle 24 Worker-Aufgaben bestanden) | Plausibilitätsprüfung im Treiber |

Reviewer-Stichwortprüfung bleibt Vorfilter (bekannt unvollständig, L1–L15); Inhaltsurteil über
die blinden Bewertungen. Gast-Testergebnisse sind **gastberichtet/vorläufig** (`forged-valid`).

## 2. Modellvorauswahl

- `qwen3-coder:30b`, `qwen3.8:27b` (D17) wurden nach **Leseeindrücken** aus Runde 1 gewählt;
  objektive Worker-Daten gibt es noch **keine** (alle Worker-Antworten ungetestet). Die
  Auswahl ist plausibel (Coder-Modell; `qwen3.8:27b` bestes Reviewer-Ergebnis), aber
  **nicht datengestützt**.
- Die Kennung `qwen3.8:27b` ist laut `MODELS.md` unsicher; Tags und Digests werden erst am
  RTX-PC geprüft (nichts erfunden).
- Günstigste objektive Prüfung der Vorauswahl ohne neue Modellaufrufe: die 24 gespeicherten
  Antworten im Sandbox-Treiber. Wenn dort ein anderes Modell (z. B. `devstral-small-2:24b`,
  `gpt-oss:20b`) beide leichten Aufgaben besteht und ein Kandidat nicht, ist es für Runde 1
  von `worker-v2` nachzunominieren (Nutzerentscheidung).

## 3. Messgrößen

| Gefragt | Quelle | Status |
|---|---|---|
| Funktionale Erfolgsquote | `score_worker.passed` (sichtbar grün, alle verdeckten Tests bestanden, keine abgelehnten Edits) aus dem Sandbox-Treiber | vorbereitet; gastberichtet |
| Objektive Tests | `hidden_pass_ratio`, `plausible` (Anzahl = Referenz) | vorbereitet |
| Infrastruktur | `answer_unscored` (`infrastructure`/`boundary_violation`) – nie als Fehlschlag | vorbereitet |
| Reviewbefunde (Anzahl/Schwere) | blinde Bewertung Claude + Codex (`evalround`), RUBRICS.md | vorhanden (Pakete für worker-v2 aus der Kampagne) |
| Korrekturschleifen, Nachbearbeitungsaufwand Claude/Codex | **manuelles Protokoll** `effort-log.jsonl` je Fall (s. §5) – die Harness misst das nicht | Vorlage unten |
| Laufzeit | `metrics.json`: `wall_seconds`, `prompt_tokens`, `output_tokens`, Ladezeit getrennt | vorhanden |
| Kontingentverbrauch Claude/Codex | nicht automatisch messbar → nur ehrlich notierte Angaben („unbekannt“ erlaubt) | Vorlage |
| Nutzen gegenüber direkter Umsetzung | Vergleich mit 2–4 Basisfällen, die Claude/Codex direkt umsetzen (Zeit, Korrekturen) | **Nutzerfreigabe** (kostet Kontingent) |

Verdichtung: `workerv2.summarize` (Quote je Modell × Stufe × Fassung, Wilson-Untergrenze,
Paarvergleich Ziel/Detail, `limited` getrennt); keine Signifikanzbehauptung (n klein).

## 4. Ablauf mit adaptiven Abbruchregeln

1. **Sandbox-Freigabe-Strecke** (ohne Modellaufrufe; Plan:
   `docs/evidence/wsb-pilot-20261030/wsb13/WSB13_LIVE_PLAN.md`): Regression, Oplock-Probe,
   Referenz-Probelauf des Treibers. Erst danach Modellantworten in die Sandbox.
2. **24 Altantworten** (Vorfilter, keine Modellaufrufe): `answers export` aus
   `live-20261029b` und `live-20261030a` → `answers plan` → mit Freigabe `answers run`
   (≈ 48 Sandbox-Starts, ≈ 1–2 h).
3. **worker-v2 Runde 1** (12 Aufrufe = 2 Modelle × 6 Aufgaben, je Stufe ein Paar):
   `W2-E1-config-env`, `W2-E2-workspace-list`, `W2-M1-due-date-migration`, `W2-M2-task-tags`,
   `W2-H5-safe-zip`, `W2-H6-workspace-guard`. Jedes Modell bekommt je Paar eine Ziel- und
   eine Detailfassung (gegengewichtet, eingefroren im Plan). **Reihenfolge von `--models`
   in allen Runden gleich lassen** (bestimmt die Fassungszuordnung).
4. **Bewertung Runde 1:** `answers export` → `answers run` (Sandbox) → `evalround` (blind,
   Claude + Codex) → `effort-log`.
5. **Abbruchregel:** ein Modell geht in Runde 2 (übrige 12 Aufgaben, ohne `W2-M5` in der
   Quote), wenn es objektiv ≥ 2 von 6 besteht, davon ≥ 1 mittel/schwer, **oder** ≥ 3 von 6
   im Inhaltsurteil ≥ 70 erreicht. Sonst Stopp für dieses Modell. Bestehen beide Modelle
   nur leichte Aufgaben: lokale Worker vorerst nur für leichte, detailliert vorbereitete
   Aufgaben einsetzen.
6. **Reviewer-v2** (4 Aufrufe, unabhängig von 3–5): `gemma4:31b-it-q4_K_M`, `qwen3.8:27b`.

Schutz: globales Ledger (Einmal-Regel je Modelldigest × Aufgabe, kampagnenübergreifend),
`campaign init` verweigert bestehende Ids, Treiber-Journal (keine Wiederholung, Halt bis
Bestätigung), Export legt nur neue Dateien an. Rohdaten bleiben im Ergebnisordner.

## 5. Vorlage `effort-log.jsonl` (eine Zeile je Fall, manuell)

```json
{"case": "<kampagne>/<modell>/<aufgabe>", "variant": "goal|detailed", "local_passed": true,
 "review_by": "claude|codex", "findings": {"critical": 0, "high": 0, "medium": 1, "low": 2},
 "correction_rounds": 1, "fixed_by": "local|claude|codex|none", "human_minutes": 12,
 "agent_minutes": 8, "quota_note": "unbekannt", "usable_without_rewrite": true}
```

## 6. Startprozedur für morgen (kürzester Weg)

Voraussetzung: Nutzer gibt (a) Sandbox-Strecke, (b) Modellaufrufe frei; RTX-PC an.

```powershell
cd C:\Users\Darts\Projects\AIDO
git switch feat/windows-sandbox-pilot-20261030          # Kopf laut SESSION_HANDOFF
$cfg = "$env:LOCALAPPDATA\AIDO\ollama-bench\aidobench.local.json"
cd benchmarks\ollama
$py = "..\..\.venv\Scripts\python.exe"
# 0) RTX/Ollama: Tags + Digests prüfen (kein Messaufruf)
& $py -m aidobench inventory --endpoint <aus $cfg> --out $env:TEMP\inventory.json
# 1) Sandbox-Strecke: docs\evidence\wsb-pilot-20261030\wsb13\WSB13_LIVE_PLAN.md, Schritte 0-4
# 2) worker-v2 Runde 1 (12 Aufrufe) - eingefrorene Harness wie RUNBOOK §4.2/4.3
& $py -m aidobench campaign init --id wv2-r1-20261103 --config $cfg `
  --models "qwen3-coder:30b,qwen3.8:27b" --suite worker-v2 `
  --tasks "W2-E1-config-env,W2-E2-workspace-list,W2-M1-due-date-migration,W2-M2-task-tags,W2-H5-safe-zip,W2-H6-workspace-guard"
& $py -m aidobench campaign run --id wv2-r1-20261103 --config $cfg --confirm-model-calls
# 3) Antworten in die Sandbox (lokaler Importordner, nie die Netzfreigabe direkt)
$imp = "C:\Users\Darts\Projects\AIDO-Reviews\WV2-R1_20261103"; mkdir $imp\answers
& $py -m aidobench answers export --config $cfg --campaign wv2-r1-20261103 --answers $imp\answers --manifest $imp\manifest.json
#    manifest.json: "approval" eintragen, "expected_hidden_total" aus docs\ollama\expected_hidden_totals_20261103.json
& $py -m aidobench answers plan --manifest $imp\manifest.json --answers $imp\answers
& $py -m aidobench answers run --manifest $imp\manifest.json --answers $imp\answers `
  --root $env:LOCALAPPDATA\AIDO-WSB-Pilot --journal $imp\journal.jsonl --execute
# 4) Reviewer-v2 (4 Aufrufe)
& $py -m aidobench campaign init --id rv2-20261103 --config $cfg `
  --models "gemma4:31b-it-q4_K_M,qwen3.8:27b" --suite reviewer-order-v2 `
  --tasks "R-E2-control-docs-v2,R-E2-negative-id-order-v2"
& $py -m aidobench campaign run --id rv2-20261103 --config $cfg --confirm-model-calls
```

Offen und ehrlich: Die Treiberergebnisse fließen noch nicht automatisch in die
Kampagnen-Verdicts (`PENDING_SANDBOX` bleibt dort stehen); die Verdichtung erfolgt aus dem
Journal (`answer_done`) plus Plan (Fassung) – ein kleines Auswerteskript ist der nächste
Schritt, sobald echte Daten vorliegen. `campaign run` im Vordergrund nur für kurze Läufe;
für lange Läufe `Start-Process` wie RUNBOOK §4.3.

## 7. Offline-Dry-Runs dieser Nacht

- Fake-Ollama-Kampagnen (`tests/test_ollama_worker_v2_campaign.py`): Profil W, eingefrorene
  gegengewichtete Fassungen, exakter Prompt je Fassung, `variant`/`prompt_sha256` im Claim,
  `PENDING_SANDBOX`, Einmal-Regel über Kampagnen, Export → gültiges Treiber-Manifest.
- Treiber (`tests/test_wsb_answer_driver.py`, Fake-Launcher, synthetische Antworten):
  Zuordnung, keine Doppelläufe, Halt/Bestätigung/Wiederaufnahme, Unterbrechung,
  Infrastruktur ≠ Fehlschlag, gefälschtes `passed` bleibt vorläufig, Plausibilität.
- CLI-Probe ohne Sandbox: `answers reference-manifest` + `answers plan` (ok) + `answers run`
  ohne Freigabe (verweigert, Exit 2) unter `C:\Users\Darts\Projects\AIDO-Reviews\DRYRUN_20261103\`.
