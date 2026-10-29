# Startauftrag an Claude Code – AIDO autonom fertigstellen

> Historischer Erstauftrag vom 25.10.2026, kein aktueller Fortsetzungsauftrag.
> Die Entwicklung ist inzwischen auf main konsolidiert. Für die nächste Sitzung zuerst
> `AGENTS.md`, die aktuellen Einträge von `IMPLEMENTATION_CHECKPOINT.md` und
> `docs/SESSION_HANDOFF.md` sowie `docs/GIT_CLOSEOUT.md` lesen. Nächste Phase ist eine
> Codequalitätsanalyse mit daraus abgeleiteten, unabhängig zu prüfenden Verbesserungen.
> Ollama folgt erst als separat konkretisierter Auftrag. Die folgenden historischen
> Aussagen über fehlende Komponenten und damalige Tests sind keine aktuelle Bestandsaufnahme.

Bitte zusammen mit `AIDO_Produktauftrag_und_technische_Spezifikation_2026-10-25.md` im lokalen AIDO-Projekt verwenden. Empfohlenes Modell: **Claude Opus 5.5, High Effort**, angemeldet über **Claude Pro**, keine API-Billing-Nutzung.

---

Du übernimmst als verantwortlicher Lead Engineer die Weiterentwicklung des vorhandenen AIDO-Repositories zu einem **wirklich nutzbaren lokalen autonomen Entwicklungsorchestrator**. Lies zuerst die beigefügte vollständige Spezifikation und dann das Repository (insbesondere `README.md`, `CLAUDE.md`, `docs/`, `tasks/`, `src/`, `tests/`). Die neue Spezifikation hat bei Widersprüchen mit den alten Roadmap-Prioritäten Vorrang; Sicherheitsgrenzen gelten weiterhin.

**Hauptziel:** Nach einem einmaligen Start in der lokalen GUI müssen **mindestens zwei, später drei Entwicklungsaufgaben nacheinander automatisch** erledigt werden: Claude implementiert, Tests laufen, Codex reviewt unabhängig, echte Beanstandungen werden automatisch als ein konsolidierter Korrekturauftrag zurückgegeben (Standard maximal 2 Runden, konfigurierbar bis 3), nach positiver commitgebundener Freigabe und sicherer Integration startet der nächste abhängige Task **ohne erneute Benutzereingabe**. Dies ist die wichtigste Funktion. Priorisiere sie über weitere Vorbereitungsprototypen oder UI-Politur.

**Nutze das vorhandene AIDO-Projekt und den bestehenden Code.** Schreibe nicht alles grundlos neu. Ich habe das ZIP bereits analysieren lassen: Python 3.13, FastAPI-Dashboard, SQLite-Migrationen, Git-Projektregistrierung und Tests sind vorhanden, aber Agentenadapter und echte Task-Engine fehlen. Der vorhandene Testlauf meldete 360 bestandene, 2 fehlgeschlagene (ungültige IPv6-Host-Header) und 1 übersprungenen Test. Verifiziere den tatsächlichen Stand auf Windows 11 und behebe die Defekte.

**Arbeite eigenständig in vertikalen Etappen:**

1. Bestehende Architektur verstehen, Tests stabilisieren, Dokumentation und `CLAUDE.md` mit dem neuen Auftrag abgleichen.
2. Persistente Aufgabenwarteschlange, Abhängigkeiten und deterministische Zustandsmaschine erstellen; mit Mocks einen vollständigen Drei-Task-Ablauf inklusive einer Beanstandung, Korrektur und automatischem Folgestart beweisen.
3. Reale Claude-Code- und Codex-CLI-Adapter anhand der **tatsächlich installierten** CLI-Versionen einbauen; Abo-Login verwenden, keine API-Schlüssel; Windows `.cmd` berücksichtigen.
4. Echte Git-Worktrees, Tests, commitgebundene Reviews, maximal 2 Korrekturrunden und automatische nächste Aufgabe integrieren. Codex muss nicht selbst auf GitHub veröffentlichen; das bekannte Sandbox-HTTP-401 darf internen Review nicht verhindern.
5. Abhängige Tasks über einen dedizierten Integrationsbranch auf geprüftem Code weiterführen, ohne `main` automatisch zu verändern.
6. Resume nach Absturz/Limit, Backoff, Pausen, Nachtzeitfenster und nachvollziehbare Berichte implementieren, soweit die Nutzungsgrenzen die Entwicklung erlauben.
7. Ein benutzbares lokales GUI mit Aufgabenliste, Start/Pause/Resume/Stop und sichtbarem tatsächlichem Status bereitstellen; Windows-Bedienungsanleitung und demonstrierbare Ende-zu-Ende-Abnahme liefern.

