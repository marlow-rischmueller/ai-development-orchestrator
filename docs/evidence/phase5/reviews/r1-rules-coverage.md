VERDICT: CHANGES_REQUESTED

| Anforderung | Status | Evidenz |
|---|---|---|
| Projektregeln pro Projekt anzeigen, bearbeiten und vorab prüfen | erfüllt | Rollenwahl, Editor, Konflikthinweise und Promptvorschau in `settings.js` und `agents_api.py`. |
| Freigegebene Regeln klar von analysierten Repository-Dateien trennen | teilweise | GUI unterscheidet beides; das automatische Laden von Repository-Instruktionen durch Codex bleibt jedoch aktiv. |
| Regeln an Worker, Planner, Reviewer und Korrekturen weitergeben; Priorität und Geltung nachvollziehbar halten | teilweise | Rollenfilter und eingefrorene Run-Einstellungen funktionieren; Planner-Aufrufe speichern keinen entsprechenden Regelstand. |
| Sandbox-, Git-, Test- und Geheimnisregeln dürfen nicht ausgehebelt werden | teilweise | Regeltext verändert keine Kommandoargumente oder Test-Allowlist. Die zugesicherte Kontrolle über die Instruktionsquelle ist jedoch unvollständig. |
| Erklärbarer Instruktionsunterschied mit/ohne Regel; Beibehaltung bei Reviews und Korrekturen | erfüllt | `test_rules.py:56` prüft den exakten Promptunterschied; `:127` prüft Worker, Korrektur und Reviewer mit eingefrorenen Regeln. |
| Keine irreführende Kürzung relevanter Review-Inhalte | teilweise | Gesamtdiffs werden budgetiert und bei Überschreitung blockiert. Binärklassifikation, quotierte Pfade und inkrementelle Diffs bleiben problematisch. |
| Gezielt ausgewählter Kontext mit nachvollziehbaren Ausschnitten und Nachladen | erfüllt | Funktionsauswahl, direkte lokale Abhängigkeiten, Zeilennummern, Lückenmarkierungen und begrenzter Reload sind implementiert. |
| Tatsächlichen Prüfumfang kennen; keine uneingeschränkte Freigabe bei ungesichertem Kontext | nicht erfüllt | Binäränderungen sowie Reviews ohne Kontextnachweis können das Gate passieren. |
| Regressionstests für große Dateien, große Diffs und entfernte Abhängigkeiten | teilweise | Diese Grundfälle sind vorhanden. Es fehlen insbesondere Binäränderungen, quotierte Dateinamen, Reload mit Zusatzchecks und Crash-Szenarien. |

[major] src/aido/engine/review_context.py:345 - Unsichtbare Binäränderungen zählen als vollständig geprüft

Binärdateien erhalten keinen Inhalt; ihr Diff enthält lediglich `Binary files … differ`. Trotzdem hängt `complete` ausschließlich vom Diffbudget ab. Beispielsweise kann eine über `.gitattributes` als binär markierte Python-Datei beliebig umfangreiche Änderungen enthalten, während der isolierte Codex-Reviewer keinen Code davon sieht. Ein `context_complete=true` reicht anschließend für die Freigabe. Die Funktionsprobe bestätigt `complete=True` bei vollständig leerem Dateikontext. Nicht darstellbare Änderungen müssen die uneingeschränkte Freigabe verhindern.

[major] src/aido/models.py:368 - Fehlender Kontextnachweis wird als vollständige Abdeckung akzeptiert

`fully_covered` akzeptiert sowohl `context_complete=None` als auch vollständig fehlende Coverage. Migration 6 erzeugt genau solche Legacy-Records. Nach einem Upgrade kann deshalb ein noch offener Run sein früheres, möglicherweise bei 60 KB abgeschnittenes Review weiterverwenden und integrieren. Zusätzlich akzeptieren die Outputparser neue Antworten ohne Kontextfelder; mit `coverage.complete=True` passieren auch diese das Gate. Selbst ein nicht leeres `missing_context` wird bei `context_complete=True` ignoriert. Der Test in `test_review_context.py:169` schreibt die unsichere Legacy-Freigabe ausdrücklich fest.

[major] src/aido/agents/rules.py:6 - Unfreigegebene Repository-Instruktionen erreichen weiterhin Codex

Die behauptete ausschließliche Instruktionsquelle wird nicht durchgesetzt: Codex startet weiterhin im unveränderten Checkout beziehungsweise Worktree, ohne sein automatisches Laden von `AGENTS.md` abzuschalten. `--ephemeral` und das Abschalten der Shell verhindern dieses Laden nicht. Ein Repository kann dadurch etwa besondere Review-Ausnahmen vorgeben, obwohl der Benutzer keine Projektregel freigegeben oder die Reviewer-Rolle abgewählt hat. `test_rules.py:119` untersucht lediglich den selbst erzeugten Prompt und erfasst diesen zusätzlichen Instruktionskanal nicht.

