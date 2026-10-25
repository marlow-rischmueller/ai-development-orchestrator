# AIDO 1.0 – Produktauftrag und technische Spezifikation

**Stand:** 25. Oktober 2026  
**Auftraggeber:** Lokaler Einzelnutzer unter Windows 11  
**Zielsystem:** Ein wiederverwendbarer, lokal betriebener autonomer Softwareentwicklungs-Orchestrator  
**Primäres Implementierungsmodell:** Claude Opus 5.5, High Effort, über vorhandenes Claude-Pro-Login  
**Ausgangsrepository:** `ai-development-orchestrator-main.zip` (AIDO 0.1.0)  
**Priorität:** Ein tatsächlich funktionierender, automatisch weiterlaufender Entwicklungszyklus; nicht die Perfektion einzelner Hilfsfunktionen.

> **Verbindliche Leitidee:** Der Nutzer formuliert eine größere Entwicklungsabsicht und stellt ein priorisiertes Backlog bereit. Das lokale System erledigt daraufhin **mehrere Arbeitspakete nacheinander**. Jedes Paket wird implementiert, getestet, unabhängig reviewed und bei konkreten Fehlern höchstens **zwei automatische Korrekturrunden** (konfigurierbar bis drei) nachgebessert. Nach einer belastbaren Freigabe und, sofern notwendig, Integration startet das System ohne weitere Benutzeraktion das nächste ausführbare Paket. Fehler, Limits und Unterbrechungen führen zu einem gesicherten, nachvollziehbaren Zustand – niemals zu einer erfundenen Freigabe.

---

## 1. Anlass, vorhandene Erkenntnisse und bewusster Neustart der Prioritäten

### 1.1 Ausgangslage

Ein Experiment mit *Agent Orchestrator (AO) 0.14.6*, Claude Code und Codex CLI hat folgende Fähigkeiten praktisch gezeigt:

- Codex-Orchestrator konnte Aufgaben an einen Claude-Code-Worker delegieren.
- Claude erstellte Commits und GitHub-Pull-Requests.
- Codex konnte unabhängig intern reviewen, die GitHub-Veröffentlichung scheiterte in der Windows-Sandbox jedoch mit **HTTP 401**.
- Eine separate Claude-Sonnet-/Opus-Reviewer-Instanz konnte auf GitHub Reviews veröffentlichen.
- Ein Dual-Review-Versuch wurde erfolgreich abgeschlossen: beide Reviewer beanstandeten denselben ersten PR-Commit, der Orchestrator konsolidierte Befunde, Claude korrigierte automatisch, und beide Reviewer prüften den neuen Commit.
- Es zeigte sich: `review ls --json` legt nur `latestRun` offen, ein lokaler Daemon-Endpunkt kann jedoch eine vollständigere `runs`-Historie liefern.
- Ein separater, **nicht produktionsreifer** Review-Gate-Prototyp entstand mit vielen Tests, aber ohne abschließend vertrauenswürdige commitgebundene Testnachweise und ohne dauerhafte Prozessüberwachung.
- Ein Claude-Pro-Fünf-Stunden-Limit stoppte die Arbeit. Für den betroffenen Worker konnte **keine funktionierende automatische Wiederaufnahme** nachgewiesen werden.

Diese Erfahrungen sind **Designanforderungen, keine bereits im neuen AIDO implementierten Funktionen**. Die fremde AO-Installation muss für AIDO weder angezapft noch verändert werden. Ihre privaten Datenbanken, Sitzungskennungen und nicht dokumentierten Endpunkte sind **keine stabile Architekturgrundlage**.

### 1.2 Prioritätswechsel

Nicht zuerst einen immer perfekteren Review-Gate-Prototyp entwickeln. **Zuerst einen ausführbaren vertikalen Durchstich fertigstellen:**

`Backlog → Worker implementiert → Tests → unabhängiger Review → Korrektur (wenn erforderlich) → Approval → sichere Integration/Abschluss → nächstes Paket`.

Danach Robustheit, Resume, Nachtbetrieb und weitere Modelle ausbauen. Sicherheitseigenschaften dürfen nicht vorgetäuscht werden; erforderliche Sperren müssen von deterministischem Code überprüft werden.

---

## 2. Entscheidung zum vorhandenen ZIP-Repository

**Empfehlung: Auf AIDO 0.1.0 aufbauen, nicht neu im leeren Repository beginnen.** Die bestehende Struktur wiederverwenden, aber die noch unerledigten TASK-003/TASK-004 **zusammenhängend und entlang des End-to-End-Ablaufs** umsetzen. Die alte Planung darf angepasst werden.

### 2.1 Code-Audit vom 25.10.2026

Die ZIP-Datei enthält u. a. `pyproject.toml`, `README.md`, `CLAUDE.md`, `docs/`, `tasks/`, `src/aido/` und `tests/`.

**Bereits implementiert:**

- Python-3.13-Paket, Typer-CLI, `aido doctor`, `aido serve`;
- FastAPI-Webdashboard, an Loopback gebunden, mit Basis-Schutz gegen fremde Hosts/Origins;
- persistente SQLite-Datenbank mit versioniertem Schema und Schema-Konsistenzprüfungen;
- lokale Git-Projektregistrierung und Validierung;
- Werkzeugerkennung für Git, Claude Code und Codex CLI;
- automatisierte Tests mit Mocks.

**Noch nicht implementiert:** Claude-/Codex-Agentenadapter, echte Agentenläufe, Aufgabenwarteschlange, Review-Korrekturschleife, automatisches Starten der nächsten Aufgabe, sicherer Integrationsprozess, Limit-Recovery, Nachtmodus.

**Selbst geprüfter Testlauf:** `PYTHONPATH=src pytest -q` in einer isolierten Linux-Prüfumgebung mit Python 3.13.5 und verfügbaren Python-Abhängigkeiten: **360 erfolgreich, 2 fehlgeschlagen, 1 übersprungen**. Die beiden Fehlfälle testen ungültige IPv6-`Host`-Header (`[::1` und `[::1]x`). Im Fehlerfall greift der Webserver später auf `request.url.path` zu, was erneut einen `ValueError: Invalid IPv6 URL` auslöst. Vor produktiven Läufen korrigieren und Regression testen. Dieser Test ist **kein nativer Windows-11-Nachweis**.

