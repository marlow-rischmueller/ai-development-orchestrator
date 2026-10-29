# Ollama-Integration – Implementierungsstatus (fortlaufend)

**Zuerst lesen bei Wiederaufnahme:** lokaler Auftrag `docs/AIDO_Ollama_Claude_Auftrag_LAN_2026-10-29.md`
(nur lokal, per `.git/info/exclude` von Git ausgeschlossen, enthält LAN-Adresse/Laufwerk),
dann diese Datei, dann die Lauf-Manifeste im externen Ergebnisordner (Pfad steht in der
lokalen, nicht versionierten Konfiguration `benchmarks/ollama/aidobench.local.json`).

Diese Datei enthält bewusst **keine** LAN-Adressen, Netzfreigabepfade, Prompts oder
Modellantworten.

## Git

| | |
|---|---|
| Entwicklungsbranch | `feat/ollama-integration-20261029` |
| Basis | `prep/ollama-phase2-20261029` @ `8b1fdf5783ad782229c64138320d4e840814f231` (enthält Qualitätsphase 1) |
| main | unverändert, keine Änderung ohne Freigabe |

Commits dieses Auftrags: siehe Abschnitt „Verlauf“.

## Live-Voraussetzungen (Stand 29.10.2026)

| Voraussetzung | Status | Nachweis |
|---|---|---|
| Ollama-API am konfigurierten LAN-Endpunkt | **bestätigt** | TCP ok; `GET /api/version` → `0.40.12`; `/api/ps` leer |
| Modellinventar | **bestätigt: alle 13 Tags vorhanden**, keine Cloud-Modelle | `/api/tags` + `/api/show`; Digest-Präfixe = gemeldete CLI-IDs |
| Ergebnisablage (Netzfreigabe) | **bestätigt** | Laufwerk ist auf UNC-Freigabe abgebildet (Status OK, ~488 GB frei); Unterordner `AIDO\OllamaBenchmarks` neu angelegt (vorher nicht vorhanden); Schreiben/Lesen/Löschen einer eigenen Probedatei, Hardlink und „kein Überschreiben“ per Python über Laufwerk **und** UNC geprüft |
| Prozesssicht auf Freigabe | **Einschränkung** | Aus der Bash-Werkzeugumgebung ist der UNC-Pfad **nicht** sichtbar (FileNotFound); aus PowerShell gestartete Prozesse sehen ihn. Läufer daher über PowerShell starten. |
| AIDO-Sandbox (Ausführung modellgeschriebenen Codes) | **BLOCKED** | siehe unten |
| GPU-Residency-Gate | in Arbeit | — |

### Sandbox-Befund (Codex CLI 0.165.0)

- `verify_sandbox` mit AIDO-Profil: „elevated Windows sandbox requires effective `:root` read access“ (reproduziert).
- Experiment `-c windows.sandbox="unelevated"` (nur Befehlszeile, Nutzerkonfiguration unverändert): „Restricted read-only access requires the elevated Windows sandbox backend“.
- Experiment `:root`=read + Benutzerprofil=`none` (nur AIDOs eigenes Prüfprogramm, nicht übernommen): AIDOs Proben melden **nicht isoliert** – Lesen außerhalb des Arbeitsverzeichnisses, Verbindung zu 127.0.0.1, DNS, Öffnen von `.credentials.json`/`auth.json`, Kindprozess liest außerhalb.
- Folge: Mit dieser Codex-Version gibt es auf diesem PC keine nachweisbare Isolation. Keine Host-Ausführung, kein Fallback. **Objektive Worker-Bewertung (verdeckte Tests) und Worker-Stufen ab „mittel“ bleiben `NOT_RUN_INFRA`/blockiert**, bis der Nutzer eine Lösung freigibt (z. B. andere Codex-Version; jede Variante benötigt erneuten Nachweis durch `verify_sandbox`). Worker-Antworten der einfachen Stufe dürfen erzeugt und gespeichert werden (kein Code wird ausgeführt).

## Verlauf

- 29.10.2026: Branch angelegt; Live-Erstprüfung API/Inventar/Speicher; Sandbox-Befund dokumentiert.

## Nächster ausführbarer Schritt

Benchmark-Harness v2 (Einmal-Regel, Ledger, Profile A/B, GPU-Gate, externe Ablage) implementieren und testen.
