# AIDO v0.2.0 – Entwurf, nicht veröffentlicht

Empfohlener erster offizieller Release. Die Entwicklung bleibt vor 1.0: Windows ist
die primär geprüfte Plattform; stärkere Windows-Isolation und weitere unten genannte
Grenzen sind bewusst offen. Die Versionsquelle ist `src/aido/__init__.py`; der
integrierte main-Stand enthält bereits `0.2.0`. Es wurde kein offizielles Tag erstellt.

## Inhalt gegenüber main vor der Konsolidierung (7f876b3)

- Deterministischer Entwicklungszyklus mit Worker, Tests, unabhängigem Review,
  begrenzten Korrekturen, Integration und Wiederaufnahme.
- Deutsches Dashboard, Backlog/Planer, Live-Sitzungen, Nachrichten, Berichte und Checkpoints.
- Quotenpausen, zusätzliche Prüfungen und optionale, ausdrücklich gesteuerte GitHub-Aktionen.
- Nutzerfreigegebene Projektregeln, nachvollziehbare Review-Abdeckung und anbietergebundene
  automatische Modell-/Effort-Wahl mit messdatenbasierten Lernregeln.
- Stabile Installation mit Versionen nebeneinander, Release-Gates, Sicherungen und Rückkehr.
  Prozessübergreifende Update-Koordination schützt vollständige Operationen und sperrt
  alte Generationen nach Wechsel oder Wiederherstellung.
- Übernahme des bereits entwickelten Selbstentwicklungsergebnisses `807fa8b`: deutsche
  Ereignistexte für Modellwahl-Regeln und unvollständige Reviews, einschließlich Tests.
- Gemeinsame Projektanweisungen für direkt gestartete Claude-Code- und Codex-Sitzungen.
- Sicherheitskorrektur IR-1: auch lokale und GitHub-Abschlüsse verlangen die reguläre
  commitgebundene Review-/Testpolicy, einschließlich geerbter Runs und vollständiger Coverage.

## Vor dem ersten Update

Die vorhandene stabile Installation ist ein unveröffentlichter Entwicklungsstand mit
Schema 5 und einem alten Launcher ohne Koordinationsprotokoll. Sie benötigt eine
gesondert freizugebende Offline-Einführung: alle alten Webserver/Scheduler stoppen,
Installationsmetadaten, Programmstand, Konfiguration und Daten sichern und Code sowie
Launcher gemeinsam umstellen. Kein erster Klick-Update wird als sicher nachgewiesen
behauptet. Details und noch fehlende Freigaben: `docs/RELEASE_PREPARATION.md`.

## Bekannte Grenzen

- Isolierte Codex-Worker bleiben verweigert; stärkere Windows-Isolation wurde nicht installiert.
- Testumgebung B führt Code ohne Isolation aus und verlangt gestoppte AIDO-Instanzen.
- Neue Launcher akzeptieren keine Update-/Rollback-Ziele ohne Koordinationsprotokoll 1.
  Rückkehr zum vorhandenen Altstand braucht daher ebenfalls einen Offline-Plan.
- Wiederherstellung über eine Schemagrenze verwirft nach ausdrücklicher Bestätigung die
  Änderungen seit der ausgewählten Sicherung. Kein Hardware-Stromausfallnachweis.
- Ohne Signaturpflicht gilt das Vertrauensmodell der Schreibrechte auf Freigabebranch und Tags.
- Lernregeln sind automatisiert getestet; eine breite reale Qualitäts-/Effizienzstudie fehlt.
  Frühere sporadische GUI-/B-Timeouts sind dokumentiert, nicht durch längere Wartezeiten verdeckt.

Diese Hinweise und die Versionsnummer sind Vorbereitung. Veröffentlichung, offizielles
Tag und Eingriff in die stabile Installation brauchen getrennte Freigaben. Die Produktintegration
nach main bei 6db5973 und der Dokumentationsabschluss bei fa22d4b sind integriert;
die genehmigte Branchbereinigung ist abgeschlossen. Nachfolgender Ausführungsnachweis nur lokal.