[major] src/aido/engine/review_context.py:150 - Git-quotierte Dateinamen erzeugen vermeintlich vollständige leere Dateien

Git gibt beispielsweise `ä.py` standardmäßig mit oktalen Escape-Sequenzen aus. Der Parser übernimmt diese Sequenzen als tatsächlichen Pfad. `show_file()` findet die Datei daher nicht; `or ""` verwandelt den Fehler anschließend in einen leeren, als `full` markierten Inhalt. Bei einer großen Datei fehlt dadurch der gesamte umgebende Kontext, während das Manifest Vollständigkeit behauptet. Die Funktionsprobe reproduziert `mode="full"`, `size=0`, `complete=True`. Git-Pfade müssen korrekt dekodiert und Lesefehler ausdrücklich ausgewiesen werden.

[major] src/aido/engine/scheduler.py:1310 - Beim Reload angeforderte Zusatzchecks werden nicht zuverlässig ausgeführt

Angenommen, Review 1 fordert fehlenden Kontext und den erlaubten Check `lint` an. Nach dem Reload genehmigt Review 2 mit leerem `requested_checks`. `_review_step` führt nur die Checks des letzten Reviews aus; `_gate` verlangt hingegen die Vereinigung der Checks aller genehmigenden Reviews. Ergebnis: `lint` läuft nie und die Aufgabe wird trotz erfolgreichem Reload mit „check lint has not run“ blockiert. Die auszuführenden und die vom Gate verlangten Checks müssen konsistent zusammengeführt werden.

[major] src/aido/engine/scheduler.py:2180 - Reload kann blockierende Findings desselben Commits verlieren

`_reload_wanted` prüft keine Findings. Eine Antwort mit `verdict=approved`, einem kritischen Finding und `context_complete=false` löst daher einen Reload aus, obwohl das Gate diese Kombination normalerweise als Änderungsanforderung behandelt. Der zweite Aufruf erhält die Findings des ersten Aufrufs nicht, weil `earlier` Reviews derselben SHA ausschließt. Liefert er eine leere Freigabe, betrachtet das Gate nur diese letzte Antwort: Der kritische Befund verschwindet ohne Korrektur oder explizite Auflösung.

[minor] src/aido/engine/scheduler.py:1401 - Inkrementeller Diff wird weiterhin ohne Kennzeichnung abgeschnitten

Bei Korrekturen über 60.000 Byte wird der inkrementelle Diff gekürzt; das zurückgegebene Kürzungsflag wird verworfen. Der Prompt fordert ausdrücklich dazu auf, diese Änderungen zur Behebung früherer Findings zu prüfen, kennzeichnet den Abschnitt aber nicht als unvollständig. Der vollständige Gesamtdiff bleibt zwar zusätzlich vorhanden, die Darstellung des Korrekturumfangs ist dennoch irreführend. Auch die Testausgabe wird weiterhin als unmarkierter Ausschnitt weitergereicht.

[minor] src/aido/engine/planning.py:180 - Verwendeter Regelstand eines Planner-Aufrufs ist nicht nachvollziehbar gespeichert

Der Planner liest die aktuellen Einstellungen beim Aufruf; der Plan speichert weder deren Version noch den verwendeten Regeltext oder Rollenumfang. Ändert der Benutzer anschließend die Regeln, lässt sich dem gespeicherten Plan nicht mehr zuverlässig zuordnen, unter welchen Projektinstruktionen er entstand. Bei nach einem Nutzungslimit fortgesetzten Planungen kann sich der Regelstand innerhalb derselben Plananfrage ändern.

[minor] src/aido/web/static/js/task.js:205 - GUI behauptet vollständige Dateiansicht bei ausgeschöpftem Kontextbudget

Enthält ein Inline-Review ausschließlich Dateien mit `mode="diff-only"` wegen erschöpften Kontextbudgets, greift keine der vorherigen Bedingungen. Die GUI zeigt dann „alle Änderungen und Dateien vollständig gezeigt“, obwohl nur Diffs vorlagen. Außerdem leitet `prompts.py:369` aus leeren Inhaltslisten fälschlich verfügbaren Dateizugriff ab; beim isolierten Codex ist die Shell weiterhin deaktiviert. Beide Aussagen müssen aus den tatsächlichen Zugriffsmöglichkeiten und Coverage-Modi entstehen.

Prüfung ohne Dateiänderungen und Netzwerkzugriff. Keine vollständige Testsuite erneut gestartet. Die genannten Material-Builder-Proben liefen lesend mit `python -B`; weitergehende Python-Prüfungen waren wegen fehlendem `pydantic` nicht möglich.