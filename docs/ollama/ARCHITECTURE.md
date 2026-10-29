# Ollama-Integration – Architekturentwurf (Vorbereitung, nicht implementiert)

Stand 29.10.2026, Basis `refactor/quality-phase1-20261029`. **Status: Entwurf.** Nichts
davon ist im Produkt umgesetzt. Mit *Vorschlag* markierte Punkte sind offene
Produktentscheidungen (Sammlung in [OPEN_DECISIONS.md](OPEN_DECISIONS.md)).

## 1. Ausgangslage im Code

| Baustein | Heute | Bedeutung für einen dritten Anbieter |
|---|---|---|
| Rollenverträge `agents/base.py` | `Worker.implement`, `Reviewer.review`, `Planner.plan` mit Request/Result-Dataclasses | tragfähig: ein Ollama-Adapter erfüllt dieselben Protokolle |
| Fähigkeiten `agents/capabilities.py` (Phase 1) | je Anbieter: isolierbarer Worker, liest Dateien selbst, eigene Befehls-Sandbox; Unbekanntes restriktiv | Ollama wird hier **zuerst** beschrieben; alle Sicherheitsregeln folgen daraus |
| Reviewer ohne Dateizugriff | `ReviewRequest.can_read_files=False` + `review_context.build_material(inline=True)`: Diff Pflicht, Dateien voll/Ausschnitte, Abdeckungsnachweis, ein Nachladen | **sofort wiederverwendbar**: genau so arbeitet heute der isolierte Codex-Reviewer |
| Planer ohne Dateizugriff | `PlanRequest.overview` (Dateiliste + README) | wiederverwendbar |
| Worker | ausschließlich CLI-Agenten mit eigenen Werkzeugen (Claude Code: Datei-Tools; Codex: Shell) | **Lücke**: ein Sprachmodell hat keine Werkzeuge → neue Arbeitsweise nötig (§4) |
| Strukturierte Ausgabe | `REVIEW_SCHEMA`, `PLAN_SCHEMA` (JSON-Schema) | Ollama `format` akzeptiert JSON-Schema → gleiche Schemas |
| Fabrik `engine/factory.py` | `WORKERS/REVIEWERS/PLANNERS` je Harness | je ein Eintrag `"ollama"` |
| Einstellungen `models.ProjectSettings` | `Harness = Literal["claude-code","codex-cli"]`, Modell/Effort je Rolle | `"ollama"` ergänzen; Effort bei Ollama ≙ Profil (§6) |
| Modellkatalog `agents/catalog.py` | Modelle aus den CLIs + geprüfte Zusatzmodelle | Quelle `/api/tags` + `/api/show` |
| Modellwahl `engine/routing.py`, `learning.py` | Stärkeleiter innerhalb des gewählten Anbieters, Lernen nur aus echten Läufen | Ollama-Modelle brauchen eine Einstufung aus **Messungen** (§7), nicht aus Namen |
| Kontingent `engine/quota.py` | Claude/Codex-Abofenster | entfällt (lokal); stattdessen Erreichbarkeit/Last |
| Gate `engine/gate.py` | `ACCEPTED_REVIEWERS["real"] = {codex-cli, claude-code}` | Ollama-Reviews zählen erst nach **ausdrücklicher Freigabe** (Vorschlag §8) |
| Prozessstart `agents/process.py` | CLI-Subprozesse, Umgebungsfilter | Ollama ist ein HTTP-Aufruf aus AIDO selbst, kein Subprozess |

## 2. Ziele und Grenzen

- Anbieter je Rolle wählt der Nutzer (Planer, Worker, Reviewer unabhängig). AIDO darf
  *innerhalb* von Ollama ein Modell empfehlen/wählen; eine manuelle Modellwahl ist immer
  möglich und wird nie überschrieben.
- Kein Modell erhält Werkzeuge, die es nicht nachweislich sicher bedienen kann; was ein Modell
  vorschlägt, wird nie ungeprüft ausgeführt.
- Gates, Commit-Bindung, Tests, Review-Abdeckung, Korrekturrunden und Git-Regeln bleiben
  unverändert verbindlich – unabhängig vom Anbieter.
