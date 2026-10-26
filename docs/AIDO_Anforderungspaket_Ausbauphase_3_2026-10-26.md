# AIDO – Anforderungspaket für die nächste autonome Ausbauphase

**Stand:** 26. Oktober 2026  
**Dokumenttyp:** Produktziele, funktionale Anforderungen, Grenzen und überprüfbare Abnahmekriterien. **Keine vorgegebene technische Implementierung.**  
**Geltung:** Ergänzt die bestehenden AIDO-Produktanforderungen. Bei Widersprüchen sind die hier ausdrücklich aktualisierten Prioritäten maßgeblich. Bestehende Sicherheitsgrenzen bleiben erhalten.

## 1. Ausgangslage und Gesamtziel

AIDO ist bereits eine lokale Entwicklungszentrale für Windows 11 mit regelbasierter Koordination, einer deutschsprachigen GUI mit Kanban-Ansicht, KI-Planer, Aufgabenimport, Claude-/Codex-Rollen, unabhängigen Reviews, Tests und begrenzten Korrekturschleifen. Reale Testläufe haben die sequenzielle Abarbeitung abhängiger Aufgaben und die automatische Korrektur einer Reviewer-Beanstandung gezeigt. Bei der Weiterentwicklung sollen **funktionierende Teile erhalten**, nicht erneut entwickelt werden.

Der bisherige Entwicklungsstand liegt nach dem letzten Benutzerbericht auf **`feat/autonomous-orchestrator`**, mit dem Übergabedokument **`docs/SESSION_HANDOFF.md`** (zuletzt genannte Commits `1720824` und `599a189`); `main` soll unverändert sein. **Prüfe den aktuellen Git-Stand selbst; diese Angaben sind Orientierung, nicht Ersatz für die Prüfung des tatsächlichen Repositories.** Beachte zudem `CLAUDE.md`, `IMPLEMENTATION_CHECKPOINT.md` und vorhandene Nachweise.

**Hauptziel:** AIDO soll mit den vorhandenen Claude-Pro- und ChatGPT-Plus-Abonnements auf einem Windows-Rechner möglichst viele **korrekt implementierte, geprüfte und integrierte** Arbeitspakete eigenständig erledigen – auch bei Nutzungslimits, Prozessunterbrechungen und vorübergehenden Fehlern. Ein Nutzer muss den aktuellen Stand schnell erfassen und bei notwendigen Entscheidungen gezielt eingreifen können.

**Effizienzgrundsatz:** *So viele Modell-Tokens und Agentenaufrufe wie zur hochwertigen Entwicklung nötig, aber so wenige wie möglich.* Qualität, Sicherheit und Nachprüfbarkeit dürfen nicht zugunsten niedriger Tokenzahlen wegoptimiert werden. Entscheidend ist der Ressourcenverbrauch **pro erfolgreich abgeschlossenem Arbeitspaket**, nicht pro einzelnem Modellaufruf.

**Arbeitsmodus:** Untersuche sinnvolle Lösungsalternativen selbst, entscheide begründet und implementiere die geeignete Lösung. Dieses Dokument schreibt keine Bibliothek, Agentenanzahl, Prozesse, Datenstruktur, Sandbox-Technik oder Git-Implementierung vor.

## 2. Verbindliche Reihenfolge für diese Ausbauphase

**Phase 0 – Zuerst, solange der Nutzer erreichbar ist:** Windows-Isolation bewerten und – falls zusätzliche Software/Windows-Funktionen erforderlich oder deutlich sinnvoll sind – eine konkrete, kurze Installations- und Entscheidungsanfrage stellen. Mit ausdrücklicher Zustimmung den Nutzer bei der Einrichtung begleiten und die gewählte Lösung testen. **Keine administrative Installation oder Windows-Sicherheitsänderung ohne Freigabe.**

**Anschließend ohne ständige Rückfragen:**