### 2.2 Wichtige Konflikte mit bisherigen Projektregeln

`CLAUDE.md` und `docs/SECURITY.md` verbieten bisher Push/Commit ohne einzelne Zustimmung. Die neue Anforderung erlaubt **lokale Commits, dedizierte Arbeitsbranches und eine ausdrücklich eingeschränkte automatische Integration** als Teil eines freigegebenen Entwicklungsauftrags. Unumkehrbare Aktionen bleiben zustimmungspflichtig. `CLAUDE.md`, `PRODUCT_REQUIREMENTS.md`, `ARCHITECTURE.md` und Aufgabenplanung müssen zu dieser **neuen, eindeutigen** Regel synchronisiert werden.

Das ZIP enthält **keine `.git`-Historie**. Wenn das ursprüngliche GitHub-Repository zugänglich ist, dieses regulär klonen und dort einen neuen Entwicklungsbranch anlegen. Andernfalls aus dem ZIP in ein neues lokales Git-Repository importieren und den ursprünglichen Stand als Baseline committen. Weder Remote-URL noch Projekt-Historie erfinden. Keine Änderungen am separaten `AO-Testprojekt` oder seinen offenen PRs.

---

## 3. Verbindliche Produktziele

### P0 – Erster nutzbarer Stand (zwingend, vor Komfort-Features)

1. Lokales Dashboard zeigt Projekte, Aufgaben, laufenden Job, Prüfungen, Logs und Blocker.
2. Nutzer registriert ein lokales Git-Projekt und legt mindestens **drei priorisierte Entwicklungsaufgaben** an, inklusive Akzeptanzkriterien und optionalen Abhängigkeiten.
3. Start per GUI mit einem Klick; **ein Worker gleichzeitig** pro Projekt, anfangs global maximal ein Worker.
4. Der Worker nutzt vorhandenes **Claude-Code-Login** und implementiert im eigenen Git-Branch/Worktree.
5. Nach Implementierung führt ein zugelassener Test-Runner die projektspezifischen Tests aus und erfasst den geprüften Commit.
6. Ein **getrennter** Reviewer, bevorzugt **Codex CLI mit GPT-6.1 Sol**, prüft einen exakt bezeichneten Commit. Review ist strukturiert, nachvollziehbar und unabhängig vom Worker.
7. Bei `changes_requested` werden alle Befunde gesammelt und **ein konsolidierter Korrekturauftrag** an den Worker übermittelt. Default höchstens **2** Korrekturrunden; optional **3**. Kein Endloskreislauf.
8. Jede Korrektur erzeugt einen neuen Commit; Testergebnis und Review beziehen sich danach wieder auf diesen Commit.
9. Nur nach gültigem Review, erfolgreichen erforderlichen Tests und fehlerfreien Freigabebedingungen gilt ein Paket als `approved`.
10. Sobald das vorherige Paket sicher in die gemeinsame Entwicklungsbasis integriert ist (oder das nächste ausdrücklich unabhängig ist), **startet die nächste ausführbare Aufgabe automatisch**, ohne Nutzerintervention.
11. Bei technischem Fehler, Limit oder ausbleibender Freigabe wird **persistiert, pausiert oder blockiert**; keine stille Überspringung.
12. Dieser Ablauf muss durch einen echten, kleinen End-to-End-Test nachgewiesen sein – nicht nur durch Mock-Tests.

### P1 – Zuverlässiger unbeaufsichtigter Betrieb

- Dauerhafte Scheduler-Schleife mit Wiederaufnahme nach Prozess- und Rechnerneustart, solange der Rechner wieder läuft.
- Fünf-Stunden- und Wochenlimits als unterschiedliche Wartezustände; konkrete Reset-Zeit nur übernehmen, wenn verlässlich beobachtet.
- Nachtmodus mit Start-/Endzeit, maximaler Laufzeit, maximalen Aufgaben, Stop-after-current, Pause/Resume und Abschlussbericht.
- GitHub-PR-Erstellung und Review-Veröffentlichung, soweit die bestehende sichere Anmeldung funktioniert.
- Projektübergreifende wiederverwendbare Konfiguration, Backup/Export, Ereignisprotokoll, CLI-Smoke-Tests auf Windows 11.

### P2 – Nach erster erfolgreicher Live-Validierung

- Optionaler zweiter Reviewer (Claude Sonnet), streng commitgebundene Dual-Review-Freigabe.
- Optionaler automatischer Merge nach `main` **nur mit separatem ausdrücklichem Opt-in** und geeigneten Repository-Schutzregeln.
- Mehrprojekteverwaltung und feinere Kontingent-/Modellstrategie; parallele Worker ausdrücklich nicht für MVP.
- Unterstützung macOS und weitere Plattformen, Fernzugriff, externe Integrationen **nicht** vor funktionierendem Windows-MVP.

**P0 darf nicht zugunsten von P2 verschoben werden.** Der Nutzer möchte eine benutzbare Anwendung, keinen weiteren reinen Architekturprototyp.

---

## 4. Benutzeroberfläche und Nutzerführung

### 4.1 Grundidee

Lokale Browser-GUI, bevorzugt bestehendes FastAPI-Dashboard erweitern. Der Nutzer braucht nach Erstkonfiguration **keine PowerShell für normale Entwicklungsläufe**.

**Ansichten:**