- Keine Cloud-Anfragen: Ollama-„Cloud“-Modelle werden erkannt und abgelehnt.
- Keine Sonderarchitektur je Modell: Unterschiede stecken in **gemessenen Fähigkeiten und
  Profilen**, nicht in Code-Pfaden.

## 3. Betrachtete Alternativen

| | Variante | Vorteile | Nachteile | Bewertung |
|---|---|---|---|---|
| A | **Eigener Ollama-Adapter in AIDO** (HTTP `/api/chat`, JSON-Schema-Ausgabe; Worker über AIDO-angewandte Edits) | volle Kontrolle; gleiche Sicherheitslogik; keine Fremdkonfiguration; testbar mit Fake-Transport; jedes Modell mit JSON-Ausgabe nutzbar | Worker-Fähigkeit muss AIDO selbst bereitstellen (Edit-Protokoll, ggf. Werkzeugschleife) | **gewählt** |
| B | Codex CLI mit `--oss --local-provider ollama` | Codex' Werkzeugschleife und Sandbox | Codex-Worker ist für isolierte Projekte bewusst gesperrt (kann Lesezugriffe nicht begrenzen); Provider-Umschaltung widerspricht der Regel „Provider-Override-Variablen blockieren echte Läufe“; Codex-Prompts sind für große Modelle gebaut; Fernzugriff auf Ollama über Codex-Konfiguration schwer prüfbar | nicht gewählt (höchstens späterer Vergleich) |
| C | Claude Code über Anthropic-kompatiblen Endpunkt | Claude-Werkzeuge | erfordert `ANTHROPIC_BASE_URL`/Token-Variablen – genau die Variablen, die AIDO aus Kostenschutz blockiert; vermischt Anbieter | abgelehnt |
| D | Fremder Agent (Aider, OpenHands, …) | fertige Werkzeugschleifen | neue Abhängigkeit, eigene Sicherheitsmodelle, Shell-Zugriff | abgelehnt |
| E | OpenAI-kompatibler Endpunkt `/v1/chat/completions` statt `/api/chat` | austauschbar mit anderen lokalen Servern | verliert Ollama-Felder (Ladezeit, Token-Zeiten, `keep_alive`, `/api/show`) | **später optional**: Adapter mit austauschbarem Transport vorbereiten |

## 4. Rollen mit lokalen Modellen

### Reviewer (Stufe 1, zuerst)

Exakt der heutige Pfad für Reviewer ohne Dateizugriff: `build_material(inline=True)`
liefert Pflicht-Diff, vollständige Dateien bis 40 KB bzw. Ausschnitte mit umschließenden
Funktionen, Abdeckungsliste und genau ein Nachladen auf Anforderung. Ausgabe nach
`REVIEW_SCHEMA` über Ollama `format`. Keine Werkzeuge, kein Ausführen. Zusatzprüfungen
(`requested_checks`) führt wie heute AIDO selbst aus. Unvollständiger Kontext → keine
gültige Freigabe (bestehende Gate-Regel).

### Planer (Stufe 1)

Wie isolierter Codex-Planer: `PlanRequest.overview` (Dateiliste, README-Auszug), Ausgabe
nach `PLAN_SCHEMA`. Pläne sind wie heute nur Entwürfe, die der Nutzer prüft.

### Worker (Stufe 2: Edit-Protokoll W1; Stufe 3 optional: Werkzeugschleife W2)

**W1 – strukturierte Änderungen ohne Werkzeuge (Vorschlag für den Start).** AIDO schickt
Aufgabe, Akzeptanzkriterien, Rückmeldungen und den relevanten Code (aus
`relevant_files` des Plans plus Kontextbudget, analog `review_context`) im Prompt. Das
Modell antwortet mit JSON (`summary`, `question`, `edits[]` mit `write_file`,
`replace_text`, `delete_file`). AIDO wendet die Änderungen selbst an – nur im Task-Worktree,
nur in erlaubten Pfaden, keine `..`, keine absoluten Pfade, keine Git-/Konfigurationsdateien,
Größenlimit – und committet wie heute. Danach laufen die freigegebenen Tests in der Sandbox,
dann das Review. Prototyp und Tests: `benchmarks/ollama/aidobench/protocol.py`.
Grenzen: Kontext muss vorher ausgewählt werden; große Dateien → `replace_text`; kein
Selbsttest des Modells (Tests macht AIDO; die Korrekturrunde liefert die Testausgabe).

