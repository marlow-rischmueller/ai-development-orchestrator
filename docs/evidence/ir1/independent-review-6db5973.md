Unabhängige IR-1-Nachprüfung vom 29.10.2026

**Entscheidung: APPROVED für exakt `6db597361683cd842f5f8c13821f75a3bc056b42`.**

1. **Prüfgegenstand und Grenzen**

   Tatsächlich geprüfter HEAD auf `fix/ir1-integration-gate`:
   `6db597361683cd842f5f8c13821f75a3bc056b42`.
   Vollständiger Unterschied zu `4890dbedbc0409c01061b29ba69ccc6c76f8d906`:
   acht Dateien, 532 hinzugefügte und 53 entfernte Zeilen. Vier Produktdateien,
   ein neues Testmodul und drei Dokumentationsdateien. Der einzige Code-/Testcommit
   ist `b4132741671d7e96d5eb9f0b81d4c2fb650283c2`; sein Nachfolger ändert nur Dokumentation.

   Gelesen wurden AGENTS.md, Produktspezifikation, Architektur, Sicherheitsregeln,
   aktueller Checkpoint/Handoff, SELF_DEVELOPMENT.md, IR-1-Nachweise sowie ursprünglicher
   Review und Reproduktionsskript. Untersucht wurden der gesamte neue Diff und die
   betroffenen Gate-, Scheduler-, Storage-, lokalen und GitHub-Abschlusszusammenhänge.
   Dies ist die unabhängige Nachprüfung der Korrektur, keine erneute Vollprüfung aller
   historischen Funktionen des Integrationskandidaten.

   Kandidat, Produktdateien, Regressionstests, Checkpoint und Handoff blieben unverändert.
   Neue Prüfskripte und Nachweise liegen ausschließlich ignoriert unter `.agent-output/`.
   Keine echten Modellaufrufe, kein echter GitHub-Merge, keine Änderung der stabilen
   Installation oder echter Benutzerdaten, kein Merge/Push im Entwicklungsrepository.

2. **Ursprünglicher Befund IR-1: behoben**

   Das unveränderte ursprüngliche Skript wurde erneut ausgeführt. Es endet jetzt
   erwartungsgemäß mit FinalizeError bereits bei `_verify_evidence()`, statt den lokalen
   Zielbranch zu verschieben. Weil dadurch sein zweiter Teil nicht mehr erreicht wird,
   prüft das zusätzliche unabhängige Skript beide Abschlusswege separat und fängt die
   erwarteten Ablehnungen ab. Es verwendet unverändert die ursprüngliche Funktion
   `legacy_review()`, die die migrationsgleichen NULL-Felder setzt.

   Auf beiden Wegen: reguläres Scheduler-Gate `blocked`, `_verify_evidence()` verweigert,
   `finalize_run()` beziehungsweise `GitHubService.merge()` verweigert; Ziel-main bleibt
   exakt auf dem vorherigen Commit. Vollständig fehlende Reviews werden ebenfalls
   abgewiesen. Die echten v4→v5-Migrationstests des neuen Testmoduls bestanden erneut.
   Ihre Eingabedaten sind synthetisch, die ausgeführte Migration ist die Produktmigration.

3. **Gemeinsame Sicherheitsbedingungen**

   `src/aido/engine/gate.py:37` enthält die aus dem Scheduler extrahierte eingefrorene
   Run-Policy. Die Entscheidungsregeln von `evaluate_gate()` wurden nicht gelockert.
   `scheduler.py:1630` und `finalize.py:108` rufen diese gemeinsame Policy auf;
   GitHub verwendet dieselbe Abschlussprüfung in `github.py:582`.

   Geprüft werden die vollständige SHA, Haupttest und Pflichtprüfungen, erlaubte
   angeforderte Prüfungen, Einstellungsversion, erforderliche Reviewerrolle und zulässige
   Harnesses nach Agentenmodus. Maßgeblich ist der jüngste relevante Review, nicht eine
   beliebige frühere Freigabe. Fehlende Coverage, fehlendes/negatives Kontextbekenntnis,
   benannter fehlender Kontext, blockierende Befunde und technische Reviewfehler
   autorisieren keine Übernahme. Eine spätere Ablehnung anderer SHAs/Einstellungsversionen
   oder anderer Rollen verdrängt die relevante Freigabe nicht. Mock-Nachweise zählen
   nicht im Real-Modus. Unterstützt ist weiterhin das bestehende single-review-Profil.

   Für laufende Tasks bleibt die wirkliche Taskbranchspitze verbindlich. Beim späteren
   Abschluss wird stattdessen das Git-Commitobjekt zu `integrated_sha` geprüft; ein
   bereinigter Taskbranch oder ein verändertes `head_sha` ersetzt diesen Stand nicht.
   Die Integrationsbranchspitze wird unabhängig gegen `run.integration_sha` geprüft.
   Es entstehen keine neuen Mergecommits oder ersatzweise freigegebenen Bäume.

   Beide endgültigen Abschlusswege behalten zusätzlich die bisherige strengere Bedingung,
   dass auch andere aufgezeichnete Prüfungen zuletzt bestanden sein müssen. Die zentrale
   Freigabepolicy ist einheitlich; GitHub behält darüber hinaus seine Remote-/PR-/CI-Gates.

   `finalize.py:142` prüft nun auch lokal die bisher für GitHub geprüften geerbten Runs:
   frühere noch einzubringende Arbeit unter den eigenen eingefrorenen Einstellungen,
   mit Anschluss an die Zielbasis. Bei neuem lokalem Zielbranch dient der vorhandene
   Basisbranch als Anker; fehlt er ebenfalls, wird verweigert. Es werden keine fehlenden
   historischen Nachweise aus dem abgeschlossenen Runstatus abgeleitet.