- **Übersicht:** aktuelles Projekt, aktives Paket, Fertig/Offen/Blockiert, nächster Schritt, Limitstatus, Systembereitschaft.
- **Projekte:** vorhandenes Git-Repository registrieren, Basisbranch und lokale Pfade konfigurieren, Diagnose, Projektprofil.
- **Aufgaben:** Beschreibung und Akzeptanzkriterien eingeben, Backlog importieren (Markdown/JSON), Priorität, Abhängigkeiten, Sortierung, verschieben, einzelne Aufgabe sperren.
- **Entwicklungslauf:** Start/Pause/Fortsetzen/Stop-after-current/Stop now; Echtzeitprotokoll, Modell/Prozess, letzter Checkpoint.
- **Reviews:** Ergebnis, Reviewer, vollständige SHA, Beanstandungen, Korrekturrunde, SHA-Verlauf; keine reine Freitext-„approved“-Anzeige.
- **Git/Integration:** Branch, Worktree, PR-Link, integrierte Änderungen, blockierte Mergebedingungen.
- **Limits/Nachtmodus:** Reset-Zeit als absoluter UTC-Zeitpunkt plus Berliner Darstellung, Pausenstatus, Laufzeit-/Aufgabenobergrenzen.
- **Berichte:** abgeschlossene Aufgaben, Anzahl Korrekturen/Reviews, Tests, ausstehende Risiken, nächste ausführbare Aufgabe, Export als Markdown/JSON.
- **Einstellungen:** registrierte CLIs, Loginprüfung ohne Tokenanzeige, erlaubte Testbefehle, Modellprofile, Projekt-Sicherheitsgrenzen.

### 4.2 UI-Verhalten

- Eindeutige Zustandsanzeigen: `running`, `reviewing`, `waiting_limit`, `paused`, `blocked`, `approved`, `integrated`, `failed`.
- `unknown` ehrlich als `unknown`, keine erfundenen Token- oder Kontingentprozente.
- Jeder automatisch gestartete Schritt erhält eine lesbare Begründung und einen Zeitstempel.
- Angehaltene und beendete Prozesse sind unterscheidbar; UI darf keinen bloß gesicherten Dateistand als fortsetzbare aktive Prozesssitzung ausgeben.
- Keine geheimen Tokens, Cookie-Werte oder rohen CLI-Anmeldeinformationen im Dashboard/Export.

---

## 5. Architektur – klein, deterministisch, testbar

Bevorzugter Technologiepfad: vorhandenes **Python 3.13 + FastAPI + SQLite + Typer**, Standardbibliothek wo möglich. Keine neue umfangreiche Orchestrierungsplattform einziehen. Keine bezahlte Cloud-Infrastruktur.

### 5.1 Komponenten

1. **API/UI:** FastAPI-Endpoints und Weboberfläche; nur Befehle aus der definierten Steuerung, keine generische Shell-Ausführung aus Formularen.
2. **SQLite-Store:** Projekte, Aufgaben, Abhängigkeiten, Runs, Agentenaufrufe, Review-Runs, Commits, Testbelege, Events, Sperren, Checkpoints und Settings; migrationsfähig.
3. **Scheduler:** deterministische Zustandsmaschine; entscheidet über Start, Retry, Korrektur, nächsten Job; **keine KI als dauerhafter Scheduler**.
4. **Agentenadapter:** austauschbares `MockAgent`, `ClaudeCodeAdapter`, `CodexCliAdapter`; Version/Flags prüfen; strukturierte Ausgaben bevorzugen.
5. **Git-Manager:** Arbeitsbranches, Worktrees, SHA-Abfragen, Integration, Prüfung des Arbeitsbaums, PR-Metadaten.
6. **Test-Runner:** fest konfigurierte, erlaubte Testkommandos in möglichst isoliertem Kontext; Ergebnisse am geprüften Commit verankern.
7. **Review-Gate:** unabhängig vom Agenten implementierte, strikt commitgebundene Prüfung von Urteil/Testnachweis/offenen Befunden.
8. **Recovery-Manager:** überlebt Prozessneustarts, pausiert Limits, übernimmt Wiederaufnahme nach Reset, verhindert Doppelausführungen.
9. **Reporting:** regelmäßiger und abschließender Fortschrittsbericht ohne neue KI-Aufrufe.

### 5.2 Regeln für Agentenaufrufe

- Nur lokale, offiziell unterstützte Claude-Code- und Codex-CLI-/SDK-Schnittstellen. Vor Verwendung **Version und tatsächlich vorhandene Flags** prüfen. Keine erfundenen Befehle.
- Claude-Code-Anmeldung über das vorhandene **Claude-Pro-Abonnement**; Codex-Anmeldung über **ChatGPT Plus**. Keine Nutzung von Anthropic/OpenAI-Pay-as-you-go-Schlüsseln.
- Existieren `ANTHROPIC_API_KEY` oder `OPENAI_API_KEY`, darf der produktive Agent-Start **nicht einfach weitermachen**. Deutlich warnen und die kostenfreie Abonnementauthentifizierung gesondert prüfen; keinerlei Schlüsselwerte loggen.
- Kein Login-Scraping, kein Credential-Export, keine Umgehung von Limits oder Zugriffskontrollen.
- Windows `.cmd`-/PowerShell-Quoting muss robust und getestet sein; subprocess-Aufrufe parameterisiert, `shell=True` vermeiden, Ausnahmen für Windows-Launcher sorgfältig kapseln.
- Worker und Reviewer **separate Kontexte**. Codex-Review soll im Read-only-Modus laufen; wenn der Sandbox-Kontext keine GitHub-Credentials besitzt, darf der **interne lokale Review** nicht dadurch blockiert werden. GitHub-Veröffentlichung durch einen separat vertrauenswürdigen, schmalen Vermittler ist optional.
- Keine unkontrollierten Agentenstarts durch LLM-Text. Scheduler erzeugt Agentenaufrufe nur aus persistierten, validierten Arbeitspaketen.
- Modellname und Effort konfigurierbar. Bei nicht verfügbarem Modell nicht still ein anderes kostenintensiveres wählen.

### 5.3 Zustandsmaschine

Vorgeschlagene Task-Zustände:

`queued → ready → implementing → testing → reviewing → [changes_requested → correcting → testing → reviewing] → approved → integrating → integrated → completed`

Nebenpfade: `waiting_limit`, `paused`, `blocked`, `failed`, `cancelled`, `needs_user_approval`. Ein `reviewing`-Lauf darf nicht im gleichen Moment mit einer neuen Worker-Änderung am Commit kollidieren.

**Strikte Invarianten:**