1. Zuverlässige Limit-Vorsorge, Checkpoints und automatische Wiederaufnahme für Claude und Codex.
2. Unabhängige, sichere Testverifikation und sinnvolle reviewerinitiierte Zusatztests.
3. Optionale GitHub-Anbindung: Push, Pull Requests, Review-Nachvollziehbarkeit und kontrollierte Merges.
4. Tokeneffiziente Entwicklung und messbare Effizienz; Qualität von Aufgabenplänen und Arbeitspaketen.
5. Sichere Projekt-Checkpoints, Wiederherstellung und kontrollierte technische Fehlerbehandlung.
6. Verständliche Tages-/Nachtberichte sowie portable, datensparsame Projektübergaben.
7. Voraussetzungen für die spätere Weiterentwicklung von AIDO **durch AIDO selbst** weiter verbessern bzw. nachweisen.

Ordne notwendige technische Vorarbeiten selbst ein. Wenn eine Sandbox-Entscheidung noch auf Zustimmung wartet, darfst du an **davon unabhängigen, sicheren Aufgaben** weiterarbeiten. Blockierte Teile ehrlich kennzeichnen; keine unsichere Ausweichlösung als erledigt darstellen.

**Nicht Teil dieser Ausbauphase:** Windows-Autostart als eigenständiges Feature (ausdrücklich zurückgestellt), eigenständige neue Projektprofil-Bibliothek, breite macOS-/Linux-Sandbox-Unterstützung und aufwendige Parallelisierung mehrerer Worker. Bereits vorhandene Funktionen bleiben unbeschädigt. Optionale Remote-Zwischenstandsicherung ist Bestandteil der GitHub-Anforderung, kein separates Großprojekt.

## 3. Phase 0 – Windows-Sandbox zuerst prüfen und die Nutzerentscheidung einholen

### Gewünschtes Ergebnis

- Bewerte die derzeitige Isolation und ihre nachgewiesenen Grenzen für **Claude als Worker**, **Codex als Worker**, **Reviewer**, Testläufe und andere vom Agenten gestartete Prozesse.
- Prüfe unter Berücksichtigung des tatsächlichen Windows-Rechners geeignete Wege zu einer stärkeren, praxistauglichen Isolation, etwa Windows Sandbox, Docker/Container, WSL2 oder eine andere geeignete Lösung. Wähle diejenige Lösung, die für AIDOs tatsächliche Aufgaben das beste Verhältnis aus Sicherheit, Funktionalität, Bedienbarkeit und laufendem Aufwand bietet.
- Insbesondere soll geprüft werden, **ob Codex als Worker damit sicher ermöglicht werden kann**, ohne dass persönlichen Dateien, Anmeldedaten oder ungeschützten Host-Diensten Zugriff gewährt wird. Eine zusätzliche Sandbox ist nur sinnvoll, wenn sie die relevanten Probleme tatsächlich adressiert.
- Stelle dem Nutzer **vor einer erforderlichen Installation** eine verständliche Empfehlung bereit: bevorzugte Option, begründeter Nutzen, Grenzen/Restrisiken, benötigte Voraussetzungen und Rechte, mögliche Windows-Neustarts, Alternativen, Auswirkungen auf bestehende Logins und Daten sowie klarer nächster Schritt.
- Bei Zustimmung: begleite die Installation bzw. Aktivierung, soweit erforderlich, und prüfe danach die tatsächliche Wirksamkeit. Bei Ablehnung oder fehlenden Voraussetzungen: vorhandenes sicheres Verhalten erhalten und Einschränkungen in der GUI kenntlich machen.
- Unsichere Tests oder Projektcode dürfen keine persönlichen Dateien, Tokens, Kennwörter oder ungeschützten lokalen Dienste erhalten. Verschaffe isolierten Agenten keine Zugangsdaten als vermeintliche Vereinfachung.
- **Windows 11 hat Priorität.** Andere Betriebssysteme können später folgen.

### Abnahme

Ein verständlicher Vergleich und eine begründete Empfehlung liegen vor. Für tatsächlich eingerichtete Isolation gibt es nachvollziehbare Prüfungen der Datei-, Schreib-, Netzwerk-, Geheimnis- und Prozessgrenzen sowie eine ehrliche Beschreibung verbleibender Risiken. Eine nicht verifizierte Kombination bleibt gesperrt oder sichtbar eingeschränkt.

