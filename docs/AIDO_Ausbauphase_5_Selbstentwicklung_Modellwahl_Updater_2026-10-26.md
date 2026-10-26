# AIDO – Ausbauphase 5: Eigenentwicklung, intelligente Agentenauswahl und sichere Updates

**Stand:** 26. Oktober 2026  
**Charakter:** Produkt- und Qualitätsanforderungen, keine vorgegebene technische Architektur.  
**Leitgedanke:** AIDO soll die eigene Codebasis über die normale GUI weiterentwickeln können, ohne die laufende stabile AIDO-Installation oder persönliche Daten zu gefährden. Für Planer, Worker und Reviewer gibt der Nutzer den Anbieter (Claude oder Codex) vor. Innerhalb dieses Anbieters kann er Modell und Effort selbst wählen oder AIDO eine begründete, zunehmend erfahrungsbasierte Auswahl treffen lassen. Eine aktualisierte AIDO-Version soll sich auf Knopfdruck aus einer vertrauenswürdigen Git-Quelle beziehen und installieren lassen; den Weg dorthin entwirft Claude eigenständig.

## 0. Ausgangslage und verpflichtende Bestandsaufnahme

- Berücksichtige `CLAUDE.md`, `IMPLEMENTATION_CHECKPOINT.md`, `docs/SESSION_HANDOFF.md`, `docs/SELF_DEVELOPMENT.md`, `docs/WINDOWS_ANLEITUNG.md`, die jüngsten Git-Commits und vorhandene Test-/Review-Nachweise. Die aktuellen Dateien und der Code haben Vorrang, falls ältere Übergaben nicht mehr stimmen.
- Laut Abschlussbericht der vorherigen Sitzung: `feat/phase4-github-selfdev` baut auf `133b1cc` auf; `main` blieb bei `7f876b3`. Ein echter GitHub-Demolauf mit Push, PR und manuellem Merge wurde erfolgreich ausgeführt, acht Fehler behoben. Tests: 557 auf Windows bestanden, 28 plattformspezifisch übersprungen; im isolierten Testteil 372 bestanden. Die nicht isolierten Tests benötigen teils Loopback/Git und ein sporadischer Fehler trat in einem von sechs Läufen auf. Diese Angaben zunächst anhand der tatsächlichen Repository-Daten verifizieren, nicht ungeprüft übernehmen.
- Arbeite nach eigenständiger Prüfung von Branch und Arbeitsbaum auf einem geeigneten **neuen Entwicklungsbranch**, der die abgeschlossenen Änderungen enthält. Kein unbeauftragter Merge nach `main`, kein Force-Push, kein Verlust uncommitteter Dateien. Vorhandene Implementierungen verbessern statt neu schreiben.
- Die zusätzliche WSL2-/Windows-Sandbox-/Docker-Einrichtung ist **nicht Teil dieser Sitzung**. Die vorhandenen Sicherheitsregeln bleiben aktiv. Insbesondere Codex nicht ohne belastbare Isolation als ausführenden Worker freischalten.

## 1. Vertrauenswürdige Projektregeln für Agenten

**Ziel:** Worker, Planer und Reviewer bekommen zuverlässige projektbezogene Vorgaben, ohne unkontrolliert Anweisungen aus beliebigen Repository-Dateien zu übernehmen.

- In der GUI pro Projekt **benutzerkontrollierte Projektregeln** anzeigen, bearbeiten und vor der Übermittlung prüfen können. Einschließlich klarer Unterscheidung zwischen explizit freigegebenen Anweisungen und lediglich zur Analyse eingelesenen Dateien (z. B. `CLAUDE.md`).
- Relevante Regeln sollen in allen entsprechenden Agentenaufrufen ankommen und hinsichtlich Priorität, Umfang und Sicherheit nachvollziehbar sein.
- Bestehende Regeln für Sandbox, Git, Tests und Geheimnisse dürfen durch Projekttext nicht umgangen werden.
- Testnachweis: derselbe kleine Kontrollauftrag mit/ohne freigegebene Projektrichtlinie führt zu nachweisbar unterschiedlichen, erklärbaren Agentenanweisungen; Review- und Korrekturaufrufe vergessen die Regel nicht.

