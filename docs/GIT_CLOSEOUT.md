# Git-Abschluss: freigegebene Bereinigung abgeschlossen (29.10.2026)

Nach ausdrücklicher Nutzerfreigabe wurde main ausschließlich von 6db5973 auf exakt
`fa22d4be89d30c7c707658027b2d55105a87f775` fast-forwardet und normal gepusht.
Lokales main, origin/main und unabhängige Live-Abfrage bei GitHub bestätigen diese SHA.
**Alle zehn freigegebenen lokalen und fünf Remote-Branches gelöscht; keine Auslassung.**
Nur die genehmigten Referenzen geändert, sämtliche 103 vorher erreichbaren Commits
weiterhin erreichbar, alle anderen Branch-/Sicherungsrefs identisch. Drei bestehende
Bundles/hashgleich verifiziert, 49 direkte lokale Nachweisdateien unverändert;
fsck sauber, beide externen AIDO-Worktrees unverändert und sauber. Keine Altdateien,
Backups, Tags oder Releases entfernt/erstellt und stabile Installation unverändert.

Vollständiger [Ausführungsnachweis mit Einzelresultaten und endgültigem Inventar](evidence/git-cleanup-execution-20261029/README.md).
Dieser Nachweis samt aktualisierter Übergabe liegt als nachfolgender **lokaler**
Dokumentationscommit auf dem erhaltenen `docs/git-closeout-20261029`; main bleibt
exakt fa22d4b. Kein zusätzlicher main-Push. Eine spätere Integration dieses Nachweises
wäre separat freizugeben; keine offene genehmigte Git-Operation mehr.

Claude liest die aktuelle lokale Übergabe und erstellt neue Entwicklungsbranches
von **main**. Code-/Architektur-/Dokumentationsanalyse sowie anschließend separat
geplantes Ollama sind die nächsten Phasen; nichts davon hier implementiert.

Die folgende Entscheidungsvorlage ist der unveränderte historische Vorbereitungsstand.
Ihre Freigabevorbehalte, Branchzahlen und ausstehenden Operationen sind durch den
obigen Ausführungsnachweis überholt.

---

# Historische Entscheidungsvorlage vom 29.10.2026

**Vorbereitung abgeschlossen; keine Löschung und keine weitere main-Änderung ausgeführt.**
Gemeinsame Basis ist `main` bei `6db597361683cd842f5f8c13821f75a3bc056b42`.
Arbeitsbranch dieser Sitzung: `docs/git-closeout-20261029`, ab
`321694eb966cb265a90a305c541c3e6b49ec2080`. Der Abschlusscommit dieses Berichts ist
mit `git rev-parse docs/git-closeout-20261029` festzustellen; er enthält nur Dokumentation.
Der Bericht beschreibt die Lage **vor** einer etwaigen späteren Freigabe/Ausführung.

## 1. Verifizierter Ausgangszustand

- Sauberer Arbeitsbaum auf `docs/main-integration-handoff-20261029` bei
  `321694eb966cb265a90a305c541c3e6b49ec2080`, genau ein Commit vor main.
- Lokales main, origin/main und live abgefragtes GitHub-main identisch bei 6db5973.
  GitHub-Standardbranch und symbolisches origin/HEAD zeigen auf main.
- 19 ursprüngliche lokale Branches, sechs tatsächliche GitHub-Branches, sechs
  Trackingbranches plus origin/HEAD. Ein eigener neuer lokaler Arbeitsbranch ergibt
  jetzt 20 lokale Branches. Keine Tags, Stashes, PRs (auch keine geschlossenen) oder
  GitHub-Releases. Keine weiteren benannten Ref-Namespaces gefunden.
- Ein Hauptworktree und zwei externe Taskworktrees der stabilen AIDO. Alle drei
  bei ihrer Prüfung sauber. `git worktree prune --dry-run --verbose` ohne Ausgabe;
  keine erkennbar verwaisten registrierten Worktrees. Nichts geprunt.