- Eine Aufgabe darf nur einmal gleichzeitig aktiv sein.
- Ausdrücklich ausgewählter Commit H ist während seines Reviews eingefroren.
- Review zu H ≠ Freigabe von H2; jede Codeänderung invalidiert ältere Freigaben.
- Später eintreffende Nachrichten sind idempotent (`task_id + attempt_id + run_id + event_type`).
- `approved` ist von `integrated` zu trennen; `completed` darf erst nach der projektspezifischen Abschlussregel eintreten.
- Eine fehlgeschlagene, fehlende oder veraltete Prüfung führt zu `blocked`/`pending`, nie `approved`.
- Keine falsche Schlussfolgerung aus Freitext wie „alle Tests erfolgreich“ oder einem alten GitHub-Genehmigungsstatus.

### 5.4 Persistenz, idempotente Zustandsübergänge und Recovery

- Jeder Übergang atomar in SQLite mit Event und Vorgangs-/Korrelations-ID festhalten.
- Persistierte Aktionsaufträge mit `pending/running/done/failed` und Idempotenzschlüssel verwenden; keine doppelte Ausführung nach UI-Refresh, zweiter Meldung, Daemon-Neustart.
- Lokaler Prozess-/Projekt-Lease mit Ablauf, Heartbeat und Besitzerkennung; nach Absturz laufende Prozesse und Git-Zustand **reconciliieren**, nicht blind starten.
- Schreibaktionen erst nach atomarem Zustandseintrag ausführen; wo keine atomare Transaktion über Git/CLI möglich ist, anhand von Branch/SHA/Run-ID Wiederholbarkeit prüfen.
- Bereits vorhandene Commits, PRs und Reviewer-Ergebnisse erkennen und übernehmen, statt doppelt zu erzeugen.
- Checkpoints enthalten explizite nächste Aktion, Task-ID, Attempt, Branch, vollständige SHA, Fehlerklasse, Limit-Reset, Session-/Run-ID und bereits belegte Erfolge.

---

## 6. Kernfunktion: automatische begrenzte Review-Korrekturschleife

### 6.1 Algorithmus pro Arbeitspaket

1. Abhängigkeiten prüfen; genau eine `ready`-Aufgabe auswählen.
2. Ausgangscommit/Branch fixieren, Worktree erzeugen, Worker mit klaren Anforderungen und Akzeptanzkriterien starten.
3. Worker implementiert, testet lokal, erstellt Commit und strukturierte Abschlussinformationen. Fehlende Commit-SHA → kein Review.
4. Aktuelle SHA H erneut unabhängig per Git ermitteln; Arbeitsbaum- und Teststatus prüfen.
5. Testlauf im geeigneten zugelassenen Kontext für H; `exit_code`, Kommando, Zeit und SHA speichern.
6. Reviewer 1 überprüft **H** unabhängig und liefert `approved`, `changes_requested`, `review_failed` oder `unknown` plus konkrete Befunde mit Datei/Zeile/Schwere/Erklärung.
7. Optional Reviewer 2 auf derselben H; beide Ergebnisse getrennt speichern. Reviewer dürfen sich nicht gegenseitig das Urteil vorgeben.
8. Bei technischen Review-Fehlern: begrenzter technischer Retry mit Backoff; dies **verbraucht keine fachliche Korrekturrunde**.
9. Bei fachlichen Beanstandungen: konsolidierte, deduplizierte Korrekturanweisung für den Worker. Maximal zwei Korrekturrunden (Einstellung 2 oder 3); danach `blocked` mit Bericht.
10. Korrekturen werden committet → neue SHA H2 → Tests und die erforderlichen Reviews erneut für H2.
11. Bei positivem Gate H → Integration/Abschluss nach Projektpolitik → automatisch nächstes ausführbares Paket.

**Wichtig:** Ein Reviewer darf nicht durch eine Anweisung gezwungen werden, künstlich einen Fehler zu behaupten. Für Live-Tests mit absichtlichen Mängeln muss der echte Mangel im Code vorhanden und in den vollständigen Anforderungen erkennbar sein.

### 6.2 Standard-Modellprofile

- **Entwickler Standard:** Claude Sonnet 5.5 High oder Medium (nach späterem Effizienztest festlegen); für Architektur-/Komplexitätsaufgaben konfigurierbar Opus 5.5 High.
- **Reviewer unabhängig:** Codex GPT-6.1 Sol High, intern strukturiert, GitHub-Veröffentlichung nicht notwendig.
- **Optionaler GitHub-Reviewer:** Claude Sonnet 5.5 Medium/High, getrennte Instanz, um GitHub-Kommentare veröffentlichen zu können.
- **MVP-Modus `single-review`:** ein unabhängiger Codex-Review muss reichen; diese Variante ist besonders kontingentschonend und unabhängig vom Sandbox-GitHub-401.
- **Qualitätsmodus `dual-review`:** verpflichtende Sonnet- und Codex-Freigaben zum selben Commit. Für sensible Änderungen konfigurierbar.

Nie einen Review überspringen, der für das jeweilige Projektprofil als verpflichtend markiert ist. Moduswechsel werden versioniert, damit alte Freigaben nicht automatisch unter neuen Regeln gelten.

### 6.3 Reviewer-Schemas und Gate

Speichern: `project_id`, `task_id`, `pr_id` oder lokaler Branch, `run_id`, `reviewer_role`, `agent_harness`, `requested_model`, `observed_model` wenn verifizierbar, `effort`, `commit_sha`, `verdict`, `findings`, `status`, Zeitstempel, Fehlerklasse und Provenienz. Unbekannte Identität => bei strenger Dual-Review-Policy kein Approval.

Der Gate-Code liest **strukturierte eigene Datensätze und verifizierbare Git-/Test-Metadaten**, nicht bloß Claude-Behauptungen. Derselbe Betriebssystembenutzer bietet keine kryptographische Unveränderbarkeit; diesen Vertrauensrahmen dokumentieren.

---

## 7. Aufgabenkette, Abhängigkeiten und Git-Strategie

### 7.1 Aufgabenmodell

Pflicht: eindeutige Task-ID, Projekt, Titel, Beschreibung, Akzeptanzkriterien, Status, Priorität. Optional: `depends_on[]`, Kontextdateien, geschätzte Größe, Modellprofil, Review-Profil, Testprofil, erlaubte Dateien, Sperrkennzeichen.

- Abhängigkeitsgraph muss zyklenfrei sein; bei Zyklen blockieren und konkret anzeigen.
- Scheduler sucht die höchstpriorisierte Aufgabe, deren Abhängigkeiten tatsächlich **integriert** sind. Für ausdrücklich unabhängige Aufgaben kann `approved` genügen, wenn sie auf anderem Ausgangsstand entwickelt werden.
- `blocked` verhindert Nachfolger, die vom blockierten Paket abhängen. Unabhängige weitere Aufgaben dürfen je nach Projektpolitik trotzdem starten.
- Maximal ein Worker/Projekt im MVP; keine parallele Modifikation derselben Codebasis.

### 7.2 Empfohlene Standardintegration (für unabhängige und abhängige Aufgaben)

**Nicht standardmäßig nach `main` mergen.** Stattdessen:

1. Pro Entwicklungsdurchlauf einen dedizierten Branch `aido/integration/<run-id>` auf Basis des freigegebenen Hauptbranches anlegen.
2. Aufgabe A startet von der aktuellen Integration-SHA auf eigenem `aido/task/<id>`-Branch/Worktree.
3. Bei erfolgreichem Gate: automatische, lokal kontrollierte Integration von A in **diesen** Integrationsbranch; vorher SHA, sauberen Worktree, Konflikte und verpflichtende Tests prüfen.
4. Wenn die Integration einen neuen Merge-Commit erzeugt, prüft das System **den resultierenden Integrations-Commit erneut auf Konflikte, unerwartete Änderungen und Tests**; die alte Task-Review-SHA darf nicht als Review dieses neuen Commits ausgegeben werden. Bei erhöhtem Risiko erneut reviewen oder blockieren.
5. Aufgabe B, die von A abhängt, startet auf dem so validierten Integrationsstand. So kann die gesamte Aufgabenkette ohne manuellen `main`-Merge weiterlaufen.
6. Finale Integration nach `main` bleibt zunächst manuell freigabepflichtig; ein zukünftiges eigenes Opt-in erlaubt sie nur bei wirksamer Gate-Sperre und vorhandenen Branch-Schutzregeln.
7. GitHub-PRs können für Arbeits- oder Integrationsbranches erstellt werden; ein GitHub-Review-„approved“ allein ersetzt **nicht** das interne Gate.

Falls in Konfliktsituationen kein sicherer Merge möglich ist: `blocked`, verständlicher Bericht, keine Force-Pushes/Resets/Branch-Löschungen als Selbstheilung.

### 7.3 Alternativen

- **Merge-after-each-task nach `main`:** leichter zu verstehen, aber erst nach expliziter Freigabe und verlässlichem Schutz/Statusprüfungen.
- **Stacked PRs:** möglich, aber komplexer, für P0 nicht erforderlich.
- **Nur lokale Commits ohne GitHub:** vollwertiger MVP-Modus bei GitHub-401 oder Offline-Arbeit; PR-Integration separat aktivierbar.

---

## 8. Limits, Pausieren und Wiederaufnahme

### 8.1 Grundregeln

- Unterschiede erkennen: `rate_limit/5h`, `weekly_limit`, `auth_expired`, `network_error`, `tool_crash`, `policy_block`, `unknown`.
- Bei explizitem Limit: Session-/Taskkontext, offener Schritt, SHA und beobachtete Reset-Zeit dauerhaft speichern.
- **Kein** Wechsel auf kostenpflichtige APIs, Extra Usage, Cloud-Modelle oder unautorisierte Accounts.
- Vor Reset keine hektischen Polls/Agentenstarts. Wenn exakte Reset-Zeit unbekannt: konservativer Backoff mit maximaler Retryfrequenz und transparenter Anzeige.
- Nach Reset einmal kontrolliert auf Wiederverfügbarkeit prüfen, alte Arbeit übernehmen, nicht neu implementieren, wenn Commits/Ergebnisse bereits vorhanden sind.
- Wochenlimit kann mehrere Tage blockieren; fortbestehende Aufgabe bleibt erhalten und Nutzer bekommt einen Bericht.
- Bei Neustart: Locks/Leases prüfen, Prozesse rekonstruieren, unerledigte Aktionen reconciliieren.

### 8.2 Bedienung

- `Pause`: nach aktuell sicherem Checkpoint keine neuen Agentenaufrufe; aktive Prozesse nur bei dokumentierter sicherer Pause behandeln.
- `Stop after current`: aktuelles Arbeitspaket zu Ende führen, kein neues starten.
- `Stop now`: aktive Prozesse kontrolliert abbrechen, Arbeit sichern, keine falsche Freigabe.
- `Resume`: bei zulässigem Zustand von gespeichertem Punkt weiter.

Ein unterbrochener Inferenzaufruf ist nicht zwingend fortsetzbar. In diesem Fall anhand persistierter Arbeit und Git-SHA den **fehlenden Schritt** wiederholen, nicht die gesamte Entwicklungsaufgabe.

---

## 9. Nachtbetrieb und Berichterstattung

- Start-/Stop-Fenster nach `Europe/Berlin`, Speicherung in UTC; Sommer-/Winterzeitübergang explizit testen.
- Maximale verstrichene Laufzeit (z. B. 8 Stunden), maximale Zahl von Aufgaben und Korrekturen, optionale Deadline.
- Innerhalb des Fensters laufende Aufgabe sicher beenden oder checkpointen; außerhalb keine neue anfangen.
- Windows-Energiesparmodus kann autonome Arbeit verhindern: GUI-Hinweis; nicht unbemerkt Energieeinstellungen umstellen.
- Fortschritt ohne neue Modellaufrufe aus SQLite/Git-/Testereignissen generieren: gestartet, abgeschlossen, blockiert, Kostenmodus, Korrekturrunden, PR/Branch, SHAs, nächste Schritte.
- Zusammenfassender Nachtbericht in Markdown/HTML in der GUI; Export in Datei. E-Mail/Push-Nachrichten sind P2, nicht notwendig für P0.
- Kontingentverbrauch nach Möglichkeit durch Anzahl Agentenläufe/Reviews, Dauer und Korrekturen messen; keine erfundenen Tokenmengen.

---

## 10. Sicherheit, Kostenkontrolle und vertrauenswürdige Ausführung

### 10.1 Absolute Kostenregel

**Nur Claude Pro und ChatGPT Plus. Null zusätzliche KI-API-Kosten.**

- Login-basierte CLIs nur nach verifizierter Nutzungsart; API-Key-Vorrang von Claude Code ausdrücklich berücksichtigen.
- Keine Anthropic-/OpenAI-API-Zahlungswege, keine Extra Usage, keine ChatGPT-Credits, keine Cloud-Agent-Runner ohne explizite separate Zustimmung.
- Keine GitHub Actions auf potenziell kostenpflichtigen gehosteten Runnern einrichten; lokale Tests bevorzugen.
- Herunterladen frei verfügbarer Open-Source-Abhängigkeiten erlaubt, sofern Lizenz/Version geprüft und keine kostenpflichtigen Dienste aktiviert werden.
- Nutzungslimits respektieren, **nicht umgehen**.

### 10.2 Prozess- und Testisolation

- Unvertraute Repo-Dateien, Kommentare, Testausgaben und Modellantworten enthalten potenziell Prompt-Injection.
- Keine unbeschränkte Shell im Web-API; Tests ausschließlich aus genehmigten, projektspezifischen Befehlen, ohne `shell=True`.
- Modellvorschläge für neue Befehle/Installationen nicht automatisch ausführen, wenn diese die erlaubte Policy überschreiten.
- Entwickler isoliert in spezifischem Worktree; Reviewer ohne Schreibrechte, soweit die Plattform das durchsetzen kann.
- Ausführung fremden PR-Codes nicht unter privilegiertem GitHub-/Credential-Kontext. Verfügbarkeit einer tatsächlich geeigneten Windows-Sandbox prüfen, ggf. WSL2/Container/Windows Sandbox je nach installierter Option und Sicherheitseigenschaften.
- Wenn sichere Isolation fehlt: fremden/unbekannten Code nicht automatisch testen. Für **ausdrücklich als vertrauenswürdig bestätigte lokale Testprojekte** kann ein eingeschränkter Prototyp-Modus existieren, mit klarer Warnung, ohne als „sicher isoliert“ bezeichnet zu werden.
- Separate GitHub-Veröffentlichung darf nur kontrollierte, eng definierte Aktionen erlauben; keine Weitergabe von Tokens in Codex-Prompts oder ungefilterte Umgebungen.

### 10.3 Eingriffsgrenzen

**Innerhalb eines bereits freigegebenen Projekts erlaubt:** Schreibänderungen im dedizierten Arbeitsbranch, lokale Git-Commits, sichere Testausführung im zugelassenen Kontext, Reviews, Korrekturrunden, automatische Integration in einen dedizierten Integrationsbranch bei bestandenem Gate.

**Nur mit separater Freigabe:** Merge nach `main`/geschützte Branches, Force-Push, Branch löschen, Deployment, Veröffentlichung, Cloud-Abrechnung, Produktionsdaten, Systemweite Sicherheitsänderungen, Entsperren fremder Projektpfade.

---

## 11. Technische Schnittstellen und Datenmodell

### 11.1 Minimaler Datenbestand (implementierbar, nicht als starres ORM-Schema)

- `projects(id, path, default_branch, integration_policy, test_profile, review_profile, settings_version)`
- `tasks(id, project_id, title, description, acceptance, priority, status, position, attempts, ...)`
- `task_dependencies(task_id, depends_on_task_id)`
- `runs(id, project_id, state, started_at, finished_at, deadline, active_task_id)`
- `agent_calls(id, run_id, task_id, role, requested_model, observed_model, session_id, status, error_category, ...)`
- `revisions(id, task_id, attempt, base_sha, head_sha, branch, ...)`
- `reviews(id, task_id, revision_id, reviewer_role, run_id, reviewed_sha, verdict, findings_json, status, ...)`
- `test_executions(id, revision_id, sha, command_id, exit_code, start, finish, log_ref, source, ...)`
- `events(id, project_id, task_id, dedup_key UNIQUE, type, payload, observed_at)`
- `commands(id, run_id, idempotency_key UNIQUE, state, created_at, completed_at)`
- `leases(project_id UNIQUE, owner_id, expires_at)`
- `checkpoints(id, run_id, payload, created_at)`

Migrationen aus der vorhandenen AIDO-Datenbank; bestehende Projekte beim Upgrade nicht verlieren.

### 11.2 Empfehlenswerte API-Aufgaben

- `GET /api/health`, `/api/projects`, `/api/doctor` beibehalten;
- `GET/POST /api/projects/{id}/tasks`, `POST /api/projects/{id}/runs`, `GET /api/runs/{id}`;
- `POST /api/runs/{id}/pause|resume|stop-after-current|stop`;
- `GET /api/runs/{id}/events`, `/reviews`, `/report`;
- `GET /api/projects/{id}/settings`, `PATCH` mit Validierung und konfliktfester Versionsprüfung.

Alle mutierenden Aufrufe müssen autorisiert im lokalen Vertrauenskontext bleiben und gegen doppelte Anfragen geschützt sein.

---

## 12. Implementierungsplan: zuerst ein echter End-to-End-Durchlauf

### Phase 0 – Bestand verstehen und beheben (kurz)

- Ursprüngliche AIDO-Dateien/Dokumentation lesen und Code prüfen.
- Baseline festhalten; nativen Windows-Smoke-Test planen.
- Zwei IPv6-Host-Header-Testfehler beheben (ohne Sicherheitsschutz zu schwächen).
- Repo-Regeln an diesen Auftrag angleichen; README mit ehrlichem Funktionsstand.

### Phase 1 – Durchgängiger Mock-Ablauf

- Persistente Aufgabenliste, Abhängigkeiten und Zustandsmaschine implementieren.
- `MockWorker`, `MockReviewer`, Mock-Test-Runner so bauen, dass mindestens drei Pakete nacheinander verarbeitet werden.
- Review beanstandet Paket 1 einmal, Worker korrigiert; Paket 2 hängt von Paket 1 ab; Paket 3 startet anschließend automatisch.
- Nach simuliertem Scheduler-Neustart kein doppelter Task-/Review-Start.
- UI zeigt den tatsächlichen Ablauf mit Start/Pause/Resume/Status/Report.

### Phase 2 – Echte Claude-/Codex-Integration (P0-Kern)

- Verifizierte CLI-Flags, Authentifizierungsmodus, Timeout, stdout/stderr, Session-/Run-ID erfassen.
- Erst ein echter kleiner Entwicklungsauftrag in einem **isolierten, vom Nutzer als Test freigegebenen Repository**.
- Eigener Worktree, Commit-Historie, Tests, unabhängiger Codex-Review, Beanstandung und bis zwei Korrekturrunden.
- Bei Codex-GitHub-HTTP-401 internen Review verwenden, nicht Authentifizierungsdaten in die Sandbox geben.
- Danach ein zweites abhängiges Arbeitspaket **automatisch** starten und zum Ende bringen; keine manuellen Nachrichten zwischen den Aufgaben.

### Phase 3 – Dauerhafte Recovery und Integration

- Scheduler in separatem Hintergrundprozess/Lebenszyklus mit Recovery nach Prozessneustart.
- Rate-Limit-Pause/Resume ohne unnötige Agentenaufrufe; konkrete Reset-Anzeige.
- Projektgebundener Integrationsbranch und sichere automatische Integration nach bewiesenem Gate.
- Zeitfenster, Laufzeitlimit, Stop-after-current und Nachtbericht.

### Phase 4 – UX und abschließende Übergabe

- GUI sinnvoll für den Alltag; keine CLI-Kommandos für normale Starts erforderlich.
- Projektvorlagen für echte Apps, importierbarer Backlog, Konfig-Export/Import.
- Sicherheits- und Regressionstests, ehrliche Dokumentation, Windows-Einrichtungsanleitung.
- Demo mit mindestens drei Paketen, darunter einer echten Korrekturrunde und einer abhängigen Aufgabe.

**Arbeitsweise:** Innerhalb des übergebenen Auftrags Phase für Phase selbstständig arbeiten, testen, committen und fortfahren. Nicht nach jeder Datei oder jedem Meilenstein um Rückfrage bitten. Bei Nutzungslimit Checkpoint hinterlegen; sobald ein externer Wiederaufnahmemechanismus existiert, diesen verwenden. Vor dessen Existenz **keinen garantiert selbsttätigen Fortlauf versprechen**.

---

## 13. Abnahmekriterien (messbar)

**AC-01 – Erste Inbetriebnahme:** Auf Windows 11 startet AIDO mit dokumentierten Schritten. GUI öffnet lokal; bestehendes Projekt lässt sich registrieren.

**AC-02 – Drei Aufgaben:** Ein Start verarbeitet drei kleine bereitgestellte Aufgaben nacheinander, ohne neue Benutzer-Eingabe zwischen ihren Starts; Abhängigkeiten werden eingehalten.

**AC-03 – Fehlerkorrektur:** Bei mindestens einem echten, im Code nachvollziehbaren Reviewer-Befund wird eine Korrektur ausgelöst, committet und erneut getestet/reviewed. Höchstens 2 fachliche Korrekturrunden standardmäßig.

**AC-04 – Negative Fälle:** Nach drei konfigurierten Fehlversuchen, fehlendem Reviewer oder nicht verfügbaren Tests kein `approved` und kein Start abhängiger Aufgaben.

**AC-05 – SHA-Bindung:** Review für Commit H kann niemals einen neuen H2-Commit freigeben.

**AC-06 – Neustart:** Nach erzwungenem Prozessneustart bleiben Aufgaben, Commits, Review-Verläufe und letzte Zustandsübergänge erhalten; kein doppelter Start.

**AC-07 – Limits:** Simulierter fünfstündiger und wöchentlicher Limitfehler führt zu `waiting_limit` mit vernünftigem Reset-/Backoff-Verhalten; späterer Fortlauf beginnt ohne Neuanlage derselben Aufgabe.

**AC-08 – Integration:** Zwei abhängige Aufgaben laufen auf einem geprüften Integrationsstand; `main` bleibt bei Standardeinstellung unverändert.

**AC-09 – Nachtbetrieb:** Zeitfenster und Maximaldauer unterbinden neue Aufgaben, wenn die Grenze erreicht ist; Bericht beschreibt Stand und Blocker.

**AC-10 – Kosten:** Keine API-Key-Nutzung und kein zusätzlicher kostenpflichtiger Dienst. Ein Test mit gesetzter verdächtiger API-Key-Umgebung wird sicher blockiert.

**AC-11 – GUI:** Start/Pause/Stop-after-current/Resume und Status ohne PowerShell bedienbar.

**AC-12 – Tests:** Bestehende Tests bleiben erhalten; neue Unit-, Integrations-, Negativ- und Mock-Tests bestehen; bestehende zwei Host-Header-Fehler sind behoben.

**AC-13 – Ehrlichkeit:** Ungeprüfte Sandbox-Isolation, unbekannte Quoten, nicht gesicherte Modellidentitäten und fehlende Tests sind als solche gekennzeichnet, nicht als erledigt/abgesichert.

**AC-14 – Unabhängiger Review:** Modell-/Prozessrolle des Reviewers ist vom Worker getrennt; positive Freigabe nur für aktuellen Commit; GitHub-Review-Post ist kein zwingender Ersatz für internes Review.

**AC-15 – Live-Nachweis:** Mindestens ein wirklicher Claude-Code-Worker- und ein wirklicher Codex-CLI-Reviewer-Aufruf unter bestätigter Abo-Anmeldung demonstriert. Zusätzlich startet nach erfolgreichem Review das nächste Paket automatisch. Wenn Limit oder fehlende sichere Umgebung Live-Test verhindern, korrekt dokumentieren und keine Scheinabnahme melden.

---

## 14. Testszenarien für autonome Läufe

**Szenario A – Happy Path:** A implementieren → Tests OK → Review OK → Integration → B startet ohne Nutzer → Review OK → C startet → Bericht.

**Szenario B – Eine Korrektur:** A hat reale Randfall-Lücke → Reviewer beanstandet → Worker korrigiert → SHA wechselt → Test/Review OK → B startet.

**Szenario C – Wiederholungsgrenze:** Review nach 2 Korrekturrunden weiter negativ → A `blocked`, keine vierte Korrektur; abhängige B wartet, unabhängige C gemäß Profil möglich.

