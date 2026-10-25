# AIDO – Produktanforderungen für die nächste autonome Ausbauphase

**Stand:** 25. Oktober 2026 · überarbeitete Fassung (Bedienkonzept und Orchestrierung ergänzt)  
**Dokumenttyp:** Produktanforderungen und Abnahmekriterien (**Was**, nicht **Wie**)  
**Adressat:** Claude Code als eigenständig arbeitender Entwicklungsagent im bestehenden AIDO-Repository  
**Geltungsbereich:** Weiterentwicklung der bestehenden Anwendung; kein Neustart auf leerer Basis

> **Leitgedanke:** AIDO soll aus schriftlichen Anforderungen eigenständig Software entwickeln können: Aufgaben planen, nacheinander ausführen, Ergebnisse unabhängig prüfen, Fehler begrenzt korrigieren, geprüfte Änderungen sicher integrieren und anschließend ohne ständiges Eingreifen weitermachen. Die Oberfläche soll sich am gelungenen Bedienkonzept von Agent Orchestrator orientieren: zentrale Orchestrierungsansicht, übersichtliche Aufgabenkarte und sofort sichtbarer Handlungsbedarf – ohne eine Kopie des fremden Produkts anzustreben. AIDO soll möglichst viele **erfolgreich abgeschlossene Entwicklungsaufgaben pro verfügbarem Abonnement-Kontingent** erreichen. **Leitprinzip: So viele Modell-Tokens und Agentenaufrufe wie für eine zuverlässige, qualitativ gute Entwicklung nötig – aber so wenige wie möglich.** Das ist keine Aufforderung, KI-Funktionen generell zu reduzieren.

## 1. Auftrag und Entscheidungsspielraum

**Effizienzziel präzisiert:** „So viel wie nötig, so wenig wie möglich“ bezieht sich ausschließlich auf den **Token-, Kontext- und Kontingentverbrauch der beteiligten KI-Modelle und Agenten während der Softwareentwicklung**. Nicht die Anzahl sinnvoller KI-Funktionen soll sinken, sondern der Gesamtaufwand je **erfolgreich fertiggestelltem, geprüftem Arbeitspaket**. Qualität und Zuverlässigkeit haben Vorrang vor einer scheinbaren Einsparung durch zu knappe Planung, oberflächliche Reviews oder zusätzliche spätere Korrekturrunden.

**Git-Arbeitsstand bei Auftragsannahme:** Vor Änderungen am Quellcode soll Claude den tatsächlich ausgecheckten Git-Branch, den Arbeitsbaumstatus und die Lage dieser Anforderungsdatei sowie des Kurzauftrags im AIDO-Repository eigenständig prüfen. Liegen die Dateien noch unversioniert oder auf einem anderen als dem vorgesehenen Entwicklungsbranch, soll Claude sie sicher in den passenden Arbeitsstand übernehmen, ohne bestehende Änderungen zu verlieren oder `main` zu verändern. Keine Branch- oder Merge-Methode wird hier vorgeschrieben.

Dieses Dokument beschreibt gewünschte Fähigkeiten, Nutzererlebnisse, Sicherheitsgrenzen und überprüfbare Ergebnisse. **Es schreibt keine Architektur, Programmiersprache, Bibliothek, Datenbankstruktur, Schnittstelle, Branching-Methode, konkrete Agentenanzahl oder Implementierungsreihenfolge im Detail vor.** Diese Entscheidungen soll Claude nach Untersuchung des bestehenden Projekts und sinnvoller Alternativen selbst treffen, begründen, umsetzen und testen.

Claude darf im bestehenden Entwicklungsbranch autonom entwickeln, verbessern, testen, dokumentieren und die Arbeit in sinnvoll großen, nachvollziehbaren Git-Commits sichern. Zusätzliche sinnvolle Verbesserungen sind erlaubt, **wenn** sie sich aus den Anforderungen ergeben, reversibel bleiben, keine Kosten oder riskanten externen Nebenwirkungen auslösen und den Kernauftrag nicht verdrängen. Bestehende funktionierende Fähigkeiten sollen erhalten bleiben. Der aktuelle Stand ist Ausgangspunkt, nicht wegzuwerfender Prototyp.

Gewünscht ist **ein nutzbares Ergebnis**, nicht nur ein Konzept, ein großer Refactor ohne funktionale Erweiterung oder eine lange Liste von Vorschlägen. Claude darf seine Entscheidungen eigenständig treffen und innerhalb der festgelegten Sicherheitsgrenzen ohne Rückfrage weiterarbeiten. Falls ein Schritt nicht sicher ausführbar ist, soll Claude ihn transparent blockieren, sichere Alternativen selbst prüfen und die verbleibenden Arbeiten dokumentieren, statt einen unsicheren Workaround einzubauen.

## 2. Ausgangslage und nachgewiesener Referenzablauf

AIDO verfügt bereits über eine lokale Browser-GUI, Projektverwaltung, Aufgaben und Abhängigkeiten, echte Claude-Code-/Codex-CLI-Anbindung, Reviews, begrenzte Korrekturrunden, Integration, Run-Steuerung und Berichte. Das Programm läuft auf Windows 11; Anmeldung der KI-Werkzeuge erfolgt über bestehende Abonnements, nicht über kostenpflichtige API-Aufrufe.

Am **25.10.2026** gelang im selbst angelegten Repository `AIDO-Praxis-Test` ein echter Durchlauf:

- **T1** wurde implementiert, getestet, von Codex freigegeben und integriert.
- **T2** startete automatisch nach T1, wurde getestet, freigegeben und integriert.
- **T3** startete automatisch nach T2. Codex meldete zwei Mängel; Claude korrigierte sie in **einer** Korrekturrunde; der neue Commit bestand Tests und Review und wurde integriert.
- Die gesamte Kette endete automatisch nach **drei** Aufgaben. Kein menschlicher Eingriff war zwischen den Aufgaben nötig.
- Der Integrationsbranch lautet `aido/integration/20261025-155050-fa90`; dort wurden die geprüften Task-Stände fortlaufend zusammengeführt (T1 `efc37609…`, T2 `0a5f1ec4…`, T3 `8fdc57ca…`). **`main` blieb bewusst unverändert.** Die vorhandenen Task-Branches sind noch sichtbar. Das ist keine fehlende Integration der drei Aufgaben, sondern eine noch offene Frage des Abschlusses in den Zielbranch und der Branch-Bereinigung.
- Die Ereignisliste zeigt technische Statuscodes und Commit-IDs, ist für den Benutzer aber **zu schwer verständlich**. Der Benutzer möchte den laufenden Arbeitsprozess anschaulich verfolgen und am Ende einen klaren Abschlussbericht wie bei einer Claude-Code-CLI-Sitzung erhalten.