- Zwei bestehende Bundles, ihre Hashes und vollständige Objektgeschichte geprüft.
  `git fsck --full --no-reflogs`: Exit 0, keine Meldungen. Keine Garbage-Collection.
- IR-1-Reviewbericht tatsächlich gelesen: **APPROVED für exakt 6db5973**, begrenzte
  Nachprüfung der Sicherheitskorrektur, kein neuer Gesamtreview aller Produktfunktionen.
  Originalbericht jetzt zusätzlich unverändert [versioniert](evidence/ir1/independent-review-6db5973.md).
- JUnit-Dateien selbst ausgewertet: A 536 Fälle = 508 bestanden + 28 Skips,
  B 211 bestanden, keine Fehler/Failures; zusammen **719 passed, 28 skipped**.
  Unabhängiger gezielter Lauf: **149 passed**, keine Fehler/Skips. Historische Hostläufe,
  in dieser Sitzung keine neue Produkttestsuite, Sandbox- oder Modellprüfung.
  `git diff b413274 HEAD -- src tests pyproject.toml` leer.

Maschinenlesbare lange SHAs, Vorfahren-/Differenzzahlen, einzigartige Commits,
Bundleköpfe und JUnit-Hashes: [inventory.json](evidence/git-closeout-20261029/inventory.json).
Live-Abfrage vom 29.10.2026, 01:24 UTC: [remote.json](evidence/git-closeout-20261029/remote.json).
Das lokale Inventar wurde vor dem neuen Dokumentationscommit aufgenommen; daher
zeigt auch der neu angelegte Branch dort noch auf seinen Startcommit 321694e.

## 2. Offener Dokumentationscommit und vorbereitete Integration

321694e hat genau einen Elterncommit, 6db5973. Sein vollständiger Diff wurde gelesen:
`IMPLEMENTATION_CHECKPOINT.md`, `docs/SESSION_HANDOFF.md` und der neue
Integrationsnachweis `docs/evidence/consolidation-20261029/README.md`, insgesamt
161 Einfügungen und zwei entfernte Zeilen. Keine Produkt-, Test- oder Konfigänderung.
Die Integrations-SHAs, Bundlehashes, Reviewentscheidung und Testzahlen stimmen mit
den vorhandenen Objekten/Artefakten und der heutigen Live-Abfrage überein.
Historische Prozessabwesenheit und damalige Ausführung werden anhand der Protokolle
bestätigt, nicht als heute selbst beobachtet ausgegeben.

Der Commit ist korrekt, allein aber noch kein vollständiger Git-Abschluss:
`GIT_CONSOLIDATION.md`, Release-Vorbereitung und README nannten weiterhin den alten
main-/Freigabestand. Diese unmittelbaren Übergabewidersprüche korrigiert der neue
Branch, der 321694e unverändert als Vorfahren erhält. Der ursprüngliche offene
Dokumentationsbranch bleibt unangetastet. Historische Berichte bleiben erkennbar historisch.

Vorschlag nach Freigabe: main **per Fast-Forward von 6db5973 auf die feste
Abschluss-SHA von `docs/git-closeout-20261029`**, anschließend normaler Push nach
origin/main. Kein Squash, Cherry-Pick, Rebase oder neuer Mergecommit nötig.
Der Vergleich `git diff main <Abschluss-SHA> -- src tests pyproject.toml` muss leer
bleiben. Auch der gesamte Dateipfadvergleich muss ausschließlich Markdown- und
JSON-Nachweise zeigen. Dokumentationsnachfolger erweitern den Codereviewumfang nicht.

## 3. Vollständige lokale Branchklassifikation

A = vollständig integriert und entbehrlich; B = nicht integrierte Änderungen;
C = historisch/Sicherung; D = aktiv benötigt; E = unklar. Mehrfachkennzeichnung
zeigt unterschiedliche Gründe; maßgebliche Kategorie zuerst. „Nur dort“ ist die
Anzahl `main..Branch`, keine Zahl fehlender Produktfunktionen. „Ja“ bei Erreichbarkeit
bezieht sich auf die **gesamte Spitze**, nicht nur ähnliche Einzelpatches.