## 4. Kontingente schonen: vorzeitig anhalten und nach Reset selbständig fortsetzen

### Gewünschtes Verhalten

- Für **Claude und Codex** sowie alle relevanten Abonnementfenster (insbesondere kurze Sitzungs-/Fünf-Stunden- und Wochenlimits) kann der Nutzer eine **vorsorgliche Pausenschwelle einstellen; Standard 90 %**.
- Wird die verlässlich gemessene Schwelle eines benötigten Zugangs erreicht, **pausiert AIDO den laufenden Entwicklungsdurchlauf einschließlich seiner betroffenen aktiven Arbeitsschritte an sicheren Punkten**, statt neue Modellaufrufe zu beginnen. Alle offenen Aufgaben sollen nachvollziehbar gesichert sein. Eine laufende Werkzeugaktion darf nicht rücksichtslos mitten in einer schreibenden Operation abgebrochen werden.
- Soweit technisch möglich sollen Code, nicht committete Änderungen, Git-Stand, Planung, Reviews, Testnachweise, Agentensitzungsinformationen, Korrekturrunden und ausstehende Eingaben erhalten bleiben. Checkpoints sollen möglichst **ohne zusätzlichen KI-Verbrauch** entstehen, damit das Restkontingent nicht beim Speichern aufgebraucht wird.
- AIDO zeigt an, **welcher Anbieter und welches Limit** die Pause verursacht hat, wie zuverlässig die Auslastung bzw. Resetzeit bekannt ist und **wann** und **unter welchen Bedingungen** die Fortsetzung vorgesehen ist.
- **Echte Anbieter-Auslastung darf nicht aus Kontextfensterprozent oder geschätzten Tokenzahlen vorgetäuscht werden.** Prüfe, welche Informationen die CLIs legitim und zuverlässig bereitstellen. Falls ein Anbieter keine verlässlichen Prozentwerte liefert, zeige „nicht verfügbar“ statt einer erfundenen 90-%-Anzeige und verwende sichere, sparsame Checkpoints plus Reaktion auf echte Limitmeldungen.
- Nach Rücksetzung eines Limits soll AIDO **kurz danach und ohne Benutzerintervention** im vorherigen Projekt- und Aufgabenzustand weiterarbeiten, wenn die Voraussetzungen wieder erfüllt sind. Unbekannte Resetzeit oder weiter bestehende Sperre dürfen nicht zu dauernden sinnlosen Modellversuchen führen.
- Bereits erfolgreich erledigte Schritte werden nicht unnötig wiederholt. Wo die ursprüngliche KI-Sitzung nicht fortsetzbar ist, darf der neue Aufruf nur mit dem tatsächlich gesicherten Stand weiterarbeiten. **Alte Review- und Testfreigaben gelten nicht für neue Commits.**
- Auch nach einem **AIDO-Prozessneustart** soll das gespeicherte Warten bzw. die Arbeit ohne Dubletten fortsetzbar sein, sofern der Dienst wieder gestartet wird. **Automatischer Windows-Start wird nicht verlangt.**
- Die Grenzen des Nutzers haben Vorrang: manuelles Pausieren, Stoppen, fehlende Freigaben, geschlossene Nachtfenster, Maximallaufzeit, Sicherheitsblockaden und abgelaufene Authentifizierung dürfen nicht automatisch übergangen werden.
- Kein Wechsel zu kostenpflichtiger API, Extra Usage oder anderem Modell allein zum Überbrücken des Limits. Keine künstliche Ausschöpfung der Nutzerkontingente zum Testen.

### Abnahme

Nachweis mit realistischen Simulationen für 89/90/95 %, unbekannte Auslastung, Resetzeiten, fünfstündige und wöchentliche Fenster, Claude- und Codex-Limits, Unterbrechung während Implementierung/Review/Korrektur/Planung, Neustart, manuelle Stopps und doppelte Ereignisse. Ein **echter** Limitfall wird erst als echt bestanden dokumentiert, wenn er natürlich aufgetreten ist.

