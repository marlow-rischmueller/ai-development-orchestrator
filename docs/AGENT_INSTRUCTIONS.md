# Gemeinsame Projektanweisungen (28.10.2026)

`AGENTS.md` ist die gemeinsame Grundlage für direkt gestartete Entwicklungssitzungen.
`CLAUDE.md` importiert sie mit einer unmaskierten, eigenständigen Zeile `@AGENTS.md`.
Es gibt derzeit keine zusätzlichen Claude-spezifischen Projektregeln.

Alle dauerhaften Regeln der bisherigen `CLAUDE.md` wurden übernommen: verbindliche
Spezifikation, Ende-zu-Ende-Priorität, Python/Plattformen, Abonnementauthentifizierung,
unvertrauenswürdige Eingaben, sichere Subprozesse, Loopback, Geheimnisse, Mock-Tests,
Git-Freigaben, Laufzeitbranches und ehrliche Tests. Ergänzt wurden knappe Architektur-,
Review-, Testumgebungs- und Update-Grenzen aus der bestehenden Dokumentation.
Die neue Freigabegrenze umfasst ausdrücklich auch lokale Branch-Löschungen.

Die alte `CLAUDE.md` enthielt ausschließlich dauerhafte Regeln. Historische
Sitzungsanweisungen stehen in Checkpoint und Handoff; sie bleiben als Nachweise erhalten,
werden bei Fortsetzungen aber durch einen datierten aktuellen Eintrag eingeordnet.
Keine Produktdatei, Laufzeitkonfiguration oder verwaltete Agentensteuerung wurde geändert.

## Prüfung und Grenzen

- Originaldatei vollständig gegen die neue Grundlage abgeglichen; alle verlinkten lokalen
  Pflichtdokumente vorhanden und gelesen. UTF-8, Import vorhanden, kein Importzyklus;
  `AGENTS.md` liegt deutlich unter dem dokumentierten Codex-Standardlimit von 32 KiB.
- `git diff --check`: bestanden.
- Bestehende `tests/test_rules.py`: **8 passed**, eine bestehende Starlette/httpx-Warnung.
  Der Test prüft die Regeln der von AIDO verwalteten Agenten, nicht die automatische
  Anweisungserkennung der Entwicklungs-CLIs.
- Installiert: Codex CLI **0.165.0**, Claude Code **2.1.311**. Versions-/Hilfeaufrufe
  lokal ausgeführt. Codex meldete eingeschränkte Schreibrechte für seine globalen
  temporären Aliasdateien; keine Einstellungen oder Rechte verändert.
- Die offizielle [Codex-Dokumentation](https://learn.chatgpt.com/docs/agent-configuration/agents-md)
  beschreibt das Laden von `AGENTS.md` vom Git-Root zum Arbeitsverzeichnis und den
  Vorrang von `AGENTS.override.md`. Die offizielle
  [Claude-Code-Dokumentation](https://code.claude.com/docs/en/memory#import-additional-files)
  bestätigt relative `@`-Imports außerhalb von Codeblöcken.
- **Kein neuer Live-Modellaufruf und kein beobachteter CLI-Kontextnachweis** dieser
  Migration. Die strukturelle Prüfung und Herstellerdokumentation belegen die Einrichtung;
  eine neue Sitzung muss die Dateien neu laden. Bei einer späteren direkten Sitzung
  Codex nach seinen aktiven Anweisungsquellen fragen; in Claude `/context` bzw. `/memory`
  prüfen. Persönliche/übergeordnete Overrides können das Ergebnis beeinflussen.

## AIDOs verwaltete Agenten bleiben getrennt

`src/aido/agents/rules.py` zeigt Repository-Anweisungen nur zur Analyse. Nur vom Nutzer
in AIDO gespeicherte und pro Run/Plan eingefrorene Regeln gelangen als Projektanweisungen
an verwaltete Agenten. Codex bleibt mit `project_doc_max_bytes=0` gestartet;
Claudes restriktiver Aufruf bleibt unverändert. Die bestehenden Live-Kanariennachweise
stehen in `docs/evidence/phase5/README.md` und `docs/SECURITY.md` §17. Sie sind historische
Nachweise und wurden in dieser Sitzung nicht als neue Live-Prüfung ausgegeben.