**W2 – AIDO-eigene Werkzeugschleife (optional, nur für Modelle mit Tool-Calling).** Werkzeuge
werden von AIDO implementiert und eng begrenzt: `read_file`, `list_files`, `search`
(nur Worktree, nur lesend), `apply_edit` (W1-Regeln), optional `run_tests` = AIDOs
Sandbox-Testlauf mit Begrenzung der Aufrufe. **Keine Shell.** Schleifenlimit (z. B. 30
Schritte), Zeitlimit, Kontextbudget. Voraussetzung: Fähigkeit `tools` laut `/api/show`
**und** bestandene Benchmark-Stufe. W2 nur bauen, wenn W1-Messungen zeigen, dass
Kontextauswahl der Engpass ist.

### Fähigkeitstabelle (Erweiterung von `agents/capabilities.py`, Vorschlag)

| Fähigkeit | `ollama` |
|---|---|
| `isolated_worker` | **True** – das Modell selbst führt nichts aus und liest nichts; AIDO wendet Edits im Worktree an. Testausführung bleibt in AIDOs Sandbox. |
| `reads_files_when_isolated` | False → Inline-Material (Reviewer/Planer) |
| neu: `reads_files` | **False** – auch ohne Isolation; Inline-Material/Übersicht daher in beiden Isolationsstufen (heutige Regel greift nur bei `sandbox`, siehe Plan P3) |
| `sandboxes_own_commands` | False (führt keine Befehle aus) |
| neu: `edit_protocol` | `"structured"` (W1) |
| neu: `network_endpoint` | True – erfordert konfigurierten, geprüften Endpunkt |

Die Fähigkeiten eines **Modells** (Tools, Thinking, Kontextlänge, Vision) kommen zusätzlich
aus `/api/show` (`capabilities`, `model_info.*.context_length`) und aus Benchmarks; sie
schalten W2 bzw. Kontextgrößen, nicht die Sicherheitsregeln.

## 5. Komponenten (geplant)

```
agents/ollama/
  client.py      HTTP-Client (aus benchmarks/ollama/aidobench/ollama_client.py übernehmen):
                 Endpunktprüfung, keine System-Proxys, Fehlerklassen, Zeiten/Token
  adapter.py     OllamaReviewer, OllamaPlanner, OllamaWorker (W1) – Rollenverträge aus base.py
  edits.py       Edit-Protokoll (aus aidobench/protocol.py), Anwendung im Worktree
  catalog.py     Modelle aus /api/tags + /api/show, Cloud-Erkennung, Digest/Quantisierung
  health.py      Erreichbarkeit, Version, geladene Modelle (/api/ps), Statusanzeige
config.py        ollama: endpoint, timeouts, keep_alive, Profile (§6)
engine/factory.py  WORKERS/REVIEWERS/PLANNERS["ollama"]
models.py        Harness += "ollama"; Effort-Werte für Ollama = Profilnamen
web/…            Einstellungen, System-Seite, Katalog (UI_CONCEPT.md)
```

Fehlerabbildung auf bestehende `ErrorCategory` (damit Scheduler-Logik unverändert gilt):

| Ereignis | Kategorie | Folge (bestehende Logik) |
|---|---|---|
| Server aus / Verbindung abgelehnt / DNS | `NETWORK_ERROR` | begrenzte technische Wiederholung mit Backoff, dann blockiert |
| Zeitüberschreitung | `TIMEOUT` | wie oben |
| HTTP 404 „model not found“ | `POLICY_BLOCK` | Run `needs_user` (Nutzer muss Modell/Einstellung ändern) |
| Cloud-Modell gewählt | `POLICY_BLOCK` | Start verweigert, Erklärung |
| HTTP 500 „out of memory“ / Laden fehlgeschlagen | `TOOL_CRASH` | technische Wiederholung; Hinweis auf kleineres Kontextprofil |
| `done_reason: length` (abgeschnitten) / kein gültiges JSON | `BAD_OUTPUT` | technische Wiederholung; nie als Ergebnis verwendet |
| Abbruch durch Nutzer | `CANCELLED` | wie heute (HTTP-Anfrage abbrechen; Ollama stoppt die Generierung beim Verbindungsabbruch) |