| Lokaler Branch | Exakte Spitze beim Inventar | Von main erreichbar / nur dort | Kategorie und Entscheidung |
|---|---|---|---|
| `main` | `6db597361683cd842f5f8c13821f75a3bc056b42` | ja / 0 | D: gemeinsame Basis, behalten |
| `feat/autonomous-orchestrator` | `599a189e6046bbb8d51960a0d2722aa94ab82e12` | ja / 0 | A: L1 |
| `feat/phase3-autonomy` | `133b1cc7b362adc9ed5873e088b7b72d687211b6` | ja / 0 | A: L2 |
| `feat/phase4-github-selfdev` | `4cc49d127a545ee5cffda9020931de090909880a` | ja / 0 | A: L3 |
| `feat/phase5-routing-updater` | `10fc9e39766df0e93c94415d5070a5d42c3edc9c` | ja / 0 | A: L4 |
| `fix/phase5-closeout` | `49af1fbeec714c0b5541f84b7d590b8b8f3c985e` | ja / 0 | A: L5 |
| `fix/update-write-coordination` | `84210634dac2513fb025eee784fa0eabbd789105` | ja / 0 | A: L6 |
| `fix/ir1-integration-gate` | `6db597361683cd842f5f8c13821f75a3bc056b42` | ja / 0 | A: L7, exakt main |
| `docs/shared-agent-instructions-20261028` | `2fe55ae80c74fa6deb255f869dc1ea10cc628253` | ja / 0 | A: L8 |
| `prep/main-release-20261028` | `4890dbedbc0409c01061b29ba69ccc6c76f8d906` | ja / 0 | A: L9, überholter Kandidat vor IR-1 |
| `docs/main-integration-handoff-20261029` | `321694eb966cb265a90a305c541c3e6b49ec2080` | nein / 1 | B: L10 erst nach genehmigter Dokumentationsintegration |
| `docs/git-closeout-20261029` | Start `321694eb966cb265a90a305c541c3e6b49ec2080`; Abschluss siehe `git rev-parse` | nein / zunächst 1, nach Abschluss 2 | D/B: hier ausgecheckt, eigene aktuelle Vorbereitung, behalten |
| `aido/integration/20261026-181233-5c26` | `db936170c89d3b47ef8a92dd980e2839c9af1635` | ja / 0 | C: Basis des Fehlversuchs, Run-Zuordnung der alten stabilen AIDO erhalten |
| `aido/integration/20261026-183155-33b2` | `807fa8b3c2bb77abcae4f44d9d2d1a0d1c5f74a4` | ja / 0 | C: erfolgreicher Selbstentwicklungslauf, alte Run-Zuordnung erhalten |
| `aido/task/t1-20261026-181233-5c26-a1` | `89e0c5c99337fefa081130b43222cb7ef5545be3` | nein / 2 | D/B/C: externer Worktree, historischer eigenständiger Fehlversuch, behalten |
| `aido/task/t1-20261026-183155-33b2-a3` | `807fa8b3c2bb77abcae4f44d9d2d1a0d1c5f74a4` | ja / 0 | D/C: externer Worktree und Laufnachweis, behalten |
| `archive/recovered-wip-20261028-17dd40e` | `17dd40e7f24176a849eac54eaabe4514d3530f2e` | nein / 2 | C/B: WIP samt Index-Eltern, behalten |
| `archive/recovered-wip-20261028-7bbee73` | `7bbee7327341932059f08703786ecb00158401a6` | nein / 2 | C/B: GitHub-WIP samt Index-Eltern, behalten |
| `archive/recovered-wip-20261028-c09a07a` | `c09a07a4925a0932c2c2a20910349ed8639c4839` | nein / 2 | C/B: erweiterter GitHub-/GUI-/Test-WIP, behalten |
| `backup/main-before-consolidation-20261028` | `7f876b345ed52bf40d21e22df2c29cad9d489224` | ja / 0 | C: ursprünglicher main, mindestens bis Release und erfolgreicher stabiler Einführung behalten |