Dieser Test ist die **Regressionserwartung**: Jede größere Überarbeitung muss weiterhin eine abhängige Aufgabenkette mit automatischer Korrektur und anschließendem autonomem Fortlauf ermöglichen.

Der Test beweist **noch nicht** die Sicherheit von ausgeführtem Agenten-Code, echte Wiederaufnahme nach einem Fünf-Stunden- oder Wochenlimit, zuverlässige PR-Veröffentlichung, produktive automatische Merges oder mehrstündigen Nachtbetrieb. Die GUI weist selbst auf nicht verifizierte Isolation hin. Diese offenen Punkte sind Anforderungen, keine bereits erfüllten Tatsachen.

## 3. Zielgruppe und zentrale Nutzererfahrung

Ein Nutzer soll in AIDO ein Git-Projekt auswählen oder registrieren, sein Entwicklungsvorhaben in normalen Worten beschreiben beziehungsweise einen Aufgabenplan importieren, die Agentenrollen und Sicherheitsregeln verständlich einstellen, einen autonomen Run starten und anschließend **auf einen Blick** erkennen können:

- **Was** wird gerade entwickelt, **warum** und von **wem**?
- Welches Arbeitspaket ist aktiv, welche sind erledigt, blockiert oder als Nächstes bereit?
- Welche Tests und unabhängigen Prüfungen wurden für welche Codeversion durchgeführt?
- Welche Beanstandungen liegen vor und wie viele Korrekturversuche wurden verbraucht?
- Wird gerade aktiv gearbeitet, auf einen anderen Agenten gewartet, ein Nutzungslimit erreicht, pausiert oder auf Freigabe gewartet?
- Wo befinden sich die Änderungen in Git; was ist tatsächlich integriert oder noch nicht nach `main` übernommen?
- Was hat der Run **erreicht**, was **nicht** und welche menschliche Aktion ist gegebenenfalls notwendig?

**Normalfall:** Keine wiederholten manuellen Chat-Nachrichten oder Klicks zwischen bereits freigegebenen Arbeitspaketen. **Ausnahme:** Eingriffe bei Sicherheitsfreigaben, irreversiblen/externen Aktionen, Kontoproblemen oder klar dokumentierten Eskalationen.

## 4. Priorität A – Nachvollziehbare, fehlertolerante und intuitive GUI

### 4.1 Gesamtdarstellung

Die GUI soll deutlich einfacher, ruhiger, strukturierter und anschaulicher werden. Fachbegriffe sind bei Bedarf erklärbar, dürfen aber die Standardansicht nicht dominieren. Der Nutzer soll zwischen einer **einfachen Fortschrittsansicht** und einer **detaillierten technischen Ansicht** wechseln können. Statusfarben/-symbole sollen zusätzlich als Text verständlich sein. Fehler sollen in Alltagssprache mit konkreter nächster Aktion erklärt werden, statt nur `HTTP 409`, `HTTP 422` oder kryptische interne Ereigniscodes zu zeigen.

Mindestens sichtbar und leicht auffindbar sein sollen Projekt, Run, aktuelle Aufgabe, Agenten, Review-Status, Teststatus, Korrekturrunden, Git-Ziel und Stop-/Pause-Möglichkeiten. Aktionen mit Auswirkungen auf laufende Arbeit müssen verständliche Folgen erklären. Für lange Runs ist eine übersichtliche Historie erforderlich.

### 4.2 Sichere, verständliche Eingaben

Auswahlmenüs, Validierung, sinnvolle Voreinstellungen, Beispiele und unmittelbare Rückmeldungen sollen fehlerhafte Benutzereingaben möglichst verhindern. Fehlermeldungen sollen die konkrete ungültige Eingabe nennen und Lösungen anbieten. Änderungen von Konfigurationen sollen klar gespeichert, nach Neuladen sichtbar und für den Anwender nachvollziehbar sein. Nicht verfügbare Optionen sollen nicht kommentarlos als vermeintlich nutzbar erscheinen.

### 4.3 Verständliche Live-Ansicht

Statt einer ausschließlich technischen Liste wie `worker_started`, `gate_approved` oder `integrated` soll eine **menschenlesbare Ablaufansicht** entstehen: „Claude setzt T3 um“, „Codex hat zwei Fehler gefunden“, „Claude korrigiert Runde 1 von 2“, „Alle Tests bestanden“, „T3 wurde in den Integrationsstand übernommen“, „Run nach drei Aufgaben erfolgreich beendet“.

Der Anwender soll Details bei Bedarf öffnen können: Zeitstempel, Agent, Modell, geprüfte vollständige Commit-SHA, Änderungen, Tests, Review-Findings, Korrekturhistorie und Rohereignisse. Es muss eindeutig sein, ob ein Ereignis erfolgreich abgeschlossen ist oder nur begonnen hat. Bei Blockern muss die Ursache und die nächste notwendige Aktion sichtbar sein.

### 4.4 Ergebnisbericht statt Event-Rohdaten

Nach jedem Run soll **automatisch** eine gut lesbare Zusammenfassung erscheinen, zusätzlich dauerhaft abrufbar und exportierbar. Mindestens enthalten:

- Ziel und zeitlicher Verlauf;
- erledigte, nicht erledigte, blockierte und übersprungene Aufgaben mit Begründung;
- relevante Funktionen/Dateien und wichtigste Veränderungen;
- tatsächliche Testergebnisse und Review-Urteile;
- Zahl der Review- und Korrekturrunden;
- genaue Git-Ausgangs- und Zielstände sowie Status von PRs und Merges;
- aufgetretene Probleme und deren Lösung;
- erforderliche manuelle Freigaben und empfohlene nächste Schritte;
- soweit verlässlich ermittelbar: Laufzeiten und Nutzungskontingent-/Ressourceninformationen; andernfalls ausdrücklich „nicht verfügbar“ statt Schätzwerten als Fakten.

