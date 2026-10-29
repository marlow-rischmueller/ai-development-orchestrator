# Ergebnisformat der Benchmark-Läufe

Jeder Lauf schreibt in ein eigenes Verzeichnis (Vorschlag:
`benchmarks/ollama/runs/<JJJJMMTT>-<kurzname>/`). **Rohdaten werden genau einmal
geschrieben** (`open(..., "x")`); ein vorhandenes Ergebnisverzeichnis wird nie überschrieben,
ein unterbrochener Lauf setzt bei fehlenden Ergebnissen fort. Zusammenfassungen entstehen
als neue, zeitgestempelte Dateien neben den Rohdaten.

```
<run>/
  prepared.json                     Suite-Version, Suite-Digest (SHA-256 aller Aufgaben/Fixtures)
  prompts/<Aufgabe>/                von `prepare`: prompt.md, schema.json, task.json
  runs/run-<Zeit>.json              Laufmetadaten: Endpunkt, Ollama-Version, Optionen,
                                    Wiederholungen, Startzeit, Hardware-Notiz
  environment/
    inventory-<Zeit>.json           /api/tags + /api/show je Modell (Digest, Quantisierung,
                                    Fähigkeiten, Kontextlänge, Cloud-Kennzeichen)
    <modell>/show-<Zeit>.json       Details unmittelbar vor dem Modellblock
  results/<modell>/<Aufgabe>/r<n>/a<k>/   je Versuch ein eigener Ordner; ein durch einen
                                    unerreichbaren Server unterbrochener Versuch bleibt
                                    (Status interrupted), der nächste Lauf legt a<k+1> an
    attempt.json                    Identität des Versuchs, vor der Anfrage geschrieben
    prompt.md                       exakt gesendete Aufgabenstellung (lesbar)
    request.json                    vollständiger Request (Nachrichten, Optionen, Schema)
    response.raw.json               vollständige Serverantwort, unverändert
    output.md                       Modellantwort (Inhalt) – lesbar
    thinking.md                     Denkspur, falls das Modell eine liefert
    meta.json                       Test-ID, Rolle, Stufe, Modell, Wiederholung, Optionen,
                                    Start/Ende, Wandzeit, Status (complete/truncated/error/
                                    interrupted; complete nur mit done=true und
                                    done_reason=stop),
                                    done_reason, Zeiten/Token, geladene Modelle vor/nach
    objective.json                  von `score`: objektive Prüfung (siehe unten)
    changes.diff                    Worker: Diff der angewendeten Änderungen
  blind/B001…/                      von `blind`: task.md, prompt.md, output.md,
                                    changes.diff, info.json (Rolle, Stufe) – ohne Modellname
  blind_mapping.json                Code → Ergebnisordner (nicht an Bewerter geben)
  evaluations/claude/B001.json …    Bewertungen (Format unten)
  evaluations/codex/B001.json …
  aggregate/summary-<Zeit>.json/.md Zellen, Einstufungen, Empfehlungen
```

## meta.json

```json
{
  "test_id": "W-H1-durable-store/qwen3-coder:30b/r2",
  "task": "W-H1-durable-store", "role": "worker", "difficulty": "hard", "kind": "task",
  "model": "qwen3-coder:30b", "repetition": 2,
  "options": {"num_ctx": 32768, "temperature": 0.2, "top_p": 0.9, "seed": 20261031},
  "cold_start": false, "suite_version": "1.0",
  "started_at": "…", "finished_at": "…", "wall_seconds": 41.2,
  "status": "complete", "done_reason": "stop",
  "timings": {"total_seconds": 40.9, "load_seconds": 0.02, "prompt_tokens": 5120,
              "prompt_eval_seconds": 1.9, "output_tokens": 1830, "eval_seconds": 38.7,
              "tokens_per_second": 47.3, "prompt_tokens_per_second": 2694.7},
  "loaded_before": [ … /api/ps … ], "loaded_after": [ … ]
}
```
(Werte oben sind ein **Formatbeispiel**, keine Messung.)

Modellversion: `environment/*/show-*.json` enthält Digest, Familie, Parametergröße,
Quantisierung und Template; die Kombination aus Tag **und Digest** identifiziert das Modell.

## objective.json (Auszug je Rolle)

- Worker: `edits` (angewendet/abgelehnt/unsafe), `visible_tests`, `hidden_tests` (gesamt,
  bestanden, fehlgeschlagen, übersprungen, Ausgabe-Ende), `hidden_pass_ratio`, `score`,
  `passed`, `severe`.
- Reviewer: `verdict`, `expected_verdict`, `defects[]` (gefunden, zugeordneter Befund,
  Schweregrad ok), `required_recall`, `severity_calibration`, `unmatched_findings`,
  `false_positives`, `context_complete`, `score`, `passed`, `severe`.
- Planer: `tasks`, `schema_ok`, `unknown_dependencies`, `cyclic_dependencies`,
  `topics[]`, `topic_coverage`, `forbidden_topics`, `orderings[]`, `score`, `passed`,
  `severe`.

## Bewertungsdatei (`evaluations/<bewerter>/<Code>.json`)

```json
{
  "code": "B017",
  "evaluator": "claude",
  "evaluator_model": "<vom Bewerter angegeben>",
  "rubric_version": "1.0",
  "scores": {"korrektheit": 4, "vollstaendigkeit": 3, "zuverlaessigkeit": 4,
             "verstaendlichkeit": 5, "aufgabentreue": 4, "nutzbarkeit": 3},
  "overall": 72,
  "blocking_issues": ["…"],
  "rationale": "…",
  "confidence": "mittel"
}
```
`overall` = 0–100 nach der Formel in [RUBRICS.md](RUBRICS.md); `aggregate` liest nur
`overall`, die Einzelwerte und Begründungen bleiben für die manuelle Prüfung erhalten.

## Zusammenfassung

`aggregate/summary-*.json`: `cells[]` (Modell, Rolle, Stufe, Läufe, gültige Läufe, Fehler,
Erfolge, Erfolgsquote, Wilson-Untergrenze, Einstufung, Median-Qualität, Median-Wandzeit der
Erfolge, Median Token/s, schwere Fehlfunktionen, Sicherheitsläufe, Markierungen),
`max_reliable_difficulty` („Modell|Rolle“ → Stufe) und `fastest_suitable`
(„Rolle|Stufe“ → Modell). `summary-*.md` enthält je Zelle einen deutschen Satz mit Basis.