Kein Branch bleibt hinsichtlich seiner Git-Inhalte Kategorie E. Die spätere
Entbehrlichkeit der stabilen Run-/Worktreezuordnungen ist **nicht** abschließend
geklärt; deshalb bleiben diese Referenzen vorsorglich erhalten. Keine reale
AIDO-Datenbank zur Klärung geöffnet.

### Inhaltliche Abgrenzung der nicht integrierten Stände

- Fehlversuch: einzigartige Commits `75fa5bad0130abb8fc8e664d2312e58415fd27ac`
  und `89e0c5c99337fefa081130b43222cb7ef5545be3`. `git cherry main <Taskbranch>`
  markiert beide mit `+`. Gesamtdiff des Versuchs gelesen und mit 807fa8b verglichen:
  Schlüsselpräsenz und Reihenfolge der Routingzweige unterscheiden sich von `p.get(...)`;
  Testdateien ebenfalls verschieden. Keine bloß übersehene identische Integration.
  Nicht zusätzlich übernehmen und nicht als vollständig integriert löschen.
- WIP 17dd40e: vier geänderte Dateien; direkter Dateivergleich mit dem in main
  enthaltenen 67c7282 ist leer. Inhalt wurde später übernommen, WIP-/Indexhistorie
  selbst bleibt einzigartig. Daher trotz Inhaltsgleichheit C statt Löschvorschlag.
- WIPs 7bbee73/c09a07a: github.py ist zwischen beiden exakt gleich; c09a07a enthält
  zusätzlich GUI- und GitHub-Tests. Der Diff enthält frühe PR-Nachweise und
  Check-Fehlermeldungen. Später durch 6e7d64f und Sicherheitsnachfolger ersetzt;
  keine vollständige Baum-/Patchgleichheit zu main behauptet. Ihre alten
  Sicherheits-/Darstellungsstände sollen nicht zurückintegriert werden.
- 321694e und der neue Abschluss sind ausschließlich Dokumentation. Keine offene
  Produktentwicklung zur späteren Codeanalyse zu übernehmen.

## 4. Konkrete lokale Löschliste zur Freigabe

Die SHAs sind die vollständigen Spitzen aus Abschnitt 3, nicht nur Beispiele.
Für **jede** Zeile L1–L9 gilt überprüft: Spitze von main erreichbar, **0 einzigartige
Commits**, keine fehlenden Änderungen durch Nichtintegration, kein Worktree darauf.
Ein alter Baum unterscheidet sich naturgemäß vom heutigen main; das ist kein
eigenständiger nicht übernommener Entwicklungsstand. Keine offene PR abhängig.

| ID | Exakter lokaler Branch | Auf GitHub? | Warum entbehrlich / verbleibende Wiederherstellung |
|---|---|---|---|
| L1 | `feat/autonomous-orchestrator` | ja, R1 | ursprüngliche Featurekette in main; main + beide alten Bundles |
| L2 | `feat/phase3-autonomy` | ja, R2 | nachfolgende Entwicklung enthält Spitze; main + beide alten Bundles |
| L3 | `feat/phase4-github-selfdev` | ja, R3 | nachfolgende Entwicklung enthält Spitze; main + beide alten Bundles |
| L4 | `feat/phase5-routing-updater` | ja, R4 | inklusive späterer Sicherheitskorrekturen integriert; main + beide alten Bundles |
| L5 | `fix/phase5-closeout` | ja, R5 | historischer Korrekturstand vollständig integriert; main + beide alten Bundles |
| L6 | `fix/update-write-coordination` | nein | Koordination vollständig integriert; main + beide alten Bundles |
| L7 | `fix/ir1-integration-gate` | nein | exakt main, Reviewbericht dauerhaft versioniert; main + ergänzendes Abschlussbundle |
| L8 | `docs/shared-agent-instructions-20261028` | nein | Regeln in main; main + beide alten Bundles |
| L9 | `prep/main-release-20261028` | nein | Vorbereitung durch korrigiertes main überholt; main + consolidation-ready-Bundle |
| L10, bedingt | `docs/main-integration-handoff-20261029` | nein | SHA 321694e, aktuell 1 einzigartiger Dokumentationscommit; **erst nach FF des Abschlusses nach main** 0; kein Worktree mehr darauf; Abschlussbranch + ergänzendes Bundle, danach auch main |

