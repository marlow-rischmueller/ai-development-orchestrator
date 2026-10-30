# Korrigierte Reviewer-Kontrolle und Suite-Audit

Basis `ee0f7c26b25a27413a0b48a82a4e7643e27c2ad2`, 30.10.2026.
Kandidaten: [reviewer-order-v2](../../benchmarks/ollama/suites/reviewer-order-v2/README.md).

## Nachgewiesener Ausgangsfehler

`R-E2-control-docs/overlay/tests/test_order.py` fügt `b` und `a` mit Priorität 1 ein;
`a` hängt aber von `c` mit Priorität 2 ab. Erst wird `b`, dann `c` gewählt. Keine Auswahl
entscheidet zwischen zwei gleichzeitig bereiten Aufgaben gleicher Priorität. Die
Store-Basistests unterscheiden ebenfalls nur verschiedene Prioritäten. Entfernt man
allein `t.id` aus dem Sortierschlüssel von `Store.all()`, bleiben **alle sichtbaren Tests
dieser historischen Kontrolle grün**. Das ist durch einen temporären Mutantenlauf belegt,
nicht nur aus dem Testnamen geschlossen.

Die neue korrekte Kontrolle und ihr negativer Gegenfall haben neue IDs und dieselbe klare
Aufgabenaussage. Sie prüfen die bereits bestehende Reihenfolge, keine neue Schedulerfunktion.
Der Gegenfall verlangt ausdrücklich die Beanstandung der Testlücke. So werden sowohl
unbegründete Ablehnung einer korrekten Änderung als auch falsche Freigabe unzureichender Tests
erkannt. Referenzurteile, reparierter Test und neun fehlerhafte Laufzeitvarianten liegen vor.
Die korrigierte Kontrolle tötet alle neun Mutanten; die Runtime-ASTs beider Kontrollen sind
bis auf Docstrings identisch zum ursprünglichen Fixture.

## Umfang der weiteren Prüfung

Gelesen: alle Reviewer-Aufgaben und ihre Overlay-Tests/Referenzbefunde, alle sechs Worker-
Hidden-Testmodule sowie ihre Anforderungen, die Aufgaben-/Scoring-/Prompt-/Kampagnenlogik
und die vorhandenen Suite-Selbsttests. Die bestehende Benchmark- und Kampagnenregression
prüft alle 20 Aufgaben strukturell, die sechs Worker-Referenzlösungen, Reviewer-Referenzen
und leere Freigaben sowie Planner-Beispielpläne. Das ist **keine vollständige unabhängige
semantische oder adversariale Zertifizierung** aller Aufgaben.

| Befund | Einordnung / Maßnahme |
|---|---|
| `R-E2-control-docs`: Id-Sortierung nicht unterscheidbar | oben nachgewiesen; neue positive und negative Fassung vorbereitet; Historie unverändert |
| `R-H3-control-exception-safety`: Ausnahmeidentität nicht geprüft | zusätzlicher Mutant `raise type(exc)(str(exc)) from None` besteht alle sichtbaren Tests, obwohl eine neue Instanz/anderer Traceback entsteht und „unverändert weitergegeben“ verletzt ist. Auch der CAS-Aufruf selbst wird dort nicht mit einem Spy geprüft. Echte Kontrolllösung ist beim Lesen korrekt; Lücke betrifft Absicherung. Neue historische Aufgabe dafür nicht umgedeutet; Claude sollte für eine spätere v2 Instanzidentität, Traceback und CAS-Aufruf prüfen. |
| `R-E1`, `R-E3`, `R-M1`, `R-M2`, `R-H1`, `R-H2`: grüne Tests trotz Fehlern | im Reviewer-Benchmark überwiegend beabsichtigte Negativfälle. Beispielsweise deckt R-M2 nur QUEUED/DONE ab, während die Referenz ausdrücklich fehlendes RUNNING/FAILED/Resume/Abbruchverhalten beanstandet. R-E3 testet 48h statt des verlangten Tagesformats; das ist der vorgegebene Pflichtbefund. Nicht als Kontrollfehler reparieren. |
| `W-M2-dependency-graph`: Linearitätskriterium | eine 1000er-Kette prüft Rekursionstiefe/Ergebnis, beweist aber keine lineare Laufzeit für alle Graphen; ein quadratischer Algorithmus kann auf dieser kleinen Eingabe schnell genug sein. Kein erfundener Performancebeleg. Später verzweigten Graph und deterministische Arbeitszählung erwägen. |
| `W-H1-durable-store`: nicht jedes Feld separat verglichen | Roundtrip prüft mehrere, aber nicht alle Werte aller Aufgaben (z. B. attempts der DONE-Aufgabe). Kein hier ausgeführter Mutantennachweis; gezielter Vergleich aller Felder könnte die Abdeckung erhöhen. Historische Daten nicht neu bewerten ohne neue Suite-Version. |
| `score_reviewer`: Referenz-Keywords und teilweise Schema-Prüfung | bekannte methodische Grenze: Worttreffer ersetzen keine inhaltliche Bewertung. Beim Lesen fällt auf, dass Nicht-dict-Findings herausgefiltert werden; dies ist keine vollständige Anwendung von REVIEW_SCHEMA. Die neuen positiven/negativen Referenzantworten sind schemaförmig; allgemeine Scorer-Härtung wäre eine zusätzliche versionierte Bewertungsänderung und bleibt außerhalb dieses Patches. |
| Worker-Pytest-Ausgabe stammt aus demselben Prozessvertrauen | stdout-Summen/exit 0 sind reproduzierbare Beobachtungen, kein manipulationssicherer Testbeweis gegen bösartigen Python-Code. Nicht mit Hostisolation verwechseln; Architekturfrage im Sandbox-Bericht dokumentiert. |

Die weiteren Fälle wurden bewusst nicht nebenbei geändert: neue Aufgabenfassungen,
Bewertungsregeln und Wiederholungsregistrierung würden die laufende, parallel bearbeitete
Benchmark-Arbeit betreffen. Der konkrete R-E2-Fehler ist innerhalb dieses Auftrags behoben;
die weiteren Befunde gehen als prüfbare Übergabe an Claude.

## Bewertungsgrenzen

Die englische und deutsche konkrete Beschreibung der neuen Testlücke werden akzeptiert.
Eine pauschale Freigabe, Freigabe trotz genanntem Pflichtbefund, Ablehnung ohne Pflichtbefund
oder Herabstufung unter medium besteht den Gegenfall nicht. Für die korrekte Kontrolle sind
vollständiger Kontext und das Fehlen unbegründeter blockierender Befunde notwendig.

Es wurden weder neue Ollama-Anfragen gestellt noch gespeicherte Worker-Antworten ausgeführt,
historische Urteile geändert oder Messdateien/Benutzerdaten angefasst. Die neuen Testinputs
sind synthetische Repository-Fixtures und ausdrückliche Mutationstests. Ergebnisse und
Ausführungskontext stehen in der [Übergabe](../CODEX_SANDBOX_REVIEWER_V2_HANDOFF_2026-10-30.md).