4. **Regressionen, Gegenproben und Qualität der 40 Tests**

   Kein neuer blockierender Befund, keine belegte neue Umgehung oder unbeabsichtigte
   Blockierung gültiger Abläufe im geprüften Umfang. Die neue Prüfung beseitigt die
   abweichende Freigabelogik an der Abschlussgrenze und behandelt keine spezielle SHA
   oder einzelne Form des ursprünglichen Reproduktionsbeispiels gesondert.

   Die 40 neuen parametrisierten Fälle prüfen beide Wege anhand tatsächlicher Zielrefs,
   negativer Review-/Testzustände, veränderter Projekteinstellungen, historischer Migration,
   bereinigter Taskbranches und geerbter Freigaben. Positive Kontrollen zeigen, dass eine
   vollständige Ersatzfreigabe denselben Stand wieder übernehmbar macht. Die SQL-Eingriffe
   konstruieren ausschließlich synthetische Alt-/Fehlerzustände. Die erlaubte Automation
   wird als Berechtigung geprüft und ersetzt die Evidenzprüfung nicht.

   Grenzen dieser 40 Fälle: jeweils einfache Ausgangsruns und eine zweistufige Erbkette;
   Fake-Agenten und FakeTestRunner sowie lokaler Bare-Transport mit FakeGh. Das ist kein
   Live-GitHub- oder Live-Modellnachweis. Die Tests sind für die deterministische
   Abschlussgrenze aussagekräftig; ich fand keine falsch positive Freigabe in ihren
   Assertions. Bestehende Tests wurden nicht geändert. Nur die 20 Remotevarianten tragen
   den neuen git_transport-Marker, keine lokalen Fälle wurden aus Auswahl A verschoben.

   Unabhängig ergänzt: je Weg 21 Gate-Gegenproben, ursprüngliche NULL-Manipulation,
   vollständig fehlende Reviews, eine Kette aus drei noch ungemergten Runs, Ablehnung
   wegen ungültiger Evidenz im ältesten Run, anschließende erfolgreiche Übernahme nach
   vollständiger Ersatzfreigabe und vorheriger Bereinigung aller Taskbranches. Zusätzlich
   bestehen beide positiven automatischen Übernahmen mit Haupttest, Pflichtprüfung und
   angeforderter Zusatzprüfung, deren Datensätze der normale Scheduler erzeugt hat.

   Fehlermeldungen nennen Task, SHA und konkreten Gategrund sowie die erforderliche
   erneute vollständige Prüfung. Kein neues Wiederaufnahmeverfahren für Altruns war
   Bestandteil der Korrektur. Keine allgemeine Bereinigung oder neue Funktion verlangt.

5. **Selbst ausgeführte Prüfungen**

   Windows-Host, Python 3.13.16 aus der vorhandenen venv, geprüfter HEAD 6db5973,
   temporäre Repositories/Daten und Fake-Agenten. Vor Beginn der Hostprüfungen zeigte die
   lesende Prozessabfrage keine Python-/AIDO-/uvicorn-Prozesse. Keine AIDO-Instanz wurde
   für diese Nachprüfung gestartet. Hostausführung ist kein neuer AIDO-Sandboxnachweis.

   - Original: `.venv/Scripts/python.exe .agent-output/independent-4890dbe-repro.py`
     → erwartete sichere Ablehnung mit FinalizeError, Exit 1 an der ersten Evidenzprüfung.
   - `.venv/Scripts/python.exe .agent-output/independent_ir1_extra.py`
     → alle Gegenproben und positiven Kontrollen bestanden, Exit 0.
   - `.venv/Scripts/python.exe -m pytest -q -p no:cacheprovider --basetemp=.r1 tests/test_integration_evidence.py tests/test_checks.py tests/test_engine.py tests/test_engine_expansion.py tests/test_review_context.py tests/test_github.py --junitxml=.agent-output/independent-ir1-targeted.xml`
     → **149 passed, 3 warnings, 391,47 s, Exit 0**; enthält alle 40 neuen Fälle.
   - Aktuelle Gesamtsammlung mit eigenem pytest-Plugin gegen JUnit abgeglichen:
     **747 Fälle**, exakt **536 in A / 211 in B**, Inventar und Markeraufteilung identisch.
   - Eigener Nachweisaudit: JUnit, Commit-/Codeidentität, Manifestrefs und Bundlehash bestanden.
   - `ruff check .` → All checks passed; `ruff format --check src tests`
     → 97 files already formatted; jeweils bestehende venv, Exit 0.
   - `git diff --check` und `git diff --check 4890dbe HEAD` → bestanden.

   Die drei Warnungen sind die bereits bekannten Starlette/httpx-Abkündigung und zweimal
   die Nicht-Sammlung der Datenklasse TestRecord. Kein Test übersprungen oder fehlgeschlagen
   im selbst ausgeführten Regressionslauf. Die ausschließlich selbst erzeugten Testordner
   wurden nach Prüfung ihrer absoluten Pfade entfernt. Historische Prüfstände bleiben erhalten.