L1–L9 sind schon jetzt technisch entbehrlich; gebündelte Ausführung sinnvoll nach
Dokumentationsintegration. L10 braucht zwingend die genannte Bedingung. Der aktive
neue Abschlussbranch wird in dieser Bereinigung nicht gelöscht.
Alle Archiv-, Backup- und `aido/*`-Branches sind von der Liste ausgeschlossen.

## 5. Vollständige Remote-Bestandsaufnahme und Löschliste

Remote meint echte `refs/heads/*` auf GitHub. `origin/*` sind lokale Trackingrefs,
kein weiterer Entwicklungsstand. Alle sechs stimmen exakt mit ihren lokalen
Branch-/Tracking-SHAs überein; kein Fetch oder Prune nötig.

| ID/Kategorie | GitHub-Branch | Exakte Spitze | In main / einzigartige Commits / Worktree | Entscheidung und Wiederherstellung |
|---|---|---|---|---|
| D | `main` | `6db597361683cd842f5f8c13821f75a3bc056b42` | ja / 0 / keiner direkt auf main | behalten; gemeinsame Basis |
| R1/A | `feat/autonomous-orchestrator` | `599a189e6046bbb8d51960a0d2722aa94ab82e12` | ja / 0 / keiner | löschen nur nach Freigabe; main + beide alten Bundles |
| R2/A | `feat/phase3-autonomy` | `133b1cc7b362adc9ed5873e088b7b72d687211b6` | ja / 0 / keiner | wie R1 |
| R3/A | `feat/phase4-github-selfdev` | `4cc49d127a545ee5cffda9020931de090909880a` | ja / 0 / keiner | wie R1 |
| R4/A | `feat/phase5-routing-updater` | `10fc9e39766df0e93c94415d5070a5d42c3edc9c` | ja / 0 / keiner | wie R1 |
| R5/A | `fix/phase5-closeout` | `49af1fbeec714c0b5541f84b7d590b8b8f3c985e` | ja / 0 / keiner | wie R1 |

R1–R5 enthalten keine eigenständigen Commits und haben keine PRs; alle Inhalte sind
über main dauerhaft erreichbar. Keine historischen Archiv-/Backupbranches auf GitHub.
`origin/HEAD` bleibt symbolisch main, keine Tags/sonstigen Remote-Refs gefunden.

## 6. Worktrees, Sicherungen und Wiederherstellung

Die zwei externen Worktrees liegen unter
`C:/Users/Darts/AIDO-stable-home/worktrees/752d5fd81ac04c788b34b7ded8bed911/`:

| Verzeichnis | Branch | Zustand |
|---|---|---|
| `t1-20261026-181233-5c26-a1` | gleichnamiger `aido/task/*` | sauber, HEAD 89e0c5c, behalten |
| `t1-20261026-183155-33b2-a3` | gleichnamiger `aido/task/*` | sauber, HEAD 807fa8b, behalten |

Beide Statusabfragen ausschließlich mit `git --no-optional-locks ... status
--porcelain=v1 --untracked-files=all`; keine Änderungen/Entkopplung. Sie sind keine
frei löschbaren Testworktrees. Die stabile Installation meldet lesend weiterhin
`dev-8e9fd38017`, Commit `8e9fd380178fa23b7cc7e3553fed9ffc836053e1`, Version 0.1.0,
Schema 5. Alter Launcher ohne neue Token-/Koordinationsmarker. Kein Update ausgeführt.

