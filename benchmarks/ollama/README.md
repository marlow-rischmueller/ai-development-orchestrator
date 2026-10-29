# AIDO-Benchmark für lokale Modelle

Konzept und Ablauf: [`docs/ollama/`](../../docs/ollama/README.md). Dieses Verzeichnis ist
**kein Produktcode**; es wird nicht in das AIDO-Paket aufgenommen und läuft nie automatisch.

| Pfad | Inhalt |
|---|---|
| `fixtures/minitask/` | synthetisches Python-Projekt (Basis aller Aufgaben) |
| `tasks/<ID>/task.json`, `task.md` | Aufgabe (maschinenlesbar / lesbar) |
| `tasks/<ID>/overlay/` | Worker: Ausgangszustand; Reviewer: zu prüfender Stand |
| `tasks/<ID>/hidden_tests/` | Worker: verdeckte Abnahmetests (nicht im Prompt) |
| `tasks/<ID>/reference/` | Referenzlösung, bekannte Fehler bzw. Planprüfungen + Beispielplan |
| `rubrics/evaluator_prompt.md` | Auftrag für die blinden Bewertungen |
| `aidobench/` | Werkzeug (Standardbibliothek; Reviewer-/Planer-Prompts aus `src/aido`) |

```powershell
cd benchmarks\ollama
..\..\.venv\Scripts\python.exe -m aidobench validate            # keine Netzwerkzugriffe
..\..\.venv\Scripts\python.exe -m aidobench prepare --out runs\probe
```

`run` sendet Anfragen nur mit `--endpoint` **und** `--confirm-model-calls`. Selbsttests des
Werkzeugs und aller Aufgaben: `pytest tests/test_ollama_benchmark.py` (im Repository-Root).
Fixture und Aufgaben sind von Ruff ausgenommen (absichtlich fehlerhafter Code in
Reviewer-Aufgaben).