Eine kompakte „Was ist passiert?“-Zusammenfassung soll ohne Lesen von Logs ausreichen, um den Fortschritt einzuschätzen. Ein technischer Anhang soll die Nachweise erhalten.

### 4.5 Zentrale Arbeitsübersicht nach dem Vorbild von Agent Orchestrator

An **Agent Orchestrator** gefallen dem Nutzer insbesondere die übersichtliche Darstellung der laufenden Entwicklung, die zentrale Steuerung eines Orchestrators über Worker und Reviewer sowie die Möglichkeit, den Fortschritt ohne Lesen technischer Logs einzuschätzen. **AIDO soll sich am Nutzen dieser Konzepte orientieren, nicht Design oder Quellcode kopieren.** Claude entscheidet eigenständig über das beste Bedienkonzept.

Gewünschtes Nutzerergebnis:

- Eine klar erkennbare **zentrale Projekt- und Run-Übersicht** zeigt auf einen Blick den Gesamtfortschritt, die derzeit arbeitenden Agenten, den nächsten geplanten Schritt und den tatsächlichen Git-/Review-Stand.
- Ein **Kanban-Board oder eine nachweislich ebenso verständliche visuelle Alternative** zeigt Arbeitspakete und ihre Bewegung durch Planung, Bereitschaft, Umsetzung, Review, Korrektur, Blockierung und Abschluss. Die konkrete Spaltenstruktur ist nicht vorgeschrieben.
- Aufgaben lassen sich leicht öffnen, einsehen, priorisieren, bearbeiten und – soweit sicher – verschieben; **Abhängigkeiten und Auswirkungen auf laufende Arbeit** bleiben erkennbar.
- Es ist sichtbar, **welche Aufgaben parallel bearbeitet werden können**, welche bereits parallel laufen und welche wegen Abhängigkeiten oder begrenzter Kontingente warten.
- Ein gesondert gut sichtbarer Bereich **„Meine Aufmerksamkeit erforderlich“** bündelt nur Dinge, für die tatsächlich der Nutzer benötigt wird: Berechtigungen, Kontologin, Blocker, Entscheidungen, Sicherheitsfreigaben oder erschöpfte Korrekturversuche. Bloße technische Ereignisse dürfen nicht wie dringende menschliche Aufgaben erscheinen.
- Bei jeder solchen Meldung stehen **Grund, betroffene Aufgabe, Folgen eines Nicht-Handelns und die möglichen sicheren Aktionen**. Wenn keine Aktion erforderlich ist, soll die Oberfläche dies ausdrücklich zeigen.
- Eine nutzerfreundliche Zusammenfassung und die detaillierte Agenten-/Terminalansicht ergänzen sich, ohne um Aufmerksamkeit zu konkurrieren.

Die Bedienung soll bei einem einzigen Worker übersichtlich bleiben und auch bei mehreren Agenten und Projekten verständlich skalieren. Die Darstellung muss zwischen **geplant, gerade aktiv, erfolgreich geprüft, integriert, final gemergt und wirklich abgeschlossen** unterscheiden.

### 4.6 Steuerzentrale für Orchestrator und Agenten

AIDO soll eine **sichtbare, verständliche zentrale Orchestrierung** anbieten. Der Nutzer soll erkennen können, welcher Agent gerade die Planung, Delegation, Implementierung, Prüfung oder Korrektur koordiniert. Er möchte die vom Orchestrator verwalteten Worker und Reviewer ähnlich leicht überblicken und öffnen können wie bei Agent Orchestrator.

Der Orchestrator soll – soweit nach eigenständiger Prüfung sinnvoll – **Arbeitspakete zuweisen, Agentensitzungen starten und beaufsichtigen, Ergebnisse sammeln, auf Prüfungen und Abhängigkeiten reagieren, Blockaden sichtbar machen und die nächsten zulässigen Schritte anstoßen**. Das ist eine **geforderte Nutzerfähigkeit**, keine Festlegung, dass jede Steuerungsentscheidung durch ein weiteres KI-Modell erfolgen muss. Claude soll gerade im Interesse geringer Kontingentnutzung selbst bestimmen, welche Entscheidungen ohne KI und welche mit einem Planungs-/Orchestrator-Agenten erfolgen.

Der Nutzer soll Agenten und Aufgaben aus der Übersicht heraus öffnen und bei Bedarf gezielt eingreifen können. Kein Agent darf nur deshalb existieren, weil eine neue Rolle in der Oberfläche gut aussieht. **Möglichst wenig Rollen, aber eine klar verständliche Verantwortungszuordnung** sind erwünscht.

### 4.7 Parallele Entwicklung mit kontrollierter Übersicht

AIDO soll **unabhängige Arbeitspakete bei Bedarf parallel bearbeiten können**, sofern Abhängigkeiten, Sicherheit, Review-Integrität und verfügbare Abonnement-Kontingente dies zulassen. Parallele Arbeit ist eine Option zur Beschleunigung, **kein Selbstzweck und keine Standardpflicht**. Für abhängige Aufgaben muss die korrekte Reihenfolge beziehungsweise ein sicherer gemeinsamer Stand gewährleistet bleiben.

Der Nutzer soll auf einen Blick sehen, **was gleichzeitig läuft, welche Ressourcen und Agenten belegt sind, wo Konflikte drohen und warum etwas wartet**. Nach paralleler Umsetzung müssen Ergebnisse konsistent geprüft, sicher zusammengeführt und für Folgeaufgaben verwendbar sein. Doppelte Arbeit, widersprüchliche Änderungen und unnötige Modellaufrufe sind zu vermeiden. Claude wählt nach Vergleich möglicher Vorgehensweisen die angemessenen Regeln und Grenzen selbst.

## 5. Priorität A – Freie Auswahl tatsächlicher Anbieter, Modelle und Effort-Stufen

### 5.1 Anbieter und Modelle

AIDO muss für jede benötigte Agentenrolle **Claude Code oder Codex** auswählbar machen, soweit im jeweiligen System tatsächlich unterstützt und angemeldet. Alle Modelle sollen über verständliche Drop-down-Menüs ausgewählt werden können. **Nur für die aktuelle Installation und jeweilige CLI/Anmeldung nachweislich unterstützte Optionen dürfen als ausführbar gelten.** Veraltete, unbekannte, fehlende oder nicht verfügbare Modelle dürfen nicht wie gültige Optionen behandelt werden.