| Sicherung in `.agent-output/` | SHA256 | Prüfung / Grenze |
|---|---|---|
| `pre-consolidation-20261028.bundle` | `4bf94ba63b00bec6e223a8c547476ce29505384d960da2f14d163b5225e0dc66` | verify bestanden, vollständige Geschichte von 22 damaligen Köpfen; noch ohne WIP-Archive |
| `consolidation-ready-20261028.bundle` | `238c89e5c697c31662b966445e9a33ac693e466bb74b639d2a05c3c2d3b2ffb1` | verify bestanden, 27 damalige Köpfe inklusive Archive und 4890dbe; Hash/Manifest unverändert |

Die alten Bundles enthalten **nicht** b413274/6db5973/321694e oder diesen neuen
Abschlusscommit. Daher wird nach dem Dokumentationscommit ergänzend ein **neues**
`git-closeout-20261029.bundle` mit `--all` erzeugt und verifiziert; eigener SHA256,
Abschluss-SHA und Köpfe stehen anschließend im lokalen
`git-closeout-20261029-manifest.json`. Die zwei alten Dateien werden nicht ersetzt.
Vor genehmigter Löschung dieses Manifest samt Bundle erneut prüfen.

Alle Bundles liegen auf demselben Datenträger, sind keine externe Sicherung und
enthalten keine ignorierten Logs, Benutzerdaten oder uncommitteten Dateien.
Reviews/JUnit/manifeste/Prüfskripte sowie alle historischen Nachweise erhalten.
Der bisher nur ignorierte unabhängige IR-1-Bericht wird zusätzlich bytegleich in
Git gesichert; seine zeitgebundenen Aussagen bleiben historisch.

Wiederherstellung entfernter Branchnamen: zunächst `git cat-file -e <SHA>^{commit}`
und Erreichbarkeit prüfen, dann nach passender Autorisierung `git branch <Name> <SHA>`.
Remote-Wiederanlage wäre ein normaler Push auf genau diesen Namen, separat genehmigen.
Bei Repositoryverlust erst in einen **neuen** Ordner aus dem ergänzenden Bundle
klonen und die benannte Ref daraus übernehmen. Kein Reset, Force-Push oder Überschreiben
vorhandener Checkouts. Nach späterer main-Veröffentlichung Rückweg additiv per
Korrektur-/Revertcommit; die alte Backupref ist keine Erlaubnis zur History-Umschreibung.

## 7. Temporäre Dateien und Ignore-Regeln

| Vorhandener Bereich | Bewertung und Vorschlag |
|---|---|
| `.pt/`, `.p2/`, `.pytest-tmp/` | alte Testordner, Sandbox-Zugriff auf Inhalt verweigert; .p2 kann historische Reviewproben enthalten. Nicht pauschal löschen; später lesend prüfen und Belege vorher auslagern |
| `.pytest_cache/` | üblicher wiedererzeugbarer Cache; Inhalt hier ebenfalls nicht zugänglich, keine Löschung |
| `.ruff_cache/`, `src/**/__pycache__/`, `tests/__pycache__/`, `.agent-output/__pycache__/` | grundsätzlich wiedererzeugbar; spätere gezielte Entfernung bei gestoppten betreffenden Prozessen möglich, heute nur Vorschlag |
| `.pytest-failures.log`, `.pytest-running-2500.log` | alte Testausgaben, vor Löschung Bezug zu Fehler-/Timeoutanalysen prüfen und relevante Auszüge erhalten |
| `.agent-output/rv-*` (sechs Verzeichnisse), `wheel-smoke-z_mqj4p9/` | frühere Review-/Smoke-Arbeitsordner, Inhaltzugriff verweigert; Zweck teilweise historisch belegt, keine pauschale Freigabe |
| `.agent-output/release-wheel/aido_orchestrator-0.2.0-py3-none-any.whl` | Build-/Smoke-Nachweis **vor IR-1**, 331896 Bytes, nicht aktuelles Releasepaket; derzeit mit Buildlog/Smoke-Nachweis behalten |
| `.agent-output/*.xml`, Reviews, JSON-Manifeste, Prüfscripte, `*.bundle` | Test-, Review-, Integrations- und Wiederherstellungsnachweise; behalten |
| `.venv/` | benötigte Entwicklungsumgebung, behalten |
| `build/`, `dist/` | im Hauptverzeichnis nicht vorhanden; keine Bereinigung nötig |
| `docs/evidence/**` | versionierte historische Nachweise, vollständig behalten |

