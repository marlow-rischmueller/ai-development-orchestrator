VERDICT: CHANGES_REQUESTED

| Anforderung | Bewertung | Evidenz |
|---|---|---|
| Nutzer bestimmt den Anbieter; kontrollierte Pause statt automatischem Wechsel | Teilweise erfüllt | `decide()` bleibt innerhalb des Anbieters; Limits pausieren. Beim Planer können gespeicherte Anbieterentscheidung und tatsächlich gestarteter Agent beim Resume auseinanderlaufen. |
| Modell/Effort unabhängig automatisch oder manuell; kompatible Auswahl; Vorrang für Vorgaben | Teilweise erfüllt | Einstellungen und Ausnahmen vorhanden. Wiederverwendete Entscheidungen umgehen Validierung; GUI-Modellgrenzen werden falsch gespeichert. |
| Automatik berücksichtigt Komplexität, Risiko, Fähigkeiten, Kontext, Quote und Ergebnisse | Teilweise erfüllt | Textheuristiken, Risikosignale und verlässliche Quotenfenster vorhanden. Explizite Capability-/Kontextfensterprüfung fehlt; bei Effort-Grenzen kann Lernen vollständig aussetzen. |
| Nachvollziehbares Lernen aus belastbarer Historie; stärkere/sparsamere Kombinationen; Reset | Teilweise erfüllt | Wilson-Berechnung, Mindeststichproben, begrenzte Offsets, Regelhistorie und Reset vorhanden. Mock-Daten verfälschen Regeln; frühere Fehlschläge werden beim Regelwechsel vergessen. |
| GUI zeigt Entscheidung, Begründung und Ergebnisdaten pro Aufgabe ehrlich | Teilweise erfüllt | Anbieter, Modell, Effort, Auswahlmodus und Gründe vorhanden; Ausgabe über Textknoten. Aufgabenbezogene Token-/Korrektursummen fehlen; gemessene Tokens fehlgeschlagener Aufrufe werden ausgelassen. |
| Sicherheitsrelevante Arbeit behält angemessene unabhängige Reviews | Teilweise erfüllt | Review-/Gate-Pfad bleibt erhalten. Die Modellauswahl kann jedoch die ausdrücklich definierte Review-Mindeststufe unterschreiten. |
| Planerrolle, Anbieterwahl, überschaubare prüfbare Pakete, Bearbeitung/Freigabe, manueller Import | Teilweise erfüllt | Bedienelemente, Promptvorgaben, editierbarer Entwurf, Freigabe und Import vorhanden. Resume bindet die gespeicherte Entscheidung nicht vollständig; alte wartende Pläne verlieren Projektregeln. |

[major] src/aido/engine/learning.py:308 - Mock-Läufe verändern die Regeln für echte Modelle

`record_outcome()` unterscheidet nicht zwischen echten und simulierten Aufrufen. Es speichert den Anbieter und das Modell der Routingentscheidung statt des tatsächlich ausführenden Mock-Agenten; `learn()` verwendet diese Ergebnisse gemeinsam mit echten Ergebnissen. Sechs automatisch erfolgreiche Mock-Aufgaben können deshalb eine Absenkung für spätere echte Aufgaben auslösen. Das widerspricht dem Lernen aus belastbaren Qualitätsdaten; der Integrationstest erwartet dieses problematische Verhalten sogar ausdrücklich.

[major] src/aido/engine/routing.py:507 - Ersatzmodell kann die Sicherheits-Mindeststufe unterschreiten

Die Mindeststufe begrenzt lediglich die gewünschte Stufe. `_pick()` sucht anschließend auch beliebig darunter und prüft die tatsächlich gewählte Kombination nicht gegen den Mindestwert. Sind bei Claude nur noch Haiku-Modelle ausführbar, ergibt ein sensibles Review reproduzierbar `haiku/medium`, Stufe 1, obwohl `base_level()` dafür mindestens Stufe 3 verlangt. Hier müsste AIDO kontrolliert pausieren.

[major] src/aido/engine/learning.py:288 - Wiederholte Reviews umgehen die laufende Verfügbarkeitsprüfung

Ohne Aufgaben-Ausnahme wird die vorherige Reviewentscheidung sofort zurückgegeben. Nach dem ersten Review können Modell oder Effort im Katalog entfallen; trotzdem wird dieselbe Kombination erneut aufgerufen. Auch neue sensible Änderungspfade einer Korrektur werden vor dieser Rückgabe nicht mehr bewertet. Der vorhandene Test zum verschwindenden Modell deckt diesen Wiederholungspfad nicht ab.

[major] src/aido/engine/routing.py:417 - Korrekturen übernehmen Effort ungeprüft aus der Vergangenheit

Solange das vorherige Modell noch vorhanden ist, übernimmt der Korrekturpfad `previous.effort`, ohne dessen aktuelle Unterstützung zu prüfen. Reproduzierbar bleibt `high` erhalten, obwohl das Modell inzwischen nur `low/medium` anbietet. Ebenso ignoriert dieser Pfad eine inzwischen über die Aufgaben-API gesetzte manuelle Effort-Ausnahme `low`, wenn das Modell automatisch bleibt. Kompatibilität und aktuelle manuelle Vorgabe müssen auch bei Session-Fortsetzung gelten.