Wenn Verfügbarkeit nicht zuverlässig festgestellt werden kann, muss AIDO dies ehrlich kenntlich machen, eine gefahrlose Prüfung oder verständliche Fehlerbehandlung ermöglichen und darf keine Verfügbarkeit vortäuschen. Änderungen der verfügbaren Modelle/Versionen sollen ohne manuelles Editieren von AIDO-Quellcode handhabbar sein.

### 5.2 Effort-Optionen

Effort-Stufen sollen ebenfalls als Drop-down passend **zum konkret ausgewählten Anbieter und Modell** erscheinen. Ungültige Kombinationen dürfen nicht zum Start eines Runs führen. Einstellungen sollen nach Speichern und Neustart erhalten bleiben. Das tatsächlich beobachtete Modell/Effort darf im Bericht nicht erfunden werden: sauber zwischen **angefordert**, **bestätigt/ermittelt** und **unbekannt** unterscheiden.

### 5.3 Rollen flexibel besetzen

Der Anwender soll Worker/Implementierer, Reviewer und gegebenenfalls Planungs-/Orchestrierungsfunktionen **anbieterunabhängig zuweisen** können. Beispielvarianten: Claude entwickelt und Codex prüft; Codex entwickelt und Claude prüft; Claude übernimmt beide Rollen; Codex übernimmt beide Rollen. Eine Person/Anbieterinstanz darf mehrere Rollen erhalten, sofern das gewählte Prüfmodell die notwendige Unabhängigkeit ehrlich abbildet.

Wenn dasselbe Modell oder derselbe Anbieter entwickelt und prüft, muss AIDO **die geringere Unabhängigkeit transparent kennzeichnen**. Wo echte getrennte Reviews nötig sind, sollen getrennte Ausführungskontexte möglich sein. Es darf niemals stillschweigend ein Ersatzmodell oder kostenpflichtiger Zugang verwendet werden.

### 5.4 Agentenstruktur selbständig bewerten

Claude soll **selbst untersuchen**, welche Rollen für das Produkt wirklich erforderlich sind. Denkbare Begriffe sind Planner, Orchestrator, Worker/Coder, Reviewer, Tester, Integrator oder Reporter – dies ist **keine verbindliche Rollenliste**. Bevor zusätzliche Rollen eingeführt werden, ist zu bewerten, welchen **messbaren Nutzen** sie gegenüber einem kleineren System bieten, insbesondere hinsichtlich Kontingentverbrauch, Zuverlässigkeit, Latenz und Fehlervermeidung.

**Grundprinzip:** Möglichst wenig **gesamten Token- und Kontingentverbrauch pro erfolgreich abgeschlossener, geprüfter Aufgabe**, einschließlich Planung, Implementierung, Reviews, Korrekturen und Wiederholungen. Zusätzliche Rollen/Prüfungen nur, wenn ihr Mehrwert den Aufwand plausibel rechtfertigt; eine zu oberflächliche Erstbearbeitung kann durch spätere Nachbesserungen mehr Tokens kosten als eine gründliche Bearbeitung. Der Nutzer soll ein einfaches Standardprofil erhalten und bei Bedarf ein ausführlicheres Profil einstellen können. Die zentrale Orchestrierungsansicht und das Board sollen die tatsächlichen Verantwortlichkeiten zeigen, ohne zusätzliche KI-Rollen zu erzwingen.

## 6. Priorität A – Echte Agentenansicht und optionale Interaktion in der GUI

Die GUI soll für laufende und vergangene Agentensitzungen eine Ansicht bieten, die sich **wie eine echte Kommandozeilensitzung** anfühlt: fortlaufende Agentenausgaben, erkennbare Arbeits-/Toolschritte, Zwischenmeldungen, Fehler und Abschlussantworten. Für jeden Agenten soll klar sein, zu welcher Rolle und Aufgabe die Sitzung gehört.

Der Nutzer möchte nach Bedarf **mit dem betreffenden Agenten interagieren**, Rückfragen beantworten, eine Ergänzung senden oder eine laufende Sitzung pausieren beziehungsweise kontrolliert stoppen können, soweit die zugrunde liegende CLI dies sicher unterstützt. Die Interaktion muss transparent zwischen Live-Kommunikation, später zugestellter Nachricht und nicht unterstützter Aktion unterscheiden. Keine „scheinbar interaktive“ Eingabe, die in Wirklichkeit verworfen wird.

Pro Sitzung erwünscht:

- leicht verständlicher Status, Modell/Anbieter und zugehöriges Arbeitspaket;
- lesbare, möglichst fortlaufende Ausgabe mit Zeitbezug und optionaler Detailtiefe;
- Anzeige, ob eine Benutzerfreigabe, ein Login oder die Freigabe eines Limits benötigt wird;
- nachvollziehbare Historie nach Neustart;
- Möglichkeit, bei Bedarf relevante Logs herunterzuladen/kopieren;
- sorgfältige Darstellung von Geheimnissen: Zugangsdaten dürfen nicht im UI oder in Exporten offengelegt werden.

Der Normalfall bleibt **autonomer Betrieb**: Die GUI soll die Arbeit sichtbar machen, nicht ständig Aufmerksamkeit oder Interaktion verlangen.

## 7. Priorität A – Orchestrierung aus freien Anforderungen

Der Nutzer soll ein Vorhaben **in normaler Sprache beschreiben** und optional Kontextdateien/Anforderungen bereitstellen können. AIDO soll daraus mit einer geeignet besetzten Planungs-/Orchestrierungsfunktion einen **nachvollziehbaren Umsetzungsplan** erstellen können:

- sinnvolle, überschaubare Arbeitspakete mit verständlichem Titel und Beschreibung;
- überprüfbare Abnahmekriterien pro Aufgabe;
- sinnvolle Prioritäten und technische Abhängigkeiten;
- Erkennung von Widersprüchen, fehlenden Informationen und Risiken;
- verständliche Gesamtübersicht des geplanten Vorhabens.