## 2. Verlässliche Reviews großer Dateien und großer Änderungen

**Ausgangsproblem:** Laut Vorbericht werden Dateien über 60 KB bei der Bereitstellung für Codex gekürzt; u. a. `scheduler.py` und `storage/engine.py` waren betroffen.

- Keine **stillschweigende** Kürzung sicherheits- oder funktionsrelevanter Inhalte, die einen vollständigen Review vortäuscht.
- Claude entscheidet, ob gezielte Dateiausschnitte mit nachvollziehbarem Kontext, Nachladen, Modulaufteilung oder eine andere Lösung das beste Verhältnis aus korrekter Prüfung und Tokenverbrauch bietet.
- Reviewer müssen erkennen, welche Teile einer Änderung und ihrer relevanten Umgebung tatsächlich vorlagen. Falls vollständige Prüfung nicht gewährleistet werden kann, darf keine uneingeschränkte Freigabe erfolgen.
- Regressionstests speziell für große Dateien, große Diffs und geänderte Funktionen mit Abhängigkeiten außerhalb des ersten Ausschnitts.

## 3. Anbietergebundene, intelligente Modell- und Effort-Auswahl

**Ziel:** Für jede Rolle und Aufgabe den voraussichtlich zuverlässigsten **Gesamtaufwand pro erfolgreich abgeschlossener, getesteter und überprüfter Aufgabe** erreichen. Der **Anbieter wird immer vom Nutzer festgelegt**; die Automatik betrifft **ausschließlich die Modell- und Effort-Auswahl innerhalb dieses Anbieters**.

- Für Planer, Worker und Reviewer kann der Nutzer **Claude oder Codex als Anbieter** auswählen. Diese Zuordnung darf AIDO **nicht stillschweigend wechseln**, auch nicht bei Nutzungslimits, Fehlern oder Nichtverfügbarkeit. Benötigt die weitere Arbeit einen anderen Anbieter, muss AIDO die Aufgabe kontrolliert pausieren und eine ausdrücklich bestätigte Änderung ermöglichen.
- Innerhalb des gewählten Anbieters gibt es für **Modell und Effort** jeweils benutzerfreundliche Einstellungen: **automatisch** oder **manuell**. Angeboten beziehungsweise automatisch gewählt werden nur Modelle und Effort-Stufen, die in der tatsächlich angemeldeten CLI verfügbar und miteinander kompatibel sind. Manuelle Vorgaben, projektspezifische Grenzen und bewusste Ausnahmen je Aufgabe haben Vorrang.
- Die automatische Entscheidung berücksichtigt nachvollziehbar die Komplexität, das Risiko, die erforderlichen Fähigkeiten, den Kontextumfang, verfügbare Kontingente und die bisherigen tatsächlichen Ergebnisse ähnlicher Aufgaben. Stärkere Modelle sind sinnvoll, wenn sie Fehlversuche oder viele Korrekturrunden ersparen; vermeintliche Sparsamkeit darf nicht zu schlechteren Gesamtergebnissen führen.
- AIDO soll **aus den eigenen Entwicklungsverläufen lernen**: Wenn vergleichbare Aufgaben mit einem bestimmten Modell/Effort wiederholt Korrekturen benötigen oder scheitern, soll es seine zukünftigen Auswahlregeln **nachvollziehbar anpassen** und gegebenenfalls von Anfang an ein leistungsfähigeres Modell oder höheren Effort **desselben Anbieters** wählen. Umgekehrt darf es bei nachweisbar zuverlässig lösbaren einfachen Aufgaben effizientere Kombinationen bevorzugen.
- Lerneffekte beruhen auf nachvollziehbaren Qualitäts- und Verbrauchsdaten, nicht auf bloßen Vermutungen. Wenige Einzelfälle dürfen nicht zu unbegründeten Gewissheiten führen. Änderungen an Auswahlregeln sowie deren Gründe und Wirkungen sind erkennbar, überprüfbar und bei Bedarf vom Nutzer korrigierbar oder zurücksetzbar. Claude soll selbst entscheiden, wie diese Anpassung ohne unnötige zusätzliche KI-Aufrufe erfolgt.
- Pro Aufgabe in der GUI nachvollziehbar anzeigen, **welcher vom Nutzer vorgegebene Anbieter**, welches Modell und welcher Effort eingesetzt wurden, ob die Wahl automatisch oder manuell erfolgte und **warum**. Nach Abschluss auch tatsächliche Korrekturschleifen, Erfolg/Misserfolg und soweit verlässlich verfügbar den Token-/Kontingentverbrauch auswerten. Fehlende Messwerte nicht erfinden.
- Sicherheits-, Git-, Sandbox- und Wiederherstellungsaufgaben benötigen angemessene unabhängige Reviews. Automatische Effizienzoptimierung darf weder Sicherheitsanforderungen noch verbindliche Reviews unterlaufen.
- Agenten sollen mit gezielt benötigten Dateien und angemessen begrenzten Aufträgen arbeiten; die sinnvolle Aufgabengröße muss Kontextkosten **und** zusätzlichen Koordinations-/Reviewaufwand berücksichtigen.