## 5. Qualitätskontrolle: unabhängige Tests und sinnvolle zusätzliche Reviewer-Prüfung

- AIDO führt die konfigurierten Tests zuverlässig und sicher **unabhängig von Behauptungen des implementierenden KI-Agenten** aus. Ein Testergebnis ist eindeutig der geprüften Codeversion/Commit-SHA zugeordnet.
- Der Reviewer erhält relevante Änderungen und vertrauenswürdige Testergebnisse, kann bei berechtigten Zweifeln **gezielte weitere Tests anfordern** und deren tatsächliches Ergebnis beurteilen. Prüfe, ob ein zusätzliches unabhängiges Ausführen bestehender Tests einen Qualitätsgewinn liefert, ohne blind jedes Testpaket mehrfach zu starten.
- Wenn keine fachliche Modellentscheidung nötig ist, kostet das **Ausführen von Tests nur lokale Rechenzeit**, keinen zusätzlichen Modellaufruf. Längere Testausgaben sollen gezielt zusammengefasst bzw. bei Bedarf aufgeklappt werden, ohne Fehler zu verschweigen.
- Fehlende, veraltete, fehlgeschlagene oder unsicher ausgeführte Tests sowie offene relevante Reviewer-Befunde blockieren eine Freigabe. Review und automatische Korrektur bleiben auf **höchstens zwei Runden standardmäßig, höchstens drei konfigurierbar** begrenzt.
- Bei gleichem Anbieter als Entwickler und Reviewer ist die geringere Unabhängigkeit transparent. Unnötige Review-Wiederholungen vermeiden.

## 6. GitHub als optionale Erweiterung der funktionierenden lokalen Git-Arbeit

- Die vorhandene **lokale** Entwicklung mit Aufgabenbranches und Integrationsbranch muss weiterhin ohne GitHub funktionieren.
- Nutzer können aus der GUI **ohne KI-Agentenaufruf** kontrolliert pushen, Remote-Status prüfen, bei Bedarf einen Pull Request anlegen/aktualisieren, Änderungen ansehen und einen zulässigen Merge auslösen. Die Anwendung zeigt Ziel-Repository, Quell- und Zielbranch sowie mögliche Folgen klar an.
- AIDO soll selbst evaluieren, wann ein PR pro Arbeitspaket, ein PR pro integriertem Entwicklungsdurchlauf oder zunächst kein PR sinnvoll ist. Vermeide unnötige PRs und Remote-Aktionen.
- Sichere optionale automatische Pushes/PRs sind für freigegebene Projekte denkbar, aber niemals unbemerkt und ohne nachvollziehbares Opt-in. Remote-Sicherung soll die Produktivität verbessern, nicht jede lokale Aufgabe zwangsläufig mit GitHub verkoppeln.
- Reviews, Diskussionen, Testergebnisse und Merge-Freigaben müssen dem **tatsächlichen aktuellen Commit** zugeordnet sein; veraltete Freigaben, Rechte-/Netzwerkfehler und offene Beanstandungen dürfen nicht zu automatischen Merges führen.
- Remote-Aktionen dürfen keine Zugangstokens an unsichere Agentenprozesse oder Test-Sandboxes weitergeben. Ein lokaler technischer Ablauf soll keine modellbasierten Aufrufe für reine Git-/GitHub-Operationen erfordern.
- `main` bleibt standardmäßig geschützt: Merges nur mit Benutzerbestätigung; optionale projektweise automatische Merges nur bei ausdrücklich erteiltem Opt-in und tatsächlich erzwungenen Qualitätsbedingungen. Kein Force-Push oder destruktives Branch-Löschen ohne Freigabe.

## 7. Entwicklungseffizienz: kleine Arbeitspakete, wenig Kontext, hohe Trefferquote (Vorschlag 13)

**Erfolg wird an fertigen, geprüften Aufgaben gemessen, nicht an möglichst wenigen Tokens für einen einzelnen Antworttext.**