6. **Gültigkeit der dokumentierten Gesamtsuite**

   A-JUnit: 536 Fälle = 508 bestanden + 28 Skips; B-JUnit: 211 bestanden.
   Keine Fehler/Failures, keine Überschneidung. Alle ursprünglichen 707 Fälle sind
   enthalten, genau 40 neue Fälle kommen hinzu. Separate Regression-JUnit: 40 bestanden.
   Die aktuelle unabhängige Sammlung bestätigt exakt diese Inventare und die A/B-Zuordnung.

   Zwischen b413274 und 6db5973 ändern sich weder src/tests noch pyproject.toml.
   Die dokumentierten **719 passed, 28 skipped** bleiben daher für den aktuellen
   Code-/Testbestand gültige Nachweise. Beide Auswahlen waren Hostläufe; die historische
   Prozessabfrage und die damalige Ausführung selbst wurden von dieser Sitzung nicht
   rückwirkend beobachtet. JUnit, Zeitfolge, Codeidentität und der eigene erneute
   Regressionslauf stützen die Zuordnung. Kein Grund für eine zusätzliche identische
   Vollwiederholung der unveränderten Bereiche festgestellt.

7. **Git-Integration und Sicherungen**

   4890dbe ist unmittelbare Basis des Codecommits; darüber liegt ausschließlich der
   Dokumentationscommit 6db5973. Alle zuvor übernommenen Entwicklungsbranchspitzen und
   der erfolgreiche Selbstentwicklungscommit 807fa8b bleiben Vorfahren. Es gibt keine
   unerwarteten Änderungen außerhalb der vier IR-1-Produktdateien, neuen Tests und Nachweise.

   `git rev-list --left-right --count main...HEAD` ergibt **0 89**. Fast-Forward ist
   weiterhin möglich. Lokales main, origin/main und live mit `git ls-remote --symref origin`
   abgefragtes GitHub-main stehen weiterhin auf
   `7f876b345ed52bf40d21e22df2c29cad9d489224`. Der alte Kandidatenbranch bleibt auf 4890dbe.

   Alle 24 im Abschlussmanifest benannten lokalen/Remote-Refs sind unverändert, darunter
   Backup-, Archiv- und Entwicklungsrefs. Die bestehenden beiden Bundles bestehen
   `git bundle verify`; das abschließende enthält weiterhin 27 Refs und vollständige
   Historie. Sein SHA256 ist unverändert
   `238c89e5c697c31662b966445e9a33ac693e466bb74b639d2a05c3c2d3b2ffb1`.
   `git fsck --full --no-reflogs`: Exit 0 ohne Meldungen.

8. **Entscheidung und vorgeschlagener nächster Schritt**

   **APPROVED: `6db597361683cd842f5f8c13821f75a3bc056b42` kann zur Übernahme nach main
   freigegeben werden.** IR-1 ist behoben. Keine blockierenden Beanstandungen und keine
   zusätzlichen allgemeinen Verbesserungsvorschläge in diesem begrenzten Nachreview.

   Zur separaten Bestätigung vorbereitet: lokales main und anschließend origin/main jeweils
   von `7f876b345ed52bf40d21e22df2c29cad9d489224` auf die freigegebene vollständige SHA
   fast-forwarden, danach normaler Push ohne Force. Vor Ausführung die Refs und den sauberen
   Arbeitsbaum erneut prüfen; bei abweichender Ausgangslage anhalten. Bestehende Backuprefs
   und Bundles erhalten. Nach Veröffentlichung wäre ein Rückweg additiv vorzubereiten,
   keine Erlaubnis zum Reset veröffentlichter Historie.

   Die unabhängige Reviewfreigabe ersetzt nicht die ausdrücklich verlangte Zustimmung
   für die main-Operationen. Noch keine dieser Operationen ausgeführt. Branchbereinigung,
   offizielles Release und Aktualisierung der stabilen Installation bleiben separat.

   Abschluss: Arbeitsbaum sauber, HEAD und Main-Referenzen unverändert, keine verbliebenen
   Python-/AIDO-/uvicorn-Prozesse nach den Prüfungen. Checkpoint/Handoff wurden wegen des
   ausdrücklich unveränderlichen Prüfkandidaten nicht editiert; dieser separate Bericht
   dokumentiert die neue Reviewentscheidung und den Zustimmungsbedarf.