## 4. Verbesserter KI-Planer und sinnvoll kleine Aufgaben

- Der KI-Planer ist eine eigene auswählbare Rolle. Im Bereich **„Planen & Importieren“** wählt der Nutzer ausdrücklich **Claude oder Codex** als Anbieter. **Nur Modell und Effort** dürfen innerhalb dieses Anbieters automatisch ausgewählt werden; eine manuelle Auswahl verfügbarer kompatibler Kombinationen bleibt möglich. Prüfe zunächst die vorhandene Umsetzung und ergänze gezielt, was für eine verständliche, tatsächlich funktionierende Bedienung noch fehlt.
- Aus natürlichsprachlichen Anforderungen konkrete, kleine bis mittelgroße, eigenständig test- und reviewbare Arbeitspakete erzeugen. Jede Aufgabe soll mindestens Ziel, relevante Akzeptanzkriterien und nötige Abhängigkeiten enthalten.
- Aufgaben so schneiden, dass Worker nicht über lange Zeit unnötig riesige Kontextfenster benötigen. Eine zu feine Zerlegung vermeiden, wenn Kontextaufbau, Koordination und zusätzliche Reviews mehr Kontingent verbrauchen als sie einsparen.
- Agenten sollen Dateien **nur bei Bedarf und möglichst gezielt** einlesen; vollständige Repository-Dumps sind kein Standard. Relevante, ausdrücklich freigegebene Projektregeln werden zuverlässig übergeben.
- Planentwürfe bleiben editierbar und benötigen vor der Übernahme die bisherige Nutzerfreigabe. Der **manuelle Backlog-Import** samt verständlicher Markdown-/JSON-Vorlagen, Vorschau und Validierung bleibt erhalten.

## 5. Sporadischen Testfehler untersuchen; überprüfbare Testqualität

- Ursache des bisherigen einzelnen Fehlschlags in Testumgebung B nach Möglichkeit durch reproduzierbare Wiederholungen mit Testidentität, Logs und Umgebungsinformationen eingrenzen. Keine Tests stillschweigend ausschließen oder Fehlschläge als Erfolg umdeuten.
- Die Trennung zwischen Sandbox-geeigneten Tests (A) und hostgebundenen Tests (B) erhalten, aber ihren jeweiligen Schutzbedarf erklären. Hosttests sind **nicht automatisch sicher**, bloß weil sie notwendig sind.
- Unnötige Hänger durch endliche Timeouts und diagnostische Meldungen verhindern. Bei unklaren sporadischen Fehlern ehrlich dokumentieren, was nachgewiesen ist und was nicht.
- Alle für die Freigabe einer neuen stabilen AIDO-Version notwendigen Testgates festlegen, einschließlich Testumgebung B; ohne erfüllte Gates keine automatische Freigabe.

## 6. AIDO entwickelt AIDO: erste echte, kontrollierte Eigenentwicklung