- Planer und Worker sollen bevorzugt **kleine, klar abgegrenzte Arbeitspakete** mit prüfbaren Akzeptanzkriterien bearbeiten. Aufgabengröße soll ausreichend sein, um sinnvoll Fortschritt zu erzielen, aber keine unnötig großen Kontextfenster oder zahlreiche Nachbesserungen hervorrufen.
- Agenten sollen **Dateien, Logs und Repository-Kontext gezielt und nur soweit nötig** einlesen. Großflächiges wiederholtes Einlesen, immer wieder dieselbe komplette Historie, redundante Agentenstarts und mehrfache Prüfungen unveränderter Commits sollen vermieden werden. Die Methode legt Claude selbst fest.
- Nutze passende Modelle und Effort-Stufen gemäß tatsächlicher Schwierigkeit, Verfügbarkeit und Qualitätsbedarf; keine automatischen Qualitätseinbußen oder stillen Modellwechsel. Vermeide einen zusätzlichen Agenten nur zur Koordination, wenn die regelbasierte Steuerung genügt.
- Review-Befunde bündeln; auf **eine konsolidierte Korrekturrunde** pro Codeversion hinwirken; bereits vorhandene Test- und Reviewnachweise wiederverwenden, solange sie für genau den aktuellen Stand gültig sind.
- Zeige nachvollziehbare Kennzahlen: Kontingent-/Tokenverbrauch (soweit verfügbar), cachebezogene Werte mit korrekter Einordnung, Aufgabenabschlussquote, Zeit je abgeschlossenem Paket, Erstfreigabequote, Korrekturrunden, blockierte Aufträge und Gründe. Keine Scheingenauigkeit oder verlässliche Quoten aus unvollständigen Daten behaupten.
- Prüfe, ob neue Optimierungen tatsächlich die **Gesamteffizienz** verbessern; behalte eine funktionierende, einfachere Lösung bei, wenn eine komplexere keine messbaren Vorteile bringt.

## 8. Aufgabenplanung vor dem Start verbessern (Vorschlag 14)

- **Bestehenden KI-Planer und Backlog-Import erhalten**, nicht nochmals neu bauen.
- Aus einer schriftlichen Softwarebeschreibung soll AIDO kleine, konkrete, priorisierte und **überprüfbare Arbeitspakete** mit verständlichen Abhängigkeiten erzeugen können.
- Vor der Ausführung sollen zu große, doppelte, widersprüchliche, unklare oder schlecht testbare Aufgaben deutlich erkennbar sein. Wo möglich ohne KI prüfen; bei echter fachlicher Unklarheit gezielt nachfragen, statt komplette Pläne mehrfach neu zu erzeugen.
- Der Nutzer kann Planentwürfe bearbeiten, Aufgaben hinzufügen/entfernen und Vorschau sowie Abhängigkeiten prüfen. Für den manuellen Backlog-Import gibt es **herunterladbare, korrekte und verständliche Vorlagen** inklusive Fehlererklärungen und Vorschau.
- Verhindere unbedachten Start großer oder fachlich unzureichend definierter Pakete, ohne den Nutzer durch unnötige Pflichtdialoge aufzuhalten.

## 9. Sichere Projekt-Checkpoints und Wiederherstellung (Vorschlag 15)

- Der Nutzer kann den letzten erfolgreich **geprüften** Projektstand sowie frühere aussagekräftige Checkpoints erkennen.
- Bei Unterbrechung, beschädigtem Entwicklungsstand oder fehlgeschlagener Integration soll eine verständliche, kontrollierte und möglichst verlustfreie Wiederherstellung möglich sein.
- Vor riskanteren Integrations- oder Versionswechseln sind Zustand und Folgen transparent. Uncommittete Nutzeränderungen dürfen nicht stillschweigend verloren gehen.
- Code-Stand, Projekt-/Run-Zustand und Review-/Testnachweise sollen nach einer Wiederherstellung **zueinander passen**. Das Zurücksetzen einzelner Git-Dateien ohne Anpassung des AIDO-Zustands genügt nicht.
- Potenziell destruktive Wiederherstellungen benötigen eine klare Vorschau und eine ausdrückliche Bestätigung.