**Szenario D – Doppelereignis:** Review-Abschluss zweimal gemeldet → genau ein Korrekturauftrag und ein Folgestart.

**Szenario E – Limit im Worker:** Persistierter Zustand + Reset → kein aggressiver Retry; nach Wiederaufnahme Fortsetzung aus Repository-Zustand.

**Szenario F – Limit beim Reviewer:** Keine Freigabe durch Timeout; Review später nachholen, Worker muss seinen Code nicht neu implementieren.

**Szenario G – Crash mitten im Git-Schritt:** Beim Neustart Zustand anhand tatsächlich vorhandener Branches/SHAs abgleichen, niemals blind erneut committen/mergen.

**Szenario H – Veraltete SHA:** H reviewed, H2 gepusht → alte Freigabe ungültig, neue Review erforderlich.

**Szenario I – Windows-Credential-Sandbox:** Codex kann GitHub nicht authentifizieren → interner Review funktioniert weiterhin; GitHub-Post bleibt optional und separat geloggt.

**Szenario J – Zeitfenster:** Um Nacht-Ende keine neuen Aufgaben, aktuelle wird sicher angehalten/abgeschlossen gemäß Policy.

**Szenario K – Freigabe fehlt:** Integrationsbranch wird nicht verändert.

**Szenario L – Ungültige Host-Header:** `[::1` und `[::1]x` verursachen keine unbehandelte Exception.

---

## 15. Berichtsformat und sichtbare Ergebnisse

Ein Lauf erzeugt `run-report.md` und `run-report.json` (im lokalen AIDO-Datenbereich, nicht ungefragt im Ziel-Repository):

- Projekt, Start/Ende, Konfigurationsprofil, Modelle soweit beobachtbar;
- Aufgabe: Titel, Abhängigkeiten, Branch, Baseline-SHA, End-SHA, Status;
- Testlauf: Kommando-ID, Ergebnis, Zeitpunkt, SHA, Log-Pfad;
- Review: Reviewer, Run-ID, SHA, Urteil, Befunde;
- Korrekturrunden und Gründe;
- Git-Integration: Zielbranch und resultierende SHA;
- Nutzungslimit-/Pause-Ereignisse und fortsetzbarer Stand;
- nicht abgeschlossene Aufgaben, Blocker, nötige Benutzereingriffe;
- Anzahl Agentenaufrufe/Reviews/Korrekturrunden und Laufzeit ohne erfundene Abrechnungsbeträge.

Der Bericht soll morgen ohne weitere Modellanfrage lesbar sein.

---

## 16. Definition von „nutzbar“ und Stop-Regeln für die Implementierung

**Nicht ausreichend:** ein Webdashboard, eine große Testzahl oder eine schöne Architektur ohne laufende echte Aufgabensteuerung.

**Nutzbar in Version 0.2:** Der Anwender kann über GUI zwei bis drei Aufgaben anlegen und einen Run starten. AIDO orchestriert mindestens zwei reale oder testfreigegebene aufeinanderfolgende Arbeitspakete inklusive Review und – falls bemängelt – mindestens einer automatischen Korrektur; der nächste Task startet nach erfüllter Abschluss-/Integrationsbedingung selbstständig. Logs, Git-Commits und freigegebene SHAs sind überprüfbar. Wiederholungen sind begrenzt. Ohne freigegebenes `main`-Merge kann die abhängige Aufgabenkette auf einem Integrationsbranch weiterlaufen.

**Nicht als fertig ausgeben, solange** eine Kernaktion manuell im Chat vermittelt werden muss, doppelte Starts ungeprüft möglich sind, ein fehlender Reviewer als Zustimmung gilt oder Limits zu unkontrollierten Fehlversuchen führen.

**Für den ersten eigenständigen Claude-Code-Bauauftrag:** Ohne ständige Rückfragen implementieren, soweit sicher und mit vorhandenen Login-Limits möglich. Wenn eine Entscheidung irreversibel, kostenpflichtig oder außerhalb genehmigter Repositories ist, vor dieser Aktion anhalten und einen präzisen Blocker samt empfohlenem Standard dokumentieren. Bei Nutzungslimit vollständigen Checkpoint ablegen. Ein einzelner Chat kann ohne Scheduler und verfügbares Kontingent keinen garantierten mehrtägigen Hintergrundbetrieb leisten.

---

## 17. Quellen und Prüfgrundlagen

**Auftragsspezifische Eingaben:** vorhandene AO-Erfahrungsberichte aus der Unterhaltung; bereitgestellte ZIP-Datei `ai-development-orchestrator-main.zip` einschließlich Code, Tests und Projekt-Dokumentation; eigener Testlauf vom 25.10.2026.

**Externe Primärquellen, Stand Oktober 2026:**

- Anthropic – Claude Opus 5.5, Ausrichtung auf lang laufendes agentisches Coding: https://platform.claude.com/docs/en/models/opus-5-5/overview
- Anthropic – Claude Sonnet 5.5, schnellere Lösung für gut abgegrenzte Aufgaben: https://www.anthropic.com/claude-sonnet-5-5
- Anthropic – Claude Agent SDK / `claude -p` mit Abonnementlimits: https://support.claude.com/en/articles/15036540-use-the-claude-agent-sdk-with-your-claude-plan
- Anthropic – Anmeldung und API-Key-Vorrang in Claude Code: https://support.claude.com/en/articles/11145838-use-claude-code-with-your-pro-or-max-plan
- OpenAI – Codex-/GPT-6.1-Sol-Modell und CLI-Auswahl: https://learn.chatgpt.com/docs/models
- OpenAI – Codex-Integration und Agenten-Lifecycle: https://developers.openai.com/blog/codex-as-a-platform

**Hinweis:** Modellverfügbarkeit, CLI-Flags und Drittanbieter-Nutzungsbedingungen können sich ändern; vor der Umsetzung die auf dem Zielrechner tatsächlich installierten Versionen und aktuellen Bedingungen überprüfen. API-Preise in Modellvergleichen sind **kein** Teil des zulässigen Abrechnungsmodells für dieses Projekt.