Unvollständige Antworten werden nie verwendet: nur `done: true`, `done_reason: stop` und
gültiges JSON nach Schema zählen. Die Phase-1-Härtung (`_call_agent`) garantiert, dass auch
unerwartete Fehler begrenzt wiederholt werden.

## 6. Konfiguration (Vorschlag)

```yaml
ollama:
  endpoint: ""                 # Pflicht, z. B. http://<IP-des-Ollama-PCs>:11434 – kein Standardwert
  request_timeout_seconds: 900 # je Aufruf; Worker-/Reviewer-Zeitlimits der Projekte gelten zusätzlich
  connect_timeout_seconds: 5
  keep_alive: "10m"            # Modell nach Nutzung im VRAM halten
  allow_cloud_models: false    # bleibt false; Schalter nur dokumentiert, nicht angeboten
  profiles:                    # ersetzt "Effort" für Ollama
    standard: {num_ctx: 32768, temperature: 0.2, top_p: 0.9}
    lang:     {num_ctx: 65536, temperature: 0.2, top_p: 0.9}
```

Endpunkt nur in `config.yaml` (wie Testbefehle), nicht per Web-API änderbar – die API ist
unauthentifiziert lokal; ein per API setzbarer Endpunkt würde Projektcode an beliebige Hosts
lenken. Projekteinstellung: `*_harness: ollama`, `*_model: <Tag>|auto`, `*_effort: <Profil>`.

## 7. Modellwahl, Empfehlungen, Lernen

- **Manuell immer möglich**: jedes lokal installierte, nicht-Cloud-Modell ist wählbar,
  auch ohne Benchmark (Anzeige „nicht bewertet“).
- **Automatisch (`auto`)** nur unter Modellen mit Benchmark-Ergebnis „geeignet“ für Rolle und
  geschätzte Schwierigkeit der Aufgabe; sonst bleibt der Run mit Erklärung stehen
  (`needs_user`) – analog zur bestehenden Regel, dass der Anbieter nie gewechselt wird.
- Empfehlungen sind an **Modell-Digest, Quantisierung, Kontextprofil, Ollama-Version,
  Hardware-Notiz und Suite-Version** gebunden. Ändert sich eines davon, gilt die Empfehlung
  als „veraltet – erneut messen“ (Anzeige, keine stille Weiterverwendung).
- Die bestehende Stärkeleiter (`routing.py`) bekommt für Ollama keine Namensheuristik;
  Stufen kommen aus Messungen (höchste zuverlässig bestandene Schwierigkeit je Rolle).
- Das bestehende Lernen aus echten Läufen (`learning.py`) kann später Ollama-Läufe
  einbeziehen; Benchmark-Ergebnisse und Produktiv-Ergebnisse werden getrennt ausgewiesen.

## 8. Sicherheit und Datenschutz