## 10. Kontrollierte technische Selbstheilung (Vorschlag 16)

- AIDO erkennt typische technische Unterbrechungen, etwa abgebrochene Agentenprozesse, unterbrochene Git-Operationen, kurzzeitige Netzwerkausfälle oder Neustart des Dienstes.
- Sicher wiederholbare technische Schritte dürfen **mit begrenzten Wiederholungen** ohne KI-Einsatz fortgesetzt werden. Technische Wiederholungen und fachliche **Korrekturrunden** werden separat gezählt und begrenzt.
- Bei unklarem Zustand, Sicherheitsproblem, widersprüchlichen Ergebnissen oder fehlenden Rechten bleibt AIDO sicher stehen und erklärt in Alltagssprache, was blockiert und wie es weitergehen kann.
- Keine doppelten Worker-/Reviewer-Läufe, keine Integrationen auf Basis veralteter SHAs und keine verschluckten Fehlermeldungen.

## 11. Verständliche Tages-/Nachtberichte (Vorschlag 19)

- Nach jedem Entwicklungsdurchlauf sowie auf Wunsch für einen Tages- oder Nachtzeitraum ein leicht lesbarer Bericht: erledigte Aufgaben, Änderungen, Tests, Reviews, automatische Korrekturen, Commit-/Branch-Status, Remote-Status, Unterbrechungen/Limits, Kontingentverbrauch soweit verlässlich verfügbar und verbleibende Risiken.
- Direkt im Dashboard ersichtlich: **Was passiert gerade? Was ist fertig? Was benötigt meine Aufmerksamkeit?** Technische Details/Logs bleiben bei Bedarf einsehbar, sollen aber nicht die einzige Informationsquelle sein.
- Berichte sollen als nutzbare Datei herunterladbar und in einen neuen Chat übertragbar sein. Keine geheimen Daten oder unnötigen vollständigen Terminalprotokolle in Standardberichten.
- Nach einer nächtlichen Pause sind die Gründe und geplanten nächsten Schritte ersichtlich; kein stillschweigendes „alles fertig“ bei offenem Limit oder blockierter Freigabe.

## 12. Projektübergabe und Portabilität (Vorschlag 20)

- Ein Nutzer kann den relevanten AIDO-Projektstand **in einem nachvollziehbaren Export** sichern: Anforderungen, Plan, Task-Abhängigkeiten und -Status, Reviews, Testnachweise, Git-Stand, relevante Konfiguration und offene Entscheidungen.
- Ein Export kann für die Übergabe an eine neue Claude-/Codex-Sitzung oder an einen neuen Chat genutzt werden, ohne das gesamte Repository und alle Rohlogs erneut vollständig einzulesen.
- Persönliche Pfade, Zugangstokens und andere Geheimnisse dürfen nicht versehentlich in Exportpakete geraten. Grenzen von Übertragbarkeit und Wiederherstellung müssen verständlich erklärt werden.
- Wiederherstellen/Importieren eines Exports darf keine fremden Projekte, Nutzerdateien oder Git-Branches unbemerkt überschreiben.

## 13. AIDO soll perspektivisch AIDO selbst entwickeln können

- Prüfe die bestehenden Voraussetzungen dafür, AIDO als **eigenes verwaltetes Projekt** in AIDO zu führen und seine Weiterentwicklung dort sicher zu steuern.
- Die laufende, funktionsfähige AIDO-Instanz darf während der Entwicklung nicht unkontrolliert ersetzt oder beschädigt werden. Ein sicherer Test-, Freigabe- und Rückkehrweg ist erforderlich.
- Wenn die Voraussetzungen in dieser Ausbauphase noch nicht erfüllt sind, klar benennen, was fehlt. **Nicht** vorzeitig eine unsichere Selbstaktualisierung erzwingen.

## 14. Verbindliche Sicherheits- und Kostenregeln