**Angestrebte Nutzererfahrung:** Eine stabile AIDO-Installation öffnen → das AIDO-Entwicklungsrepository wie jedes andere Projekt registrieren → Anforderungen eingeben/importieren → planen → Worktree/Branch anlegen → Worker/Test/Review/Korrektur/Integration → Ergebnis prüfen.

- Stabile **laufende Anwendung** und bearbeitetes **Entwicklungsrepository** müssen getrennt bleiben – insbesondere Quellcode, virtuelle Python-Umgebung, Konfiguration und AIDO-Datenbank. Kein versehentliches Upgrade des gerade laufenden Servers durch einen Worker.
- Claude soll die einfachste wartbare Installation/Einrichtung ohne Adminrechte prüfen und umsetzen, sofern keine sicherheitsrelevante Entscheidung des Nutzers erforderlich wird.
- Arbeite zuerst die tatsächlichen Blocker ab. Danach **einen kleinen, reversiblen echten Entwicklungsdurchlauf über die AIDO-GUI** am eigenen AIDO-Projekt anstreben (Task → Worker → Tests → unabhängiger Reviewer → Integrationsbranch), ohne `main` zu ändern und ohne die stabile Instanz zu aktualisieren. Falls Sicherheits-/Testgates noch fehlen, nicht erzwingen, sondern konkreten Blocker und nächste Schritte dokumentieren.
- Relevante Testbefehle, Projektregeln und Review-Zugriffe sollen im UI konfigurierbar sein. Keine überbreiten lokalen Test-/Shell-Rechte stillschweigend freigeben.

## 7. AIDO per Knopfdruck aus Git aktualisieren

**Produktziel, keine technische Vorgabe:** In der laufenden AIDO-Oberfläche möchte der Nutzer sehen können, dass eine **neuere Version aus einer festgelegten, vertrauenswürdigen Git-Quelle** verfügbar ist. Mit einem verständlichen Knopfdruck soll AIDO diese Version **selbstständig aus Git herunterladen und installieren**, sodass anschließend die aktualisierte Anwendung nutzbar ist – ohne dass der Nutzer Git-, Python-, Umgebungs- oder Neustartbefehle manuell ausführen muss.

Die Lösung und ihr technischer Ablauf sind **vollständig Claudes Architekturentscheidung**. Die folgenden Punkte beschreiben ausschließlich erwartetes Verhalten und Qualität:

- Die GUI zeigt verständlich **installierten Stand**, **verfügbare neuere Version**, Quelle und wesentliche Änderungen. Nur ein vom Nutzer bzw. vom vertrauenswürdigen Freigabeprozess **freigegebener, überprüfbarer Stand** darf als reguläres Update angeboten werden, nicht beliebiger ungeprüfter Entwicklungsstand.
- Ein expliziter Button startet nach verständlicher Bestätigung den vollständigen Updatevorgang bis zur wieder nutzbaren neuen AIDO-Version. Der Fortschritt und etwaige Probleme werden verständlich angezeigt.
- Bestehende **Benutzerdaten, Projekte, Aufgaben, Einstellungen und Zugangsdaten** bleiben geschützt. Laufende Entwicklungsaufträge werden nicht unbemerkt beschädigt oder verworfen.
- Schlägt das Update fehl oder funktioniert die neue Version nicht, muss AIDO einen **sicheren und verständlichen Wiederherstellungsweg zur zuvor funktionsfähigen Version** anbieten. Soweit eine verlustfreie Wiederherstellung nicht gewährleistet werden kann, muss der Vorgang vorher erkennbar gestoppt oder eine bewusste Entscheidung eingeholt werden.
- Das Update der installierten Anwendung ist klar von der **Entwicklung und Git-Integration des AIDO-Repositorys** getrennt. Kein unbeauftragter Merge nach `main`, keine kostenpflichtigen Dienste, keine stillschweigende Installation nicht freigegebener Komponenten.
- Akzeptanz: Die Bedienung eines Updates von einer stabilen Testinstallation auf eine freigegebene neuere Testversion **aus Git** sowie mindestens ein Fehlschlag-/Wiederherstellungsszenario nachvollziehbar testen; klar zwischen real erprobt und simuliert unterscheiden.