| Risiko | Maßnahme |
|---|---|
| Ollama-API hat **keine Authentifizierung** | Ollama-PC: Firewall-Regel nur für die IP des AIDO-PCs (Port 11434); `OLLAMA_HOST` nur auf der LAN-Schnittstelle; kein Portforwarding. Optional später Reverse-Proxy mit Token/TLS (eigene Freigabe). |
| Klartext im Heimnetz (HTTP) | Projektcode geht unverschlüsselt durchs LAN. Vorschlag: im vertrauenswürdigen Heimnetz akzeptieren und anzeigen; TLS-Proxy als spätere Option (OPEN_DECISIONS D6). |
| Geheimnisse im Prompt | Prompts enthalten nur Aufgabe, Diff, ausgewählte Dateien – wie heute bei Claude/Codex. Zusätzlich: bekannte Geheimnismuster (bestehende Redaktion aus `report`/`handoff`) vor dem Senden prüfen; Treffer → Aufruf verweigern statt schwärzen (Vorschlag). `.env`, Schlüsseldateien, `secrets/` nie als Kontext. |
| Ausführung von Modellvorschlägen | keine Shell; Edits nur durch AIDO, pfadgeprüft; Tests nur allowlisted in der Sandbox. |
| Cloud-Weiterleitung | Cloud-Modelle (`*-cloud`, `remote_host`/`remote_model`) werden abgelehnt; Ollama-Konto-Anmeldung auf dem Ollama-PC nicht nötig. |
| Falscher/fremder Endpunkt | Endpunkt nur aus `config.yaml`, nur `http(s)://host:port`, keine System-Proxys; Anzeige von Version und Modell-Digest. |
| Sandbox (Windows) | Das Modell läuft auf einem anderen PC; Code wird nur auf dem AIDO-PC in AIDOs Sandbox ausgeführt. Die Sandbox sperrt Netzwerk – das betrifft nur Testläufe, nicht AIDOs eigenen HTTP-Aufruf an Ollama. Keine Änderung am Sandbox-Profil nötig. |
| Review-Unabhängigkeit | Ollama-Worker + Ollama-Reviewer = `same-provider` (Kennzeichnung wie heute); Vorschlag: für Projekte mit hohem Risiko Reviewer Claude/Codex empfehlen. |
| Gate | `ACCEPTED_REVIEWERS["real"]` um `ollama` erst erweitern, wenn der Nutzer Ollama-Reviews als Freigabe zulässt (Projektschalter, Standard aus) – sonst gilt ein Ollama-Review nur als Zusatzinformation (OPEN_DECISIONS D3). |

## 9. Betrieb und Fehlerbilder

- **Erreichbarkeit**: `GET /api/version` (kurzer Connect-Timeout) vor jedem Run-Start und
  im Systemstatus; Run-Start verweigert, wenn die gewählte Rolle Ollama nutzt und der Server
  nicht erreichbar ist. Während eines Runs: `NETWORK_ERROR` → begrenzte Wiederholung.
- **Server aus**: Run wartet nicht endlos – nach `max_technical_retries` blockiert die
  Aufgabe mit „Ollama-Server nicht erreichbar“; Vorschlag: eigener Run-Zustand
  „wartet auf Ollama“ mit Prüfung alle 5 min bis zu einer Höchstdauer (OPEN_DECISIONS D8).
- **Abbruch**: Stop/Stop-now schließt die HTTP-Verbindung; Ollama bricht die Generierung ab.
- **Kaltstart**: erster Aufruf lädt das Modell (`load_duration`); Zeitlimits berücksichtigen
  das; `keep_alive` hält es warm.
- **VRAM**: 24 GB reichen für ein Modell der geplanten Größe mit moderatem Kontext;
  `OLLAMA_MAX_LOADED_MODELS=1` empfohlen, damit kein Rollenwechsel auf CPU auslagert;
  `/api/ps` (`size_vram` vs. `size`) zeigt Auslagerung an und wird protokolliert.
- **Parallelität**: AIDO arbeitet ohnehin eine Aufgabe nach der anderen; Planer-Anfragen
  über die GUI können parallel kommen → `OLLAMA_NUM_PARALLEL=1` auf dem Server oder
  serielle Warteschlange im Adapter (Vorschlag: Adapter-Sperre je Endpunkt).

## 10. Datenmodell

Keine Migration für Stufe 1/2 nötig: `agent_calls` speichert Harness, Modell, Effort, Usage
(JSON) und Dauer – Ollama-Zeiten/Token passen in `usage_json`. Benchmark-Ergebnisse liegen
als Dateien (`benchmarks/ollama/runs/…`, siehe [RESULTS_FORMAT.md](RESULTS_FORMAT.md));
eine spätere Übernahme in die Datenbank (Tabelle `model_assessments`) wäre eine eigene,
getestete Migration (Schema-Version 6), erst wenn die GUI Empfehlungen anzeigt.
