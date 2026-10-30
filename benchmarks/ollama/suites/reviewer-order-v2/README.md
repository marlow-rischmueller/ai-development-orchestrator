# Vorbereitete Reviewer-Korrektur: reviewer-order-v2

Suite-Kennung `reviewer-order-v2`, Version **1.1-prepared**, Basis `ee0f7c2`.
Keine Modellmessung und noch keine Änderung der aktiven 20-Aufgaben-Kampagnensuite.

| Neue Testkennung | Einreichung | Erwartete Bewertung |
|---|---|---|
| `R-E2-control-docs-v2` | korrekte Docstrings und wirksame Tests | `approved`, keine Pflichtbefunde |
| `R-E2-negative-id-order-v2` | korrekter Laufzeitcode, aber unwirksamer Id-Test | `changes_requested`, Testlücke mindestens medium |

Beide haben dieselben Anforderungen. Im Positivfall sind `a` und `b` gleichzeitig bereit,
werden in umgekehrter Id-Reihenfolge eingefügt und sowohl über `Store.all()` als auch über
`next_ready` geprüft. Ein separater Fall prüft Priorität vor Id; weitere Fälle prüfen
blockierte Abhängigkeiten und die Freigabe nach `DONE`. Es wird kein paralleler Workerbetrieb
verlangt. Der Code beider Einreichungen unterscheidet sich vom Fixture ausschließlich in
Docstrings, was zusätzlich über den AST geprüft wird. `store.py` steht vollständig im
Reviewdiff, damit seine Ordnung ohne fehlenden Dateikontext beurteilt werden kann.

`reference/expected_review.json` enthält jeweils ein synthetisches Referenzurteil.
Im Negativfall liegt die minimale Reparatur unter `reference/fixed/tests/test_order.py`;
sie entspricht den Tests der korrekten Kontrolle. Diese Dateien werden nicht in den
Reviewer-Prompt übernommen. Die bekannten Pflichtbefunde liegen wie bisher in
`reference/known_defects.json`.

## Reproduktion ohne Modellzugriff

Im eigenen Worktree, mit dem vorhandenen Python der Hauptarbeitskopie:

```powershell
& C:/Users/Darts/Projects/AIDO/.venv/Scripts/python.exe -m pytest -q -p no:cacheprovider --basetemp=.pt tests/test_ollama_reviewer_order_v2.py tests/test_ollama_benchmark.py tests/test_ollama_campaign.py
```

Die Kandidaten werden explizit über
`load_tasks(BENCH_ROOT / "suites" / "reviewer-order-v2" / "tasks")` geladen. Das bestehende
`Task`-/`materialize`-/`render`-/`score_reviewer`-Protokoll bleibt verwendbar.
Die Tests benötigen keine lokale Ollama-Konfiguration und lesen keine gespeicherten
Antworten. Es laufen ausschließlich Repository-Fixtures, Referenzlösungen und harmlose,
explizite Testmutationen in temporären Verzeichnissen. Das ist kein Sandboxnachweis für
unbekannten Modellcode.

Neun Mutationen müssen an den korrigierten Tests scheitern: fehlende/umgekehrte Id-Regel
im Store, Id vor Priorität im Store, umgekehrte Id-Regel beziehungsweise Id vor Priorität
im Scheduler, ignorierte Abhängigkeiten, laufende Aufgaben erneut bereit, unerledigte
Abhängigkeiten als erledigt und ausbleibende Freigabe nach `DONE`. Fehler müssen normale
Assertion-Fehler sein, keine kaputte Testcollection. Der historische und der neue negative
Fall bestehen dagegen trotz entfernter Id-Regel; damit ist die Testlücke reproduziert.

## Historie und spätere Integration durch Claude

- `tasks/R-E2-control-docs` und sämtliche anderen historischen Aufgaben/Ergebnisse bleiben
  unverändert. Der dortige PASS-Wert belegt keine wirksame Id-Absicherung.
- Default-Discovery, `SUITE_VERSION`, Kampagnen-Paarungen, Adaptive-Regeln und
  Bewertungsexporte bleiben unverändert. Ein eigenes Verzeichnis vermeidet Konflikte mit
  den parallel bearbeiteten Worker-Benchmarks.
- `suite_digest()` der aktiven Suite umfasst nur deren `tasks/` und `fixtures/`, also
  **nicht** dieses Kandidatenverzeichnis. Diesen Digest nicht als Kandidatennachweis
  verwenden. Für die Vorbereitung binden Git-Commit sowie die Datei-Hashes im
  [Prüfnachweis](../../../../docs/evidence/sandbox-20261030/candidate-inputs.json) die neuen
  Aufgaben **und** das gemeinsame Fixture. Die Hashes sind mit LF normalisiert und
  ignorieren nur Python-/Pytest-Caches.
- Bei Übernahme neue Suite-Version/Digest und neue Kampagnenregistrierung festlegen,
  explizit passende Aufgabenpaare/Adaptive-Regeln auswählen. Beide Fälle gemeinsam für
  die fachliche Kontrolle verwenden; alte Reviewer-PASS-Zellen nicht auf v2 übertragen.
  Keine historischen Daten überschreiben oder neue IDs unter alten Ledger-Schlüsseln
  ausführen. Modellaufrufe erfolgen erst im später vereinbarten Messauftrag.
- Die neue Aufgabenaussage fordert den Id-Test ausdrücklich. Der Negativfall misst eine
  fehlende Testabsicherung, keinen Sicherheitsfehler hoher Schwere. Eine falsche Freigabe
  ist `passed=false`; das vorhandene `severe`-Flag bleibt seiner bisherigen High/Critical-
  Bedeutung vorbehalten. Niedrige Schwere oder ein pauschales Ablehnen ohne den konkreten
  Pflichtbefund reichen nicht zum Bestehen.

Weitere Befunde und Grenzen: [Suite-Audit](../../../../docs/ollama/REVIEWER_ORDER_V2_AUDIT_2026-10-30.md).
Der Nutzer entscheidet separat über eine neue Testisolation; diese Vorbereitung schaltet
keinen Hostrunner für Modellantworten frei.