- **Nur vorhandene Claude-Pro- und ChatGPT-Plus-Abonnementanmeldungen.** Keine zusätzlichen API-Kosten, kein Extra Usage, keine kostenpflichtigen Cloud-Runner/externen Dienste und keine Umgehung von Nutzungslimits.
- Keine Installation mit Administratorrechten, Aktivierung von Windows-Funktionen oder Aufweichung von Sicherheitsmechanismen ohne ausdrückliche Zustimmung des Nutzers.
- Keine Geheimnisse in Prompts, Logs, Git-Repositories, Sandbox-Mounts oder exportierten Projektpaketen offenlegen.
- `main` des AIDO-Repositories ohne separate Freigabe nicht verändern; Änderungen auf geeigneten Entwicklungsbranches dokumentiert, getestet und reversibel halten. Keine irreversiblen Repository-/Remote-Aktionen ohne Zustimmung.
- Keine Ausführung von nicht vertrauenswürdigem Agenten-Code außerhalb nachgewiesener Isolationsgrenzen; Sicherheitsmängel blockieren entsprechende Ausführungen.
- Keine unnötigen modellbasierten Prüfungen desselben unveränderten Commit-Stands, aber vorgeschriebene Qualitätskontrollen nie überspringen.
- Klare Eskalation bei technischen Blockern, wirklich notwendigen fachlichen Nutzerentscheidungen, unbekannten Sicherheitsfolgen oder ausgeschöpften maximalen Korrekturversuchen.

## 15. Nachweise und Abschlussbericht

Vor dem Abschluss sind soweit praktikabel automatisierte Tests, Negativ-/Fehlertests, echte Agenten-End-to-End-Läufe **in sicheren Demo-Repositories** und nachvollziehbare GUI-Prüfungen durchzuführen. Ein Test darf nicht als realer Nachweis dargestellt werden, wenn er nur simuliert wurde.

Der Abschlussbericht muss insbesondere erläutern:

1. **Sandbox:** Welche Alternativen wurden geprüft? Wurde eine Installation empfohlen, genehmigt und tatsächlich getestet? Was bleibt eingeschränkt?
2. **Limits:** Welche Prozentwerte sind bei Claude/Codex wirklich verfügbar? Was geschieht bei 90 %? Wie wird nach Reset fortgesetzt und was ist nur simuliert?
3. **Qualität:** Wie laufen unabhängige Tests und zusätzliche Reviewer-Testanforderungen? Wie wird die Freigabe für den aktuellen Commit abgesichert?
4. **GitHub:** Was funktioniert lokal, was remote, welche manuellen GUI-Aktionen und optionalen Automationen gibt es?
5. **Effizienz:** Welche Maßnahmen reduzieren unnötigen Kontext, Wiederholungen und große Arbeitspakete? Welche Kennzahlen wurden tatsächlich gemessen?
6. **Planung:** Was wurde am vorhandenen Planer und Import verbessert? Welche Vorlage kann ein Nutzer herunterladen?
7. **Wiederherstellung:** Welche Checkpoints/Fehlerfälle können sicher automatisch oder manuell wiederaufgenommen werden?
8. **Berichte/Portabilität:** Welche verständlichen Berichte und sicheren Übergaben lassen sich erzeugen?
9. **Eigenentwicklung:** Ist AIDO als eigenes AIDO-Projekt bereits sicher möglich? Wenn nein, welche nachweisbaren Voraussetzungen fehlen?
10. **Git-Stand:** Geänderte Dateien, Commits und Branches; Bestätigung, dass `main` nicht ohne Freigabe verändert wurde; offener Arbeitsstand und Schritte für die nächste Sitzung.

**Erfolgskriterium der Ausbauphase:** Nicht bloß Funktionslisten und Prototypen, sondern ein nutzbarer AIDO-Stand mit belegten End-to-End-Funktionen, besserer Windows-Isolation bzw. ehrlichem Blocker, kontrolliertem Wiederanlauf sowie verständlicher Bedienung. Jede nicht erreichte Voraussetzung bleibt transparent als offen markiert.