**Wichtig:** Keine Implementierungsdetails wie ein bestimmter Installer, Prozess-, Kopier-, Migrations-, Branch- oder Update-Mechanismus werden vorgegeben. Claude soll geeignete Alternativen bewerten und selbst die robusteste wartbare Lösung entwickeln.

## 8. Unabhängige Reviews und Abschlussqualität

- Nach jedem abgeschlossenen **Feature** (nicht jedem Commit) selbst testen und einen unabhängigen **Codex-Review**, möglichst GPT-6.1-Sol mit High Effort sofern mit dem vorhandenen Plus-Login tatsächlich verfügbar, gegen die einschlägigen Anforderungen durchführen. Maximal zwei gezielte Korrekturrunden; möglichst Diff-orientierte Nachprüfung und kein unnötiges mehrfaches Prüfen desselben Commits.
- Vor dem Abschlussbericht zusätzlich ein unabhängiges, zusammenhängendes **Gesamtreview** der Ausbauphase und der wichtigsten Integrationsrisiken. Ergebnisse und danach behobene Mängel klar zuordnen; fehlende Review-Freigaben nicht als bestanden kennzeichnen.
- Tests und Reviews dürfen nur mit den bestehenden Claude-Pro-/ChatGPT-Plus-Abonnementzugängen erfolgen. Keine bezahlten API-/Cloud-Dienste oder zusätzliche Kosten.
- Sicherheit: keine Installation von WSL2, Docker oder Windows Sandbox ohne neue Freigabe; keine Änderung der Windows-Sicherheitseinstellungen, kein Force-Push, kein Push/PR aus Versehen auf fremden Repositories, kein Merge auf AIDOs `main` ohne ausdrückliche Genehmigung.
- Während der Abwesenheit selbstständig an unabhängigen Aufgaben weiterarbeiten, falls ein einzelner Punkt Freigabe oder zusätzliche Installationen benötigt. Regelmäßig sichere Git-Commits auf dem eigenen Branch erstellen und nach Möglichkeit pushen.

## 9. Gewünschter Abschlussbericht und Erfolgskriterien

Ein verständlicher Abschlussbericht soll enthalten:

1. **Featurestatus** je Abschnitt: tatsächlich implementiert / echt getestet / simuliert / noch offen.
2. Ergebnis des **echten kleinen Selbstentwicklungsruns** mit stabiler AIDO-Instanz oder präzise dokumentierter Blocker.
3. Vorführbares **Ein-Klick-Update aus Git** auf eine geprüfte neuere Testversion einschließlich verständlichem Wiederherstellungsweg oder konkret benannten offenen Voraussetzungen.
4. Für Planer/Worker/Reviewer belegte **benutzerbestimmte Anbieter**, automatische oder manuelle **Modell-/Effortwahl innerhalb des Anbieters**, dokumentierte Routinggründe und nachweisbare (oder noch nicht messbare) lernende Regelanpassungen.
5. Erkenntnisse zum sporadischen Testfehler; Test A/B, Laufzeiten und Regressionsergebnisse.
6. Ergebnisse aller unabhängigen Feature-Reviews und des Abschlussreviews, einschließlich noch nicht freigegebener Korrekturen.
7. Git-Branch, Commits, Remote-Status, Bestätigung, dass AIDOs `main` unangetastet blieb; kurze Bedienanleitung und ggf. klar markierte notwendige Nutzerentscheidungen.

**Priorisierung:** Nach Bestandsaufnahme zuerst Projektregeln und Reviewer-Vollständigkeit absichern, dann Modell-Routing und Planer vervollständigen. Parallel den flüchtigen Testfehler eingrenzen und die stabile Entwicklungsumgebung vorbereiten. Die GUI-Updatefunktion und den ersten Selbstentwicklungsnachweis so entwickeln, dass sie auf diesen Sicherheits- und Testvoraussetzungen aufbauen. Bei begrenztem Kontingent überprüfbare End-to-End-Funktion vor oberflächlich vielen Features priorisieren.