Der Nutzer muss einen Plan **sehen, bearbeiten, ergänzen, umsortieren und wahlweise vor Ausführung bestätigen** können. Nach einer einmalig erklärten Freigabe soll AIDO die freigegebenen Arbeitspakete dann möglichst selbstständig abarbeiten, ohne nach jedem erfolgreichen Schritt erneut zu fragen. Bei wesentlichen neuen Risiken, ungeklärten Anforderungen oder externen/irreversiblen Aktionen gilt die Sicherheitsgrenze.

Die Planungsfunktion soll nicht unnötig für jede Kleinigkeit neu aufgerufen werden. Claude soll autonom untersuchen und entscheiden, wie viel Planung für die jeweilige Aufgabenkomplexität sinnvoll ist. Der Fortschritt soll auch bei mehrstündiger Abwesenheit des Nutzers nachvollziehbar bleiben. Insbesondere soll die zentrale Orchestrierungsfunktion die Übergänge zwischen Planung, Worker, Review, Korrektur und dem nächsten Arbeitspaket für den Nutzer sichtbar und verständlich machen.

## 8. Priorität A – Aufgaben manuell anlegen und problemlos importieren

Wer keinen Planungsagenten verwenden möchte, muss Aufgaben einfach selbst anlegen oder gesammelt importieren können. Dazu sollen in der GUI **herunterladbare Muster/Vorlagen** für die angebotenen Importformate verfügbar sein, mit realistischem Beispiel für Titel, Beschreibung, Abnahmekriterien, Priorität und Abhängigkeiten.

Es soll zusätzlich eine kurze, verständliche Hilfe direkt am Importbereich geben. Vor dem endgültigen Import muss man erkennen können, welche Aufgaben angelegt werden, welche Abhängigkeiten entstehen und wo Fehler liegen. Falsche Formate oder unbekannte Schlüssel sollen konkret erklärt werden, statt nur „backlog could not be parsed (HTTP 422)“ auszugeben. Bereits angelegte Aufgaben sollen bei Importfehlern nicht unbeabsichtigt verändert oder dupliziert werden.

Akzeptanzbeispiel: Ein Nutzer lädt die Vorlage herunter, ersetzt die Beispielinhalte durch drei abhängige Aufgaben, importiert sie und sieht anschließend **T1 bereit, T2 wartet auf T1, T3 wartet auf T2**. Der Import ist wiederholbar oder erkennt Dubletten klar.

## 9. Priorität A – Automatische Aufgabenketten und begrenzte Korrekturschleifen erhalten/verbessern

Die zentrale bereits nachgewiesene Funktion darf **nicht regressieren**:

1. Eine freigegebene ausführbare Aufgabe wird ausgewählt.
2. Ein ausgewählter Implementierungsagent führt sie aus.
3. Der tatsächliche Codezustand wird mit geeigneten Tests geprüft.
4. Ein unabhängiger Review wird ausgeführt und eindeutig dem geprüften Stand zugeordnet.
5. Konkrete Beanstandungen werden möglichst gesammelt in einen klaren Korrekturauftrag überführt.
6. Nach maximal **zwei** Korrekturrunden (konfigurierbar bis **drei**) wird entweder erfolgreich freigegeben oder sichtbar und kontrolliert eskaliert.
7. Nach erfolgreicher Prüfung und sicherer Integration startet automatisch das nächste freigegebene Arbeitspaket, unter Berücksichtigung seiner Abhängigkeiten.

Es darf kein alter Review für einen neuen Commit gelten, kein technischer Fehler als Genehmigung und kein fehlendes Ergebnis als „erfolgreich“ interpretiert werden. Abgebrochene oder doppelt eintreffende Ereignisse dürfen nicht zu doppelten Umsetzungen, unnötigen Agentenaufrufen oder verfrühten nächsten Aufgaben führen.

Auch bei optionaler Parallelität müssen Abhängigkeiten, Prüfungen und sichere Integration erhalten bleiben. Claude soll die bestehende Ablaufsteuerung auf Effizienz prüfen, nicht neu bauen, nur weil ein anderer Aufbau möglich wäre. Ziel ist **weniger unnötige Wiederholungen und weniger Gesamt-Kontingentverbrauch pro abgeschlossener Aufgabe**, nicht bloß die minimale Zahl an Tokens in einem Einzelschritt.

## 10. Priorität A – Git, Branches, Pull Requests, Reviews und Merges verständlich automatisieren

### 10.1 Gewünschtes Ergebnis

Der Nutzer soll nach jedem Entwicklungsdurchlauf eindeutig wissen, **welcher Code in welchem Branch liegt**, welche geprüften Änderungen schon miteinander integriert sind, ob der Zielbranch aktualisiert wurde und welche weiteren Schritte fehlen. Nach erfolgreicher Prüfung soll der Arbeitsstand auf eine nachvollziehbare, sichere Weise für abhängige Folgeaufgaben bereitstehen.

Claude soll **verschiedene sinnvolle Git-Arbeitsweisen selbst untersuchen und gegeneinander abwägen**, insbesondere hinsichtlich abhängiger Aufgaben, lokaler und GitHub-gehosteter Projekte, Rückverfolgbarkeit, Merge-Konflikten, Sicherheitsrisiken und Wartbarkeit. Claude soll anschließend die für AIDO insgesamt geeignetste Standardstrategie auswählen, dokumentieren und umsetzen. **Diese Spezifikation gibt keine konkrete Branching- oder Merge-Methode vor.**

### 10.2 PR- und Review-Funktionen

Für GitHub-Repositories sind als gewünschte Fähigkeiten vorgesehen:

- Pull Requests bei Bedarf automatisch erstellen, aktualisieren und übersichtlich darstellen;
- nachvollziehbare unabhängige Reviews und Review-Findings anzeigen;
- geprüfte Änderungen unter definierten Freigabebedingungen in einen konfigurierbaren Zielbranch übernehmen;
- Unterschiede zwischen internem Review, GitHub-Kommentar, GitHub-Freigabe und tatsächlicher Merge-Berechtigung erklären;
- Authentifizierungsfehler eines Reviewers dürfen weder den internen Review fälschlich positiv erscheinen lassen noch die Sicherheit umgehen;
- auch ohne GitHub nutzbare lokale Workflows anbieten.

