VERDICT: CHANGES_REQUESTED

| Finding | Status | Evidence (file:line) |
|---|---|---|
| 1. Unsichtbare Binäränderungen | FIXED | `src/aido/engine/review_context.py:412–429`: Nicht-Medien und unlesbare Dateien werden unreviewable; Sperre vor Review-Aufruf in `src/aido/engine/scheduler.py:1313`. |
| 2. Fehlende Coverage akzeptiert | FIXED | Strikte Bedingungen in `src/aido/models.py:401`; Alt-Reviews ohne Coverage werden in `src/aido/engine/scheduler.py:893` herausgefiltert. |
| 3. Automatisch geladenes AGENTS.md | FIXED | Flag in `src/aido/agents/codex.py:148`; Verwendung für strukturierte Aufrufe und Worker einschließlich Resume in Zeilen 198, 335–344. |
| 4. Git-quotierte Dateinamen | PARTIALLY FIXED | NUL-getrennte Namen in `src/aido/engine/review_context.py:350`; Einzeldiffs verwenden weiterhin interpretierte Pathspecs in Zeile 370. |
| 5. Checks vor Reload verloren | PARTIALLY FIXED | Union in `src/aido/engine/scheduler.py:1345`; wegen Coverage-Filter nicht dieselbe Review-Menge wie beim Gate in Zeile 1613. |
| 6. Reload verwirft blockierende Findings | FIXED | Reload-Sperre in `src/aido/engine/scheduler.py:2248`; Findings des ersten Durchgangs werden in Zeile 1451 weitergegeben. |
| 7. Unmarkierte Kürzungen | FIXED | Kennzeichnungen in `src/aido/agents/prompts.py:278` und `:329`; Kürzungsstatus wird in `src/aido/engine/scheduler.py:1498` übergeben. |
| 8. Planerregeln nicht nachvollziehbar | FIXED | Regeln und Settings-Version gespeichert in `src/aido/engine/planning.py:83`; gespeicherte Regeln verwendet in Zeile 193. |
| 9. Übertriebene GUI-/Dateizugriffsangaben | FIXED | Modusbezogene Anzeige in `src/aido/web/static/js/task.js:199`; explizites Zugriffsflag in `src/aido/agents/prompts.py:380` und `src/aido/engine/scheduler.py:1501`. |

- [major] src/aido/engine/review_context.py:370 - Pathspec-Auswertung kann Änderungen unterschlagen  
  Ändern sich gleichzeitig `0.py` und eine große `[0].py`, kann der Pathspec `[0].py` beide Dateien treffen. `parsed[0]` übernimmt dann den Diff von `0.py` und benennt ihn um. Der tatsächliche Diff und die passenden Kontextausschnitte von `[0].py` fehlen, obwohl Coverage vollständig bleibt. Pfade müssen literal behandelt werden.

- [major] src/aido/engine/scheduler.py:893 - Herausgefilterte Alt-Reviews hinterlassen unerfüllte Checks  
  Ein gespeichertes Approval ohne Coverage fordert `lint`; das neue Review fordert keine Checks. `_current_reviews` entfernt das alte Review, weshalb `lint` nicht ausgeführt wird. Das Gate berücksichtigt dessen Anforderung weiterhin (`:1613`) und blockiert trotz vollständigem neuem Approval.

- [minor] src/aido/engine/review_context.py:375 - Textmarker wird als Binäränderung erkannt  
  Enthält beispielsweise ein Markdown-Diff den Text `GIT binary patch`, wird die Datei allein deshalb als binär und unreviewable klassifiziert. Eine gewöhnliche Dokumentationsänderung blockiert damit den Task.

Regressionstests hier nicht ausführbar: `pydantic` fehlt. Gezielte Prüfungen erfolgten ohne Dateischreibzugriffe.