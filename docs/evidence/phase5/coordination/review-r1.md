# Unabhängige Review R1 – GPT-6.1 Sol / High Effort

Native Codex-Agentensitzung mit frischem Kontext (`fork_turns=none`), explizit
`model=gpt-6.1-sol`, `reasoning_effort=high`. Bericht des unabhängigen Reviewers:

VERDICT: **CHANGES_REQUESTED**

Geprüfter Commit: **`ed75e58cfddda323b998f8bf0dd0be848f7c48fb`**
Basis: `49af1fbeec714c0b5541f84b7d590b8b8f3c985e`
Branch: `fix/update-write-coordination`
Prüfkontext: **vollständig für diesen Änderungsumfang (`context_complete = true`)**.

Die beiden ursprünglichen Major-Befunde sind behoben. Die verlegte Plan-Recovery
erzeugt jedoch zwei blockierende Funktions- und Synchronisationsfehler. Keine
Freigabe dieses Commits.

| Ursprünglicher Befund | Bewertung | Begründung |
|---|---|---|
| A: Bereits eingelassene, verzögerte HTTP-Schreibanfrage kann nach Schutzübergang noch bestätigt und später zurückgesetzt werden | **FIXED** | Die gemeinsame Operationslease umfasst den vollständigen ASGI-Aufruf. Eine laufende Anfrage verhindert die exklusive Update-Reservierung; nach erfolgreicher Reservierung verweigert die dauerhafte Barriere neue Schreibanfragen. |
| B: Eigenständiger CLI-Scheduler ignoriert die Updatesperre | **FIXED** | Initialisierung/Migration sowie Scheduler-Lease-Erwerb, Recovery und Arbeitsschritte werden koordiniert. Die Scheduler-CLI erhält auch mit geerbten Launcher-Variablen keine Bootstrap-Ausnahme. Generationen sperren bereits initialisierte alte Prozesse nach einem Datenwechsel. |

## F1 — major: Ohne eingebetteten Scheduler bleiben abgebrochene Planungen dauerhaft aktiv

Fundstelle: `src/aido/web/app.py:264–265`; zusammen mit
`src/aido/engine/service.py:119–120` (Zeilen am geprüften Commit).

`create_app()` führt keine Plan-Recovery mehr aus. Die einzige automatische
Wiederherstellung liegt jetzt beim Scheduler-Lease-Erwerb. Im unterstützten Betrieb
mit `scheduler_enabled: false` erfolgt dieser Erwerb nicht.

Reproduzierbarer Ablauf:

1. Eine manuell gestartete Planung hinterlässt nach einem Prozessabbruch einen Plan
   mit Status `running`.
2. Der Webserver wird mit weiterhin deaktiviertem Scheduler neu gestartet.
3. Der Plan bleibt `running`, obwohl kein Planerthread existiert.
4. Abbrechen ändert nichts: `PlanningService.cancel()` kann ohne lokalen Thread nur
   einen wartenden Plan stornieren. Verwerfen wird für `running` abgewiesen.
5. Eine neue Planung desselben Projekts wird wegen des vorhandenen aktiven Plans
   abgewiesen. `UpdateService.blockers()` verhindert außerdem Updates wegen der
   vermeintlich laufenden Planung.

Die unabhängige Probe bestätigte sämtliche Schritte auf einer temporären Datenbank.
Ein normaler Web-Neustart behebt den Zustand nicht. Ein zusätzlicher Scheduler-Start
wäre ein außerhalb dieses Betriebsmodus erforderlicher Eingriff.

Erforderlich ist eine sichere Recovery auch beim Webbetrieb ohne Scheduler, ohne
dabei noch lebende fremde Planer zu verändern.

## F2 — major: Scheduler-Lease-Erwerb erklärt einen lebenden HTTP-Planer fälschlich für unterbrochen

Fundstelle: `src/aido/engine/service.py:119–120`; ausgeführte Pauschaländerung in
`src/aido/storage/engine.py:1328`.

Die Scheduler-Lease beweist nicht, dass alle Planer verwaist sind. Manuell gestartete
HTTP-Planer halten ihre eigene gemeinsame Operationslease und benötigen keine
Scheduler-Lease. `PlanningService.recover()` setzt dennoch sämtliche `running`-Pläne
auf `failed`.

Ein betroffener Ablauf ist der verzögerte erste Scheduler-Erwerb eines bereits
erreichbaren Webservers: beispielsweise nach einer zunächst geschlossenen
Updatebarriere oder nach Warten auf einen anderen Scheduler. Beginnt vorher eine
manuelle Planung, trifft die anschließende Recovery deren lebenden Thread.