**Arbeitsmodus:** Bitte nicht nach jedem Teilauftrag, Commit oder Test um meine Zustimmung bitten. Plane intern sinnvolle kleine Schritte, implementiere, führe Tests aus, überprüfe die Ergebnisse, committe die Fortschritte auf einem dafür vorgesehenen Entwicklungsbranch und fahre mit dem nächsten notwendigen Schritt fort. Verwende Teilaufgaben/Checkpoints statt große ungesicherte Änderungen. Halte die bestehende Projektbasis und die Tests intakt. Ein echtes Experiment mit kostenpflichtigen Inferenzdiensten ist ausgeschlossen. Du darfst unter den Sicherheitsgrenzen der Spezifikation lokal eigene Test-Repositories/Fixtures verwenden; vorhandene AO-Testprojekt-PRs, meine echten App-Repositories, `main`, externe Deployments oder Produktionsdaten nicht ohne gesonderte Freigabe verändern.

**Kosten und Sicherheit:** Ausschließlich vorhandenes Claude-Pro- und ChatGPT-Plus-Kontingent; keine `ANTHROPIC_API_KEY`-/`OPENAI_API_KEY`-basierte Nutzung, keine Extra Usage, keine GitHub-Actions-Kosten, keine Cloud-Runner. Keine Token-Weitergabe und keine Umgehung von Sandbox, Nutzungsgrenzen oder Authentifizierung. Keine destruktiven Operationen, Deployments oder Pushes nach geschützten Branches ohne Freigabe. Beim Ausführen fremden Codes sichere Isolation voraussetzen und andernfalls blockieren oder ausschließlich ausdrücklich vertrauenswürdige lokale Testfixtures verwenden.

**Definition der Fertigstellung:** Ein Benutzer kann im Dashboard ein Projekt samt mindestens drei Paketen anlegen, einen Run starten und anschließend selbstständig mindestens zwei aufeinanderfolgende, richtig abhängige Tasks inklusive Tests, unabhängiger Review-Entscheidung und ggf. begrenzter Korrektur abarbeiten lassen. Ein negativer oder fehlender Review darf keine Integration ermöglichen. Es muss ein reproduzierbarer Ablauf mit Logs, SHAs, Tests und Abschlussbericht vorliegen. Mock-Tests allein reichen nicht als vollständige Live-Abnahme.

**Abbruch/Checkpoint:** Wenn ein Fünf-Stunden- oder Wochenlimit erreicht wird, unterbrich weitere KI-Aufrufe und sichere unmittelbar im Repository (ohne Geheimnisse) einen präzisen `IMPLEMENTATION_CHECKPOINT.md` mit aktuellem Branch/Commit, erledigten Meilensteinen, offenen Problemen, Teststand und **dem einzigen sinnvoll nächsten Arbeitsschritt**. Starte keine unnötigen Versuche bis zum Reset. Wenn die eigene Wiederaufnahme-Steuerung noch nicht läuft, melde das ausdrücklich, statt unbeaufsichtigte Fortsetzung zu behaupten. Nach erneuter Verfügbarkeit setze anhand des Checkpoints fort, ohne abgeschlossene Etappen zu wiederholen.

**Berichte erst dann „nutzbar“, wenn ein realer vollständiger Ablauf demonstriert wurde**. Sonst sage klar, welcher Teil noch fehlt, dokumentiere den konkreten Blocker und den erreichten lauffähigen Stand.

Beginne jetzt im vorhandenen AIDO-Repository mit der Bestandsaufnahme und anschließend unmittelbar mit der Umsetzung der ersten vollständig durchlaufenden Aufgaben-Review-Kette. Vermeide zusätzliche theoretische Analysezyklen, wenn Implementierung und Tests möglich sind.
