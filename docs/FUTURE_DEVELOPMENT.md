# Geplante Erweiterungen

## Reihenfolge nach dem Git-Abschluss (29.10.2026)

Zuerst untersucht Claude Code die gesamte Codebasis auf Architekturprobleme, unnötige
Komplexität, Doppelungen, ungenutzten Code, große Module, Testqualität und veraltete
Dokumentation. Geeignete Verbesserungen aus der Analyse ableiten, gezielt umsetzen,
testen und unabhängig prüfen lassen; keine konkreten Umbauten sind hier vorgegeben.
Ausgangslage und offene Git-Freigaben: [GIT_CLOSEOUT.md](GIT_CLOSEOUT.md).
Diese Phase wurde in der Git-Abschlusssitzung nicht begonnen. *Nachtrag 29.10.2026:*
umgesetzt auf `refactor/quality-phase1-20261029`, Bericht `QUALITY_PHASE_2026-10-29.md`.

## Ollama im Heimnetz (vorgemerkt am 28.10.2026)

Zweite, getrennte Phase: Ein Desktop-PC mit RTX 3090 Ti soll lokale Ollama-Modelle
im Heimnetz bereitstellen. Reproduzierbare Tests verschiedener Schwierigkeit,
vollständige Testartefakte, unabhängige Qualitätsbewertungen und gemessene
Performancevergleiche sollen unverbindliche Modellempfehlungen ermöglichen.
Die konkreten Anforderungen werden **vor** dem entsprechenden Claude-Auftrag mit
dem Nutzer geklärt. Die folgenden Vormerkungen sind keine technischen Vorentscheidungen.

In einer späteren Sitzung sollen lokale Modelle eines Ollama-Servers zusätzlich zu
Claude und Codex als Planer, Worker und Reviewer nutzbar werden. Heute wurde nichts
davon implementiert, konfiguriert, installiert oder aufgerufen. Konkrete Produktanforderungen,
Modellnamen, Endpunkte und Abnahmekriterien bleiben offen.

Für spätere Architekturarbeit festhalten:

- Rollen-/Adaptergrenzen aus `aido/agents/` und manuelle Anbieter-/Modellwahl beibehalten;
  Fähigkeiten lokaler Modelle nicht mit den heutigen CLI-Werkzeugen gleichsetzen.
- Erreichbarkeit, Datenschutz, Authentifizierung und eng begrenzte Netzfreigaben zum
  Heimnetzserver gesondert entwerfen. Die heutige Sandbox-/Loopback-Sperre bleibt bestehen;
  der AIDO-Webserver wird deshalb nicht im Heimnetz freigegeben.
- Reproduzierbare Aufgaben unterschiedlicher Schwierigkeit mit eingefrorener Aufgaben-
  und Bewertungsversion; Qualität anhand Tests/Review, Geschwindigkeit anhand gemessener
  Zeit ermitteln. Modellversion, Quantisierung, Hardware, Kontext, Parameter, warme/kalte
  Starts, Wiederholungen und Fehler für Vergleichbarkeit dokumentieren.
- Vergleich für Planer, Worker und Reviewer getrennt; Review-Unabhängigkeit, vollständiger
  Kontext, unveränderte SHA-Bindung und deterministische Gates bleiben Anforderungen.
- Empfehlungen später mit Messgrundlage/Stichprobengröße in AIDO zeigen. Sie dürfen die
  manuelle Modellwahl weder einschränken noch automatisch Anbieter wechseln. Unbekannte
  Werte nicht als Messung ausgeben; bestehende Lernregeln erst nach eigener Auswertung erweitern.

Diese Notiz ist eine Architekturvormerkung, kein freigegebener Implementierungsauftrag.
*Nachtrag 29.10.2026:* Die Vorbereitung (Architektur, Implementierungsplan, Benchmark mit
20 Aufgaben und Werkzeug, offene Entscheidungen) liegt auf `prep/ollama-phase2-20261029`
unter `docs/ollama/` und `benchmarks/ollama/`; weiterhin keine Implementierung.