Unabhängig reproduziert:

1. Einen Plan über die originale `_launch()`-Implementierung starten und seinen
   kontrollierten Hintergrundthread anhalten.
2. Eine Schedulerinstanz erstmals ihre Lease erwerben lassen.
3. Ergebnis: Erwerb erfolgreich; der weiterhin lebende Plan wird `failed`.
4. Eine zweite Planung desselben Projekts wird dadurch zugelassen.
5. Der ursprüngliche Thread läuft weiter und speichert anschließend wieder `ready`.

Die gemeinsamen DataGate-Leases verhindern diesen Konflikt nicht: Planer und Recovery
dürfen sie gleichzeitig halten. Das Ergebnis sind falsche Fehlerzustände und
zugelassene Doppelplanung; bei echten Planern können dadurch zusätzliche Modellaufrufe
entstehen. Echte Modellaufrufe wurden für die Probe nicht ausgeführt.

Recovery muss nachweisen, dass kein betroffener Planer mehr arbeitet. Ein gewöhnlicher
gemeinsamer Scheduler-Lease-Erwerb genügt dafür nicht.

## Weitere Sicherheitsbewertung

In den übrigen geprüften Änderungspfaden fand der Reviewer keinen weiteren belegten
Major- oder Critical-Befund. Geprüft wurden insbesondere Operationsgrenzen,
Hintergrundplanung, Migration, Snapshot/Restore, fehlgeschlagene Vorbereitung und
Bestätigung, Prozessabbruch und Neustart, Generationen, Starttokens,
Installationszuordnung, Sperrreihenfolge sowie Protokollkompatibilität.

Die eigene Cancellation-Probe verwendete den tatsächlichen
`create_app()`-/FastAPI-/Starlette-Stack mit einer kontrollierten synchronen POST-Route.
Sowohl einmaliges als auch wiederholtes `asyncio.Task.cancel()` ließ die Operationslease
bis zum Ende der Threadpool-Arbeit bestehen. Ein exklusiver Wartungszugriff wurde
währenddessen korrekt verweigert. Für diesen Stack ist damit kein Cancellation-Bypass
belegt.

## Prüfumfang und tatsächlich ausgeführte Prüfungen

Der vollständige Diff aller **21 geänderten Dateien** wurde gelesen, einschließlich
sämtlicher Test- und Dokumentationsänderungen. Zusätzlich wurden die relevanten
tatsächlichen Implementierungen in CLI, Webmiddleware und Routern, Datenbankzugriff,
Scheduler, Planer, Updater-Service, Installation und Launcher sowie die angrenzenden
Git-/Finalize-/Checkpoint-Pfade geprüft. Gelesen wurden auch `CLAUDE.md`,
Produktspezifikation, Architektur, Sicherheitsdokumentation, Checkpoint,
Updater-Dokumentation und die benannten Review-/Koordinationsnachweise.

Eigene ausführbare Proben:

* `.p2/review_ed75e58_cancel.py`: zwei Cancellation-Szenarien auf dem Host über die
  vorhandene Freigabegrenze; beide hielten die Sperre korrekt.
* `.p2/review_ed75e58_planning.py`: verwaister Plan beim Web-Neustart ohne Scheduler
  sowie lebender Plan beim Scheduler-Erwerb; beide Befunde reproduziert.

Die Planungsprobe simulierte den nach einem Absturz persistierten Datensatz und
ersetzte die eigentliche Planerarbeit durch einen kontrollierten Thread.
Datenbank-, Lease-, Recovery- und Zustandsänderungspfade waren die Originalimplementierungen.
Sie belegt keinen echten Modell- oder Betriebssystemabsturzlauf.

Die vollständige Suite wurde unabhängig **nicht erneut ausgeführt**; der Hauptagent
führt sie gesondert aus. Die vorhandenen Nachweise unterscheiden Testarten, frühere
Fehlläufe und Plattformgrenzen nachvollziehbar. Sie deckten die beiden hier gefundenen
Recovery-Fälle noch nicht ab.

Der Reviewer änderte keinen Produktcode, keine Tests, Dokumentation, vorhandenen
Dateien oder Git-Refs. HEAD blieb `ed75e58`; `git status --short` blieb leer.
Keine externen Netzwerk-, Cloud-, Modell-, Release- oder Merge-Aktionen; lediglich
die oben ausgewiesene lokale ASGI-/Loopback-Probe. Freigabe erfordert einen neuen
Commit und eine unabhängige Nachprüfung der begrenzten Korrekturen.