Unabhängig davon, ob ein oder mehrere Reviewer verwendet werden, muss ein Qualitätsergebnis zum **aktuellen, tatsächlich zu integrierenden Codezustand** gehören. Wenn erforderliche Reviews, Tests oder andere Freigaben fehlen, bleibt der Merge blockiert. Bei derselben GitHub-Identität für PR-Erstellung und -Review sind GitHubs Freigaberegeln zu respektieren.

### 10.3 Automatische Merge-Optionen und Sicherheitsgrenzen

Der Nutzer soll **verständlich auswählen** können, ob AIDO nur vorbereiten, in einen Entwicklungs-/Integrationszweig automatisch integrieren oder nach vollständiger, verifizierter Freigabe auch in einen ausdrücklich gewählten Zielbranch mergen darf. Ein automatischer Merge in `main` darf **nicht stillschweigend** aus einer allgemeinen Startfreigabe folgen. Die Auswirkungen der gewählten Option müssen vor dem Run sichtbar sein.

Für die laufende Weiterentwicklung **des AIDO-Quellrepositories selbst** gilt weiterhin: **kein automatischer Merge nach `main` und kein Force-Push ohne separate Freigabe**. Automatische Zielbranch-Merges dürfen zunächst nur in ausdrücklich freigegebenen, ungefährlichen Testprojekten erprobt werden. Erfolgreiche Arbeitspakete sollen auch dann weiterlaufen können, wenn eine spätere finale Übernahme nach `main` noch auf Freigabe wartet – sofern ihre Abhängigkeiten sicher erfüllt sind.

### 10.4 Branch-Aufräumen

Nicht mehr benötigte Branches und temporäre Arbeitsstände sollen für den Benutzer verständlich als aufräumbar erkennbar sein. Eine automatische Bereinigung darf nur erfolgen, wenn dadurch keine ungeprüfte, ungesicherte oder noch benötigte Arbeit verloren geht. Git-Historie, relevante Prüfnachweise und Wiederaufnahmemöglichkeiten müssen erhalten bleiben. Bei Unsicherheit soll AIDO **nichts löschen**.

### 10.5 Referenzfall aus dem aktuellen Test

Im Testprojekt existieren `main`, ein Integrationsbranch und die Task-Branches T1 bis T3. **Die Aufgaben wurden bereits in den Integrationsbranch übernommen; `main` blieb unverändert.** AIDO soll diesen Zustand in der Oberfläche eindeutig darstellen und einen sicheren, verständlichen Abschlussweg anbieten, ohne den Benutzer zum Interpretieren von `git branch --list` zu zwingen.

## 11. Höchste Sicherheitsanforderung – Isolierte Ausführung und klare Freigaben

**Die bisherige fehlende verifizierte Isolation beim Ausführen von agentenerzeugtem Code ist eine wesentliche Produktlücke.** Vor einem unbeaufsichtigten Realbetrieb auf echten oder fremden Projekten braucht AIDO nachweisbar sichere Ausführungsgrenzen für Worker, Tests und sonstige Prozesse, die unvertrauenswürdigen Code ausführen.

Anforderungen an das **Ergebnis**:

- Ausgeführter Projektcode soll nicht unkontrolliert auf persönliche Dateien, andere Projekte, Zugangsdaten oder den gesamten Host zugreifen können.
- Netzwerkzugriff, Git-Zugriff, Dateisystemzugriff und zulässige Aktionen sollen passend zur Aufgabe begrenzbar und nachvollziehbar sein.
- KI-Anweisungen in Repositories oder Logs dürfen Sicherheitsfreigaben nicht eigenmächtig überschreiben.
- Review-, Test- und Merge-Freigaben dürfen nicht aus unbelegten Behauptungen des implementierenden Agenten entstehen.
- Der Nutzer soll in der GUI verständlich sehen, welche Sicherheitsstufe tatsächlich erreicht ist und welche Risiken bestehen.
- Wenn eine als sicher geforderte Isolation auf dem aktuellen System nicht verifizierbar ist, **darf die Anwendung dies nicht als sichere Sandbox ausgeben**. Unsichere Runs müssen dann blockiert oder nur nach expliziter, gut sichtbarer und begrenzter Nutzerentscheidung als bewusster Test erlaubt werden.
- Geheimnisse dürfen nicht in Prompts, Logs, Review-Dateien, Git-Commits oder exportierten Berichten landen.
- Keine ungefragten Installationen privilegierter Dienste, Sicherheitsdeaktivierungen oder umfangreichen Systemänderungen.

Claude soll geeignete Isolationsmöglichkeiten und ihre tatsächlichen Grenzen **selbst untersuchen und testen**. Hier werden **keine konkrete Virtualisierungs- oder Sandbox-Technologie und kein technischer Ausführungsweg vorgeschrieben**.

## 12. Kontingente, Kosten und sparsamer Agenteneinsatz

**Präzisierung des Effizienzziels:** AIDO soll KI durchaus überall dort einsetzen, wo sie für Planung, Entwicklung und Qualitätsprüfung sinnvoll ist. Optimiert werden soll nicht „möglichst wenig KI“, sondern **der gesamte Token-/Kontingentaufwand bis zur verlässlich fertiggestellten Aufgabe**. Die Rollen-, Modell- und Effort-Auswahl soll so gewählt werden, dass unnötig lange Kontexte, Doppelarbeit, identische Reviews, vermeidbare Korrekturschleifen und wiederholte Arbeitspakete reduziert werden, ohne Test- oder Review-Qualität zu opfern. Ein gründlicherer erster Durchlauf kann effizienter sein als mehrere billige Fehlversuche. Entscheidungen sollen im Zweifel anhand nachvollziehbarer Qualitäts- und Verbrauchsergebnisse beurteilt werden, nicht anhand erfundener Tokenzahlen.

**Harte Grenze:** Ausschließlich vorhandene Claude-Pro- und ChatGPT-Plus-Abonnement-Anmeldungen nutzen. **Keine zusätzlichen API-Ausgaben, keine automatische Extra Usage, keine kostenpflichtigen Fallback-Modelle, keine kostenpflichtigen Cloud-Runner oder fremden Bezahldienste.** Gibt es keinen sicheren und zulässigen Abo-Weg, muss die betreffende Funktion auf `blocked`/`unavailable` bleiben.

AIDO soll den Aufwand durch geeignete Rollenwahl und sinnvolle Wiederverwendung von bereits vorhandenen Ergebnissen senken. Die Auswahl einer teureren oder weiteren Agentenprüfung muss begründbar sein. Wiederholte identische Reviews oder Neustarts ohne Zustandsänderung sind zu vermeiden. Der Nutzer soll nachvollziehen können, **was AIDO weiß und was es nicht weiß**: Reale Nutzungskontingente nur anzeigen, wenn sie zuverlässig abrufbar sind; sonst keine fingierten Tokenzahlen oder Restkontingente.

Verbrauchsorientierte Profile („sparsam“, „ausgewogen“, „gründlich“) können hilfreich sein, wenn sie nicht die Anforderungen an Korrektheit und Sicherheit umgehen. Claude soll selbst entscheiden, welche Profile sinnvoll sind.

## 13. Zuverlässiger autonomer Betrieb, Limits und Nachtmodus

Die Anwendung soll auch bei mehrstündigen Jobs einen klaren, dauerhaft erkennbaren Zustand haben. Gewünschte Fähigkeiten:

- Fortsetzung aus gespeichertem Stand nach normalen Neustarts und unerwarteten Unterbrechungen;
- keine unnötige Wiederholung bereits abgeschlossener Aufgaben;
- Erkennen und dokumentieren von 5-Stunden-, Wochen- oder sonstigen Nutzungslimits, soweit technisch beobachtbar;
- kontrolliertes Warten und Fortsetzen nach einem tatsächlich wieder verfügbaren Kontingent; keine aggressiven Retry-Schleifen und keine Limit-Umgehung;
- Pause, Resume, „nach aktueller Aufgabe beenden“ und sofortiger sicherer Stopp mit erklärbarem Verhalten;
- konfigurierbare Start-/Endfenster (Zeitzone Europe/Berlin inklusive Zeitumstellungen), Maximaldauer und maximale Anzahl Aufgaben;
- Warnung, wenn Windows-Energiesparmodus die Fortsetzung verhindern könnte;
- ein verständlicher Fortschritts- und Abschlussbericht auch dann, wenn ein Run wegen Limit, Zeitgrenze oder Problem nicht vollständig abgeschlossen wurde.

Bereits vorhandene Funktionen sollen weiterverwendet und nur anhand echter Nachweise als zuverlässig bezeichnet werden. Simulierte Tests dürfen als solche ausgewiesen werden, sind aber kein Ersatz für einen nachgewiesenen echten Limit-Reset.

## 14. Anleitung, Transparenz und Barrierearmut

AIDO soll ohne langes PowerShell-Debugging bedienbar sein. Gewünscht sind:

- kurzer Erststart-Assistent mit ehrlicher Prüfung der Voraussetzungen;
- Hilfe direkt dort, wo Einstellungen vorgenommen werden;
- verständliche Erklärungen für Agentenrollen, Modelle, Effort, Qualitätssperren, Branches, PRs, Reviews, Merge-Modi, Sandbox und Kosten;
- herunterladbare Aufgaben- und Anforderungsvorlagen samt ausgefüllten Beispielen;
- klare Dokumentation für Installation, Update, Fehlerbehandlung, Backup und Wiederaufnahme;
- gut unterscheidbare Anzeigen für „genehmigt“, „integriert“, „nach main gemergt“, „PR offen“ und „auf Benutzer wartend“.

Deutschsprachige Beschriftungen und Fehlermeldungen sind für den Nutzer besonders hilfreich; eine konsistente Oberfläche hat Vorrang vor paralleler Mehrsprachigkeit, falls Letztere den Auftrag unnötig aufbläht.

## 15. Qualität und Nachweis der Fertigstellung

Claude soll eigenständig entscheiden, wie die Änderungen sinnvoll aufgeteilt werden. **Nicht akzeptabel** ist, nur hübsche Mock-Oberflächen zu zeigen, ohne dass die zentralen Aktionen funktionieren. Neue oder geänderte Funktionen benötigen passende, nachvollziehbare Tests. Bestehende erfolgreich durchlaufende Szenarien dürfen nicht kaputtgehen.

### Verbindliche Akzeptanzszenarien

**A. Rollen und Modelle:** Nutzer kann Claude oder Codex als Worker und Reviewer wählen; dasselbe Produkt darf beide Rollen übernehmen. Dropdowns lassen nur zulässige, tatsächlich verfügbare Kombinationen zur Ausführung zu; unprüfbare Verfügbarkeit wird ehrlich angezeigt. Einstellungen bleiben nach Neustart erhalten.

**B. GUI und Live-Agenten:** Bei einem echten Run erkennt der Nutzer, welcher Agent welche Aufgabe bearbeitet, sieht brauchbare Live-Ausgaben und kann – soweit unterstützt – eine Nachricht an die richtige laufende Sitzung senden. Ein klarer, dauerhaft abrufbarer Abschlussbericht ist ohne Loganalyse verständlich. Eine zentrale Übersicht und eine Kanban-/gleichwertige Aufgabenansicht zeigen Status, Übergänge, Review-/Git-Stand und das jeweils nächste relevante Ereignis.

**C. Planung und Orchestrierung aus Anforderungen:** Nutzer kann ein Vorhaben schriftlich eingeben; AIDO erstellt einen verständlichen, editierbaren Aufgabenplan mit Abhängigkeiten und Akzeptanzkriterien. Nach der gewählten Freigabe kann AIDO diesen Plan autonom abarbeiten; Orchestrator, Worker und Reviewer werden aus einer gemeinsamen Übersicht nachvollziehbar verwaltet.

**D. Manueller Aufgabenimport:** Nutzer lädt eine Vorlage herunter, importiert drei abhängige Aufgaben und erhält korrekte Status/Abhängigkeiten. Formatfehler werden konkret und verständlich angezeigt.

**E. Kernablauf ohne Regression:** Drei abhängige Aufgaben laufen nach einmaligem Start selbstständig; mindestens ein realistischer Korrekturfall wird vollständig abgearbeitet; maximal konfigurierte Korrekturrunden werden eingehalten; nur tatsächlich getestete und unabhängig geprüfte Codezustände werden integriert.