[major] src/aido/engine/learning.py:345 - Regelwechsel vergessen gescheiterte schwächere Stufen

Nach jeder Änderung lädt `learn()` ausschließlich Ergebnisse nach `last_outcome_id`. Dadurch kann `below_failed` frühere Fehlschläge der schwächeren Stufe nicht erkennen. Reproduzierbare Folge: vier Korrekturfälle auf Stufe 3 erhöhen auf 4; sechs Erfolge auf 4 senken wieder auf die bereits gescheiterte 3. Weitere Korrekturen erhöhen erneut, weitere Erfolge senken erneut. Die Rücknahme einer Absenkung verhindert dieses Pendeln nicht, weil anschließend auch ihre Evidenz aus dem Fenster fällt.

[major] src/aido/engine/learning.py:101 - Effort-Grenzen können jede Lernanpassung verhindern

Die Auswertung erwartet Ergebnisse auf der theoretischen Stufe `start + offset`, während Outcomes die tatsächlich gewählte Stufe speichern. Beispiel: Eine normale mittlere Aufgabe startet theoretisch auf 3; mit automatischem Effort-Limit `medium` läuft sie als Sonnet/medium auf Stufe 2. Selbst zehn aufeinanderfolgende Korrekturfälle erzeugen dann keine Erhöhung, weil `here` leer bleibt. Ein stärkeres Modell desselben Anbieters wäre weiterhin erlaubt, wird aber nie gelernt.

[major] src/aido/web/static/js/modelchoice.js:106 - Mehrere Modell-Ausschlüsse überschreiben einander

Die Checkbox-Handler verwenden das beim Rendern eingefangene `allowed`; Änderungen aktualisieren diesen Wert nicht und rendern die Grenzen nicht neu. Wer aus Haiku, Sonnet und Opus zuerst Haiku und danach Opus abwählt, speichert reproduzierbar `[haiku, sonnet]` statt `[sonnet]`. Die Oberfläche zeigt Haiku weiterhin abgewählt, die Automatik darf es dennoch verwenden. Außerdem bedeutet eine leere gespeicherte Auswahl wieder „alle Modelle“.

[major] src/aido/engine/planning.py:196 - Wartender Plan mischt gespeichertes Modell mit aktueller Anbieterrolle

Modell, Effort und Routingentscheidung werden beim Anlegen gespeichert; `_run()` erstellt den Agenten dagegen aus den aktuellen Projekteinstellungen. Wartet beispielsweise ein Codex-Plan auf sein Limit und wird die Planerrolle währenddessen auf Claude umgestellt, erhält beim Resume tatsächlich Claude den gespeicherten Modellnamen `gpt-6.1-sol`. Das wurde mit einem abgefangenen Planeraufruf bestätigt. Anbieter, Modell, Quotenprüfung und angezeigte Entscheidung müssen konsistent behandelt und vor dem Aufruf validiert werden.

[major] src/aido/engine/planning.py:193 - Alte wartende Pläne verlieren genehmigte Projektregeln

Vor dieser Änderung angelegte Pläne besitzen kein gefülltes `routing.project_rules`. Für solche Datensätze liefert der neue Ausdruck immer eine leere Zeichenfolge; zuvor wurden die Projektregeln aus den Einstellungen übergeben. Ein vor dem Update wegen eines Nutzungslimits wartender Plan läuft nach dem Update deshalb ohne seine genehmigten Planerregeln weiter. Eine Behandlung bestehender Datensätze fehlt.

[minor] src/aido/engine/learning.py:323 - Gemessener Verbrauch fehlgeschlagener Aufrufe fehlt im Episodentotal

Die Tokensumme berücksichtigt ausschließlich Aufrufe mit Status `done`. Verbraucht ein fehlgeschlagener Aufruf nachweislich 4.000 Tokens und sein erfolgreicher Wiederholungsaufruf 1.000, werden nur die 1.000 plus erfolgreiche Reviews ausgewiesen. Auch unbekannter Verbrauch eines fehlgeschlagenen Aufrufs macht die Summe nicht als unvollständig kenntlich. Damit ist die angezeigte Zahl kein verlässlicher Gesamtverbrauch der Aufgabe.

[minor] src/aido/web/static/js/task.js:191 - Geforderte Ergebniskennzahlen fehlen pro Aufgabe

Die Aufgabenansicht zeigt bei Agentenaufrufen Modell, Effort, Status und Dauer, verwendet deren vorhandene `usage` aber nicht. Auch `task.correction_rounds` wird nicht als Aufgabenkennzahl dargestellt. Nach einer abgeschlossenen Aufgabe mit bekannten Tokens und zwei Korrekturrunden fehlen damit genau die verlangten Verbrauchs- und Korrekturangaben; die aggregierte Lerntabelle ersetzt diese Aufgabenansicht nicht.

Die Tests prüfen die grundlegende Auswahl und Wilson-Rechnung sinnvoll, lassen aber die beschriebenen Wiederholungs-, Begrenzungs-, Historien- und GUI-Fälle offen. Zehn reine Routing-Testfunktionen bestanden bei direktem Aufruf; zusätzliche isolierte Python-/JS-Prüfungen bestätigten die genannten Fälle. Der gezielte pytest-Start scheiterte im Temp-Fixture vor der Testausführung. Keine vollständige Suite, kein Netzwerk und keine Änderungen an Repository-Dateien.