# Bedienkonzept Ollama in AIDO (Vorschlag)

Leitlinien wie bisher: deutsche Texte, ehrliche Anzeige unbekannter Werte, Erklärung bei
jeder Sperre, keine externen Ressourcen, `textContent` only.

## System → „Lokale Modelle (Ollama)“

- **Verbindung**: Endpunkt (nur Anzeige; Änderung in `config.yaml`), Status
  *erreichbar* / *nicht erreichbar seit …* / *nicht konfiguriert*, Ollama-Version,
  Antwortzeit der Statusabfrage, Schaltfläche „Verbindung prüfen“ (nur `/api/version`,
  `/api/tags`, `/api/ps` – keine Generierung).
- **Hinweis Sicherheit**: „Unverschlüsselt im Heimnetz; Firewall des Ollama-PCs auf diesen
  Rechner beschränken.“ mit Link zur Anleitung.
- **Geladene Modelle** (`/api/ps`): Name, VRAM-Anteil („vollständig auf GPU“ /
  „teilweise auf CPU – langsamer“), läuft ab um.

## Modellkatalog (bestehende Liste, neuer Abschnitt „Ollama“)

Je Modell: Tag, Digest (gekürzt), Größe, Quantisierung, Kontextlänge, Fähigkeiten
(Tools/Thinking), **Cloud-Modelle ausgegraut** „nicht lokal – nicht verfügbar“,
Bewertungsstatus je Rolle als Ampel mit Text:
„Reviews einfach: geeignet (9/9) · mittel: eingeschränkt (4/6) · anspruchsvoll: nicht
geeignet (1/6)“ bzw. „nicht bewertet“ oder „Bewertung veraltet (Modell geändert)“.
Klick → Details mit Basis, Datum, Suite-Version, Median-Zeit, Token/s, Link zu Rohdaten.

## Projekteinstellungen → Rollen

- Anbieter je Rolle: Claude Code · Codex CLI · **Lokal (Ollama)** – ausgegraut mit Grund,
  wenn kein Endpunkt konfiguriert/erreichbar.
- Modell: „Automatisch (aus Messungen)“ oder jedes lokale Modell. Bei manueller Wahl eines
  ungeprüften/ungeeigneten Modells **Hinweis, keine Sperre**: „Für Worker mittel nicht
  geeignet gemessen (2/6). Trotzdem verwenden?“ – Ausnahme: technisch notwendige Fähigkeit
  fehlt (z. B. W2 ohne Tool-Calling) → Sperre mit Erklärung.
- „Effort“ heißt bei Ollama **Profil** (Standard / Lang) mit Kontextgröße als Erklärung.
- Gate-Schalter (falls D3 so entschieden): „Lokale Reviews dürfen Aufgaben freigeben“
  (Standard aus) mit Warnung zur Unabhängigkeit.

## Run- und Agentenansicht

Agentenspur zeigt bei Ollama: Modell + Digest, Profil, Ladezeit (kalt/warm),
Eingabe-/Ausgabetokens, Token/s, Netzanteil. Fehlerkarten: „Ollama-PC nicht erreichbar –
Wiederholung 1/2 um …“, „Modell nicht installiert – Einstellungen prüfen“, „Antwort
abgeschnitten – größeres Profil?“.

## Benchmarks (später, eigener Reiter oder System-Unterseite)

Liste der Läufe (Datum, Suite-Version, Modelle, Status), Matrix Modell × Rolle × Stufe mit
Einstufung und Median-Zeit, Filter „nur geeignete“, „schnellstes geeignetes Modell je
Rolle/Stufe“, Hinweise auf manuelle Prüfungen (abweichende Bewertungen). Start eines
Benchmarks aus der GUI **nicht** in Stufe 1 (Kommandozeile genügt; OPEN_DECISIONS D9).