Die geschützten Altordner wurden weder entsperrt noch per Eskalation zur Löschung
vorbereitet; vollständige Größen-/Inhaltsangaben dafür sind unbekannt. Die Sichtung
umfasst Repositorywurzel, versionierte Nachweise, `.agent-output`-Direkteinträge
und registrierte Worktrees; keine Behauptung einer lückenlosen Dateiinventur in
unzugänglichen Verzeichnissen oder aller außerhalb liegenden AIDO-Datenordner.
Bestehende `.gitignore` deckt die tatsächlich gefundenen Werkzeuge/Artefakte ab:
venv, Python-/pytest-/Ruff-Caches, kurze Testpfade, Builddateien, Logs, lokale DBs,
Secrets und `.agent-output`. Mit `git check-ignore -v` bestätigt; keine Regeländerung
nötig. Kein `git clean`, keine GC, kein Worktree-Abbau, keine Datei-/Ordnerlöschung.

## 8. Git-Konfiguration und nächste Entwicklung

Genau ein origin, identisches Lese-/Pushziel, keine separate Push-URL oder URL-Umschreibung
in der geprüften Konfiguration. main verfolgt origin/main, GitHub-Default ist main.
Globale/systemweite Einstellungen wurden nur für wirksame Git-Optionen lesend
angezeigt; nichts geändert. Vorhandene Zeilenende-/Mergekonfiguration bleibt erhalten.
Keine Hooks oder Sicherheitsoptionen abgeschaltet. Neue lokale Branchanlage funktionierte
über die reguläre Sandboxfreigabe; Netzwerkabfrage und externe Statusprüfungen ebenso.
Keine automatische Freigabeablehnung und keine Umgehung.

Nach genehmigter Dokumentationsintegration neue Arbeit von sauberem aktuellem main
beginnen, zum Beispiel `git switch -c feat/code-quality-analysis main`.
Keinen früheren Featurebranch als gemeinsame Basis weiterverwenden. In einer späteren
Sitzung nur refs/Status auf zwischenzeitliche Bewegung prüfen; diese vollständige
Historienanalyse muss ohne neue Abweichungen nicht wiederholt werden.

README nennt jetzt die konsolidierte Basis. Der alte
`Claude_Code_Startauftrag_AIDO.md` ist als **historischer Erstauftrag** gekennzeichnet;
seine alten Implementierungsaufforderungen sind kein neuer Arbeitsauftrag.
Weitere fachlich veraltete Detaildokumentation (etwa Versions-/Schematexte älterer
Architekturabschnitte) ist Prüfgegenstand der späteren Claude-Analyse, kein in dieser
Git-Sitzung begonnenes allgemeines Dokumentationsrefactoring.

## 9. Release und Claude-Übergabe

**0.2.0 bleibt der vorgesehene erste Releasekandidat**, Versionsquelle bereits so
in main. Keine Git-Integrationsblockade des Produktcodes; unabhängige IR-1-Freigabe
und vollständige Hostnachweise vorhanden. Noch offen sind diese Dokumentationsintegration,
die Veröffentlichungserlaubnis und neue Release-Gates auf der exakt zu taggenden finalen
SHA. Das alte Wheel und a807d24-Gates sind kein Release-Nachweis für den aktuellen Stand.
Alle AIDO-Instanzen müssen vor B gestoppt sein. Keine Tags/Releases/Installation heute.
Der gesonderte Offline-Plan für gemeinsamen Code-/Launcherwechsel bleibt zwingend;
siehe [RELEASE_PREPARATION.md](RELEASE_PREPARATION.md).

Claude liest als Einstieg `AGENTS.md` (über `CLAUDE.md`), die aktuellen Abschnitte von
Checkpoint/Handoff und diesen Bericht. Danach zuerst gesamte Codebasis analysieren:
Architektur, unnötige Komplexität, Doppelungen, ungenutzter Code, große Module,
Testqualität und veraltete Dokumentation. Geeignete Verbesserungen erst aus der Analyse
ableiten, auf neuen Entwicklungsbranches umsetzen, testen und unabhängig prüfen lassen.
Kein vorgegebenes Refactoring, keine solche Änderung in dieser Sitzung.

