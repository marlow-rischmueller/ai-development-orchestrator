# Erster offizieller AIDO-Release: Vorbereitung

Stand 28.10.2026. Empfehlung: **v0.2.0**. Versionsquelle bereits auf dem ausschließlich
lokalen Vorbereitungsbranch angepasst; kein Tag und kein Release angelegt.
Die Produktdefinition nennt selbst einen nutzbaren Stand 0.2. Eine 1.0-Zusage wäre
angesichts der dokumentierten Plattform-/Isolationsgrenzen unnötig weitgehend.

## Vorhanden und noch offen

| Voraussetzung | Stand |
|---|---|
| vollständige ursprüngliche Featurekette + erfolgreicher Selbstentwicklungslauf | auf `prep/main-release-20261028` vorbereitet |
| gemeinsame direkte Agentenanweisungen | Commit `2fe55ae`, runtime unverändert |
| unabhängige Reviews | vorhanden, jeweils commit-/umfangsgebunden; kein neuer Review des Gesamtkandidaten |
| Versionskennzeichnung | dynamische Hatch-Version aus `src/aido/__init__.py`, vorbereitet `0.2.0` |
| Schema/Koordination | Schema 5, Koordinationsprotokoll 1; kein zusätzliches Schema für diese Sitzung |
| Release-Gates | auf a807d24 bestanden: A 488 + B 191 = 679 passed, 28 skipped; Ruff/Format sauber; Nachweise unter `evidence/consolidation-20261028/` |
| Paketbau | Wheel 0.2.0 gebaut; nicht editierbarer Paket-/CLI-Smoke mit bestehenden Abhängigkeiten bestanden |
| Freigabebranch | main lokal/remote unverändert `7f876b3`; ausdrückliche Integrationsfreigabe fehlt |
| offizielles Tag | lokal und remote keine Tags; Erstellung/Push separat freizugeben |
| GitHub Release | keine vorhanden, für den Updater optional; Veröffentlichung separat freizugeben |
| Einführung in stabile Installation | nicht ausgeführt; eigener Offline-Plan und ausdrückliche Zustimmung nötig |

## Was der bestehende Updater wirklich verlangt

`src/aido/updater/releases.py`: annotiertes `v<Major>.<Minor>.<Patch>`-Tag,
Commit im konfigurierten Freigabebranch (standardmäßig main), genau passende
Codeversion und eine Tag-Nachricht mit `AIDO-Release-Gates: passed commit=<SHA>`
sowie `A=ok B=ok lint=ok format=ok`. Optional prüft `git verify-tag` die Signatur.
GitHub Releases/Release-Assets sind dafür nicht notwendig. Ein Tag außerhalb von
main oder nur GitHub-Release-Text reicht nicht.

`aido release-gates` ohne `--tag` prüft und gibt den Nachweis aus. **Seine Implementierung
führt beide Testauswahlen als normale Subprozesse auf dem Host aus**; A ist dabei eine
Auswahl der sandboxgeeigneten Tests, kein Sandbox-Launcher. Das Ergebnis belegt den
Host-Regressionslauf. Ein eigenständiger echter Sandbox-Lauf darf nur mit entsprechendem
Ausführungsnachweis als solcher bezeichnet werden. Tests laufen mit Mock-Agenten.

Vor einem Tag muss die exakt zu taggende SHA sauber sein und die Gates bestehen.
Der frühere Nachweis für `e357032` oder ein Gate-Nachweis des Vorbereitungscommits
darf nicht in ein Tag für eine andere SHA kopiert werden. Nach Dokumentationsabschluss
ist deshalb zur tatsächlichen Veröffentlichung der Gate-Aufruf erneut auf dem finalen
Commit auszuführen; das ist dann der reale Veröffentlichungsschritt, heute kein Tag.

Empfohlene Reihenfolge **nach gesonderten Freigaben**:

1. Kandidat prüfen, unveränderte refs verifizieren, main ausschließlich fast-forwarden;
   bei genehmigtem Remote-Schritt normal pushen und Remote-SHA bestätigen.
2. Alle AIDO-Instanzen stoppen bzw. Abwesenheit prüfen. Im sauberen finalen Checkout
   `.venv/Scripts/python.exe -m aido release-gates --tag --notes "..."` ausführen.
   Tag muss `v0.2.0` sein; bei Fehler kein Release und keine Umgehung der Gates.
3. Tag-Nachricht, Zielcommit, Versionsgleichheit und Quelle prüfen. Erst mit Tag-/Pushfreigabe
   `git push origin v0.2.0`. Signieren, falls bereits konfigurierte Signaturpflicht besteht;
   keine Schlüssel/Trustregeln in dieser Vorbereitung anlegen oder abschwächen.
4. Optional GitHub Release mit den geprüften Entwurfsnotizen anlegen; kein zusätzlicher
   Paket-/Cloud-Dienst erforderlich. Tag/Notizen nicht als erneuten unabhängigen Review ausgeben.
