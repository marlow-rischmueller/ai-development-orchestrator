# Strategische Priorität von AIDO (gültig ab 03.11.2026, Nutzerentscheidung)

AIDO ist **nicht** das eigentliche Entwicklungsziel, sondern Werkzeug für die Entwicklung
einer anderen Anwendung (Anforderungen und Planung existieren bereits) mit Claude, Codex und
lokalen Modellen auf einer RTX 3090 Ti.

**AIDO wird ab sofort nur noch insoweit weiterentwickelt, wie es für den schnellstmöglichen
sicheren Einsatz lokaler Coding-Modelle und die Entwicklung der eigentlichen Zielanwendung
erforderlich ist.**

Angestrebter Ablauf: Claude/Codex planen und zerlegen → lokales Coding-Modell implementiert
klar definierte Aufgaben → sichere, reproduzierbare Tests → unabhängige fachliche Prüfung
durch Claude/Codex → kontrollierte Übernahme.

## Prioritäten

1. Kritische Sicherheitslücken und unmittelbare Nutzungsblocker beheben.
2. Minimalen sicheren Coding-Workflow herstellen.
3. Objektive Bewertung der bereits gespeicherten Worker-Antworten ermöglichen.
4. Neue lokale Coding-Modelle gezielt vergleichen.
5. Die besten lokalen Modelle für echte Entwicklungsaufgaben einsetzen.
6. Alle übrigen AIDO-Erweiterungen nur nach nachgewiesenem Bedarf.

Zurückgestellt: neue GUI-Funktionen, umfangreiche Architekturverbesserungen, zusätzliche
autonome Funktionen, allgemeine Perfektionierung ohne klaren Nutzen für den ersten
Coding-Workflow. Tatsächliche Zeit- und Kontingentersparnis zählt mehr als neue Funktionen.
Die Zielanwendung kann parallel bereits direkt mit Claude/Codex entwickelt werden.

Unverändert gelten alle Sicherheitsgrenzen aus `AGENTS.md` und `docs/SECURITY.md`.

## Bestätigung und Arbeitsfreigabe (Nutzer, 03.11.2026, Tagessitzung)

Priorität bestätigt: AIDO darf die Zielanwendung nicht verzögern. Freigegeben wurden u. a. die
Nutzung des RTX-3090-Ti-PCs (vorhandene Ollama-Modelle, keine Installation/Aktualisierung),
die geplanten Worker-v2-/Reviewer-v2-Messungen (≤ 36 / ≤ 4 Aufrufe, adaptiv), Codex-Reviews
(bei Limit: ZIP-Pakete unter `C:\Users\Darts\Projects\AIDO-Reviews\`) und – **nur nach
erfüllten Sicherheitsgates** (keine offenen kritischen/hohen/mittleren Befunde, unabhängiges
Review des aktuellen SHA, Live-Nachweise) – die Ausführung der gespeicherten Worker-Antworten in
der Sandbox. Für den ersten Einsatz genügt ein direkter, kontrollierter Ablauf (Claude/Codex
plant → lokales Modell implementiert → Sandbox-Tests → Claude/Codex prüft → kontrollierte
Übernahme) ohne vollständige AIDO-Integration. Stand der Umsetzung: `docs/SESSION_HANDOFF.md`.