**F. Git-Abschluss:** Ein Run endet mit klar ausgewiesenem Status von Task-, Integrations- und Zielbranch; eine bewusst ausgewählte Merge-Strategie kann in einem ungefährlichen Testrepository nachvollziehbar durchlaufen werden. `main` wird ohne explizite Freigabe **nicht** verändert; nicht mehr benötigte Branches können gefahrlos aufgeräumt werden.

**G. Sicherheit:** AIDO weist echte Sicherheitsgrenzen nach beziehungsweise blockiert riskante unbeaufsichtigte Ausführung transparent, falls diese noch nicht erfüllt sind. Es gibt keinen vorgetäuschten Sandbox-Schutz.

**H. Unterbrechung:** Nach einem kontrollierten Stopp/Neustart wird der Lauf nachvollziehbar fortgesetzt, ohne bereits integrierte Arbeit erneut auszuführen. Nutzungslimit-Wiederaufnahme bleibt nur dann als „echt nachgewiesen“ markiert, wenn sie tatsächlich beobachtet wurde.

**I. Abrechnung:** Es gibt keine zusätzlich bezahlten API-/Cloud-Zugriffe. Fehlende Abo-Unterstützung führt zu einem sichtbaren Blocker und nicht zu einem stillen kostenpflichtigen Wechsel.

**J. Kanban und Aufmerksamkeitsbedarf:** Mehrere Aufgaben mit unterschiedlichen Abhängigkeiten, darunter mindestens eine blockierte, sind ohne Rohlogs unterscheidbar. „Meine Aufmerksamkeit erforderlich“ enthält ausschließlich tatsächlich nutzerpflichtige Entscheidungen mit verständlicher Ursache und Aktion; bleibt nichts zu tun, ist auch das eindeutig sichtbar.

**K. Parallelität, sofern sinnvoll:** Zwei voneinander unabhängige Aufgaben dürfen optional parallel bearbeitet werden, ohne dass abhängige Aufgaben vorzeitig beginnen oder ungeprüfte Änderungen integriert werden. Bei begrenzten Ressourcen oder Risiken ist bewusst sequenzielle Verarbeitung zulässig und wird verständlich begründet.

**L. Agentenverwaltung:** Aus der zentralen Ansicht sind Koordination, aktive Worker-/Reviewer-Sitzungen, Zuständigkeiten und Wartezustände erkennbar; der Nutzer kann die zugehörigen Ausgaben und unterstützten Interaktionen aufrufen. Die Zahl der Agentenrollen bleibt durch den tatsächlichen Nutzen begründet.

## 16. Autonomer Arbeitsmodus für diese Ausbauphase

Der Nutzer ist während der nächsten Stunden zeitweise **nicht am Computer**. Claude soll deshalb innerhalb der Sicherheitsgrenzen **eigenständig weiterarbeiten**, sinnvolle Arbeitsschritte priorisieren, auftretende Fehler untersuchen, notwendige Tests ausführen und Fortschritte nachvollziehbar in Git sichern. Rückfragen nur bei echten Entscheidungen außerhalb der hier erteilten Freigaben; keine künstlichen „Darf ich jetzt mit Schritt 2 beginnen?“-Stopps.

Die **bereits laufende Claude-Code-Sitzung** soll mit den vorhandenen Projektdateien fortfahren. Kein neues Repository aufbauen und keine abgeschlossenen Arbeitspakete grundlos wiederholen. Zusätzliche Features sind willkommen, wenn sie dem Nutzererlebnis, der Zuverlässigkeit oder Sicherheit direkt helfen und sich nicht auf Kosten der zentralen Anforderungen verselbstständigen.

Erlaubt sind normale reversible Entwicklungsaktionen auf geeigneten Arbeitsbranches, lokale Tests unter den dokumentierten Sicherheitsgrenzen, Commits, Dokumentation und – sofern ohne neue Risiken möglich – Pushes von Entwicklungsbranches. **Nicht pauschal freigegeben** sind Änderungen an `main` des AIDO-Repositories, Force-Pushes, das Löschen fremder Arbeit, kostenpflichtige Dienste, gefährliche Änderungen am Windows-System, das Abschalten von Sicherheitsmechanismen, produktive Deployments sowie riskante externe oder irreversible Aktionen.

Wenn ein Limit, eine erforderliche Sicherheitsfreigabe oder eine nicht lösbare technische Blockade die Weiterarbeit verhindert, soll Claude **den aktuellen Stand vollständig sichern**, den Blocker und die sichere Fortsetzung dokumentieren und keine endlosen Wiederholungen starten. Der Auftrag umfasst Entwicklung während der verfügbaren Sitzung; er verspricht keine magische Fortsetzung ohne verfügbare Laufzeit oder Kontingente.

## 17. Gewünschter Abschlussbericht von Claude Code

Der finale Bericht soll nicht bloß „fertig“ melden, sondern knapp und nachvollziehbar:

1. Welche **nutzerseitig sichtbaren Funktionen** wirklich funktionieren und welche nicht, besonders Kanban/Projektübersicht, Orchestrator-Steuerung, Aufmerksamkeitshinweise und Agentensitzungen.
2. Welche eigenständig getroffenen wesentlichen Entscheidungen getroffen wurden und **warum** (insbesondere Rollenmodell, Git/PR/Merge-Verhalten, Sicherheit, Effizienz) – ohne lange interne Gedankengänge.
3. Welche Tests, realen End-to-End-Läufe und Sicherheitstests durchgeführt wurden; Ergebnisse, Grenzen und gegebenenfalls reproduzierbare Nachweise.
4. Welche Branches/PRs verändert wurden, welcher Commit den Stand enthält, was nach `main` gemergt wurde und was nicht.
5. Welche Risiken, bewussten Einschränkungen und noch offenen Punkte bestehen.
6. Wie der Nutzer die neuen Funktionen direkt in der GUI ausprobieren kann.
7. Welche Funktionen sich für einen sicheren unbeaufsichtigten Nachtbetrieb **tatsächlich** eignen und welche bis zu weiteren Nachweisen gesperrt bleiben.

**Erfolg ist nicht die Zahl der implementierten Funktionen, sondern ein nachvollziehbar bedienbares, verlässlich autonomes Entwicklungssystem mit klarem Sicherheits- und Kostenrahmen.**