5. Offline-Einführung gesondert freigeben und zuerst an temporären Daten üben.

## Kompatibilität der vorhandenen stabilen Installation

Ausschließlich lesend geprüft: `C:\Users\Darts\AIDO-stable\install.json` und
Launchertext; keine Benutzerdatenbank geöffnet oder verändert. Eingetragener Stand:
`dev-8e9fd38017`, Commit `8e9fd380178fa23b7cc7e3553fed9ffc836053e1`, Paketversion
`0.1.0`, Schema **5**, `unreleased=true`, kein `previous`. Quelle in install.json:
lokales Entwicklungsrepository, Freigabebranch main. Die wirksame Benutzerkonfiguration
wurde nicht gelesen/geändert; ein dortiges Update-Quellenoverride ist damit nicht ausgeschlossen.
Alter Launcher ohne Starttoken-/Koordinationsprotokollmarker. Beim Host-Teststart keine
Python/AIDO/uvicorn-Prozesse und vorher keine Listener auf 8000/8765/8780 festgestellt.

**Kein Schemawechsel von dieser Installation nach 0.2.0 erwartet**, da beide Schema 5
verwenden. Ältere main-Installationen mit Schema 1 migrieren nach 5; die bestehende
Suite enthält den Test für Erhalt von Projekten aus einer echten Schema-1-Struktur,
Migrationsabbruch/Schemafehler und Rücksetzung. Das ist kein Test der konkreten Benutzerdaten.

Die Einführung des Koordinationsprotokolls ist trotzdem inkompatibel mit weiterlaufenden
alten Schreibern: neue OS-Leases/Barrieren schützen nur kooperierende Prozesse. Ein
gewöhnlicher erster Updateklick unter dem alten Launcher ist daher nicht die Empfehlung.

## Offline-Einführung und Wiederherstellung (noch nicht autorisiert)

1. Alle alten Webserver, Launcher, separaten Scheduler und Aufgabenprozesse kontrolliert
   beenden; keine Nutzung während der Umstellung. Keine fremden Prozesse automatisch töten.
2. Vor Änderungen konsistente Sicherung der gesamten stabilen Programm-/Metadatenstruktur,
   Benutzerkonfiguration, Daten einschließlich SQLite-Begleitdateien, Checkpoints und benötigter
   AIDO-Worktree-/Run-Zuordnungen erstellen. Nach sauberem Prozessende sichern; Sicherung
   prüfen. Das Git-Bundle dieser Sitzung ersetzt diese Benutzerdatensicherung nicht.
3. 0.2.0 nach Veröffentlichung zunächst in einem **neuen** Installationsordner mit eigener
   venv vorbereiten, über ein eigenes temporäres `AIDO_HOME` prüfen; Code und neuer Launcher
   müssen denselben Protokollstand verwenden. Keine editierbare Installation über die alte venv.
4. Bestehende Daten zunächst in eine separate Arbeitskopie übernehmen und dort unter dem
   neuen Launcher Start/Schema/Projekte/Backlog und Updatesperren prüfen. Erst danach den
   echten Datenpfad und den bewährten GUI-Startpfad in einem kontrollierten Schritt umstellen.
   Der konkrete Installer-/Launcher-Aufruf wird anhand der dann freigegebenen Pfade vorbereitet.
5. Wiederherstellung bei Einführungsfehler: neue Prozesse stoppen, vollständige Offline-
   Sicherung an getrenntem Ort wiederherstellen und alten Code/Launcher **nur** mit genau
   diesem passenden alten Datenstand verwenden. Alte und neue Prozesse nie gleichzeitig
   auf denselben Datenordner loslassen. Seit Backup entstandene Eingaben ausdrücklich abgleichen.

Neue Updates/Rollbacks verlangen `coordination_protocol=1`, auch für schon vorbereitete
Altversionen. Eine direkte GUI-Rückkehr zum jetzigen Entwicklungsstand ist damit kein
zugesicherter Rückweg. Koordinationsdateien nicht löschen oder Generationen zurücksetzen,
um Altcode zum Start zu bringen. Bei normalen späteren Schema-Rollbacks bleibt die
ausdrücklich bestätigte Datenrücksetzung potenziell verlustbehaftet.

## Grenzen der Freigabereife

Die Tests und bisherigen Reviews können die main-Integration des vorbereiteten Stands
stützen. Für eine Veröffentlichung fehlen weiterhin Nutzerentscheidungen und der
exakte finale Tag-Gate-Lauf; für die stabile Einführung zusätzlich ein ausgeführtes,
geprüftes Backup und der Offline-Übungsdurchlauf. Kein macOS-/POSIX-Livenachweis,
Hardware-Stromausfalltest, neuer Live-Providerlauf oder breiter Lernbenchmark dieser Sitzung.
Kein zusätzlicher kostenpflichtiger Dienst und keine Sandbox-Installation vorgesehen.