Erst danach folgt ein **separat zu konkretisierender** Ollama-Auftrag: Desktop-PC
mit RTX 3090 Ti im Heimnetz, lokale Modelle zusätzlich für Planer/Worker/Reviewer,
reproduzierbare Aufgaben verschiedener Schwierigkeit, vollständige Testartefakte,
unabhängige Qualitätsbewertungen, gemessene Performancevergleiche und unverbindliche
Empfehlungen. Konkrete Anforderungen werden vorher mit dem Nutzer geklärt; keine
Modell-, API-, Netzwerk- oder Architekturauswahl hier vorentschieden. Vormerkung:
[FUTURE_DEVELOPMENT.md](FUTURE_DEVELOPMENT.md).

## 10. Gebündelte Freigabe und Ausführungsbedingungen

Zur Entscheidung stehen genau:

1. Lokales main und origin/main von **6db597361683cd842f5f8c13821f75a3bc056b42**
   auf die im Sitzungsabschluss benannte feste SHA von `docs/git-closeout-20261029`
   fast-forwarden und normal pushen. Damit auch 321694e unverändert übernehmen.
2. Lokale Branches **L1–L9** löschen, zusätzlich **L10 nur nach Schritt 1**.
3. GitHub-Branches **R1–R5** löschen; nur die entsprechenden lokalen Trackingrefs
   nach erfolgreicher Remote-Löschung gezielt entfernen. Kein pauschaler Prune.

Nicht eingeschlossen: aktive Vorbereitung, `aido/*`, Archive/Backups, Worktrees,
temporäre Altdateien, Nachweise, Tags/Releases, stabile Installation, Konfig-/Sicherheits-
änderungen oder irgendeine History-Umschreibung. Freigabe kann getrennt je Punkt erfolgen.

Unmittelbar vorher erneut sauberen Arbeitsbaum, feste genehmigte Abschluss-SHA,
main lokal/live remote, **jede** Löschspitze, Vorfahrenbeziehung, Worktreebelegung,
PR-Abhängigkeiten und Bundle/Manifest prüfen. Bei Abweichung anhalten und neu bewerten.
Lokale Löschung nur mit integriertem Sicherheitscheck (`branch -d`), keine erzwungene
Löschung. Remote vor normaler Löschung erneut lesen; ohne bedingte Remote-Ref-Sperre
bleibt ein kleines Paralleländerungsrisiko zwischen Prüfung und Push, daher währenddessen
keine andere Entwicklung auf diesen Branches. Force-Optionen ausgeschlossen.
GitHub-Schutzregeln regulär beachten; eine Ablehnung nicht umgehen.

## 11. Sicher ausgeführte Änderungen und Prüfgrenzen

Ein eigener lokaler Dokumentationsbranch, gezielte Git-/Release-/Übergabekorrekturen,
versionierte Inventare und unveränderte Archivkopie des unabhängigen IR-1-Berichts.
Keine Produkt-/Test-/Ignore-/Runtimeänderung. Eigener lokaler Dokumentationscommit
und ergänzendes Bundle mit Manifest. Keine bestehenden refs bewegt, außer HEAD auf
den eigenen neuen Branch; main und alle vorgefundenen Branchspitzen unverändert.

Prüfkontext Windows 11, bestehende Python-3.13.16-venv: Git-Diff-/Vorfahrenprüfungen,
Live-Refs/PRs/Releases, JUnit-Auswertung, Bundle-/Hash-/Objektprüfung. Ruff und Format
sowie `git diff --check` werden zum Abschluss gegen den tatsächlichen Dokumentationsdiff
geprüft; exakte Ergebnisse im aktuellen Checkpoint/Handoff. Keine neue unabhängige
Codereviewfreigabe für diese Dokumentationsnachfolger beansprucht.
