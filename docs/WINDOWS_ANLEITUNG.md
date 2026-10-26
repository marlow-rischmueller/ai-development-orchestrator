# AIDO unter Windows 11 – Einrichtung und Bedienung

Einmal einrichten, danach alles im Browser. Die Oberfläche ist deutsch; zu jeder Einstellung gibt
es eine „Erklärung“ direkt daneben, Begriffe erklärt „System & Hilfe“.

## 1. Voraussetzungen (einmalig)

| Werkzeug | Prüfen in PowerShell | Hinweis |
|---|---|---|
| Python 3.13 | `py -3.13 --version` | von python.org |
| Git | `git --version` | Git for Windows |
| Claude Code CLI | `claude --version`, dann `claude auth status` | muss `"authMethod": "claude.ai"` zeigen (Pro-Abo) |
| Codex CLI | `codex --version`, dann `codex login status` | muss „Logged in using ChatGPT“ zeigen (Plus-Abo); stellt auch die Sandbox bereit |
| Node.js | `node --version` | für die npm-Installation von Codex |

**Keine API-Schlüssel.** Sind `ANTHROPIC_API_KEY`, `OPENAI_API_KEY` o. Ä. gesetzt, verweigert AIDO
echte Läufe (Schutz vor Pay-as-you-go-Abrechnung) und zeigt das unter „Meine Aufmerksamkeit
erforderlich“ an.

## 2. Installieren

```powershell
cd C:\Users\<Sie>\Projects\AIDO
py -3.13 -m venv .venv
.venv\Scripts\python.exe -m pip install -e ".[dev]"
.venv\Scripts\aido.exe doctor
```

## 3. Echte Agenten erlauben (einmalig)

Datei `%APPDATA%\AIDO\config.yaml` anlegen:

```yaml
allow_real_agent_calls: true
```

Ohne diese Zeile läuft AIDO nur im Mock-Modus (Abläufe ausprobieren ohne Kontingent). Weitere
Testbefehle (`test_commands:`), zusätzliche Modellnamen (`extra_models:`) und Lesepfade für die
Sandbox (`sandbox_read_roots:`) gehören ebenfalls in diese Datei, nie in den Browser.

## 4. Starten

```powershell
.venv\Scripts\aido.exe serve
```

Im Browser `http://127.0.0.1:8000` öffnen. Fenster offen lassen; `Strg+C` beendet AIDO, ein
laufender Schritt wird beim nächsten Start wiederholt. Solange ein Run aktiv ist, hält AIDO den
Rechner wach (kein Eingriff in Ihre Energieeinstellungen, endet mit AIDO). Zuklappen oder
manuelles Schlafen stoppt die Arbeit trotzdem; „System & Hilfe“ zeigt Ihre Schlafeinstellung.

## 5. Erste Schritte in der Oberfläche

„System & Hilfe → Erste Schritte“ zeigt, was noch fehlt:

1. **Projekt registrieren** (Ordner eines Git-Repositorys). Das Repository wird dabei nicht
   verändert.
2. **Einstellungen:**
   - *Verbrauchsprofil* „Ausgewogen“ ist ein guter Start.
   - *Agentenmodus* „Echte Agenten“.
   - *Rollen und Modelle*: Worker, Reviewer, Planer jeweils Claude Code oder Codex; die
     Auswahllisten zeigen nur Modelle, die die CLI für Ihr Konto meldet oder die AIDO getestet
     hat, und nur passende Effort-Stufen. „Verfügbarkeit testen“ macht einen winzigen echten
     Aufruf.
   - *Sicherheit*: „Sandbox (empfohlen)“. AIDO weist die Isolation vor jedem Run mit 12 Proben
     nach (Tabelle in den Einstellungen). Mit Sandbox muss der Worker Claude Code sein.
   - *Testbefehl* wählen (z. B. `python-unittest`).
   - *Git*: Standard „Nur Integrationsbranch“ – main ändert sich nur nach Ihrer Bestätigung.
3. **Aufgaben** anlegen – eine von drei Möglichkeiten:
   - *Planen & Importieren → Vorhaben beschreiben*: AIDO plant die Aufgaben, Sie prüfen und
     bearbeiten den Entwurf und übernehmen ihn.
   - *Planen & Importieren → Aufgaben importieren*: Vorlage (Markdown oder JSON) herunterladen,
     ausfüllen, „Vorschau“, dann „Importieren“.
   - *Board → + Aufgabe anlegen*.
4. **Übersicht → Run starten** (optional Zeitfenster, maximale Aufgaben/Minuten).

## 6. Während des Runs

- **Übersicht**: oben „Meine Aufmerksamkeit erforderlich“ (nur echte Entscheidungen, sonst
  „Nichts zu tun“), darunter der aktuelle Stand in einem Satz, Fortschritt, die Agenten-Spalten
  (Orchestrator, Worker, Reviewer, Planer) und der Verlauf in Alltagssprache. „Technisch“ oben
  rechts zeigt zusätzlich Ereigniscodes und Rohdaten.
- **Board**: Spalten Geplant, Bereit, In Arbeit, Prüfung, Blockiert, Erledigt. Karte anklicken
  für Details, Bearbeiten, Verlauf und „Nachricht an den Agenten“. Ziehen ist nur dort möglich,
  wo es sicher ist (sperren/freigeben, neu einplanen, abbrechen).
- **Agenten**: jede Sitzung wie im Terminal, live. Eine Nachricht an einen laufenden
  Claude-Worker kommt in der laufenden Sitzung an; sonst wird sie beim nächsten Agentenlauf der
  Aufgabe mitgegeben – AIDO zeigt jeweils an, was passiert.
- **Steuerung**: Pausieren, Fortsetzen, Nach aktueller Aufgabe stoppen, Sofort stoppen, Run
  schließen – jeweils mit Erklärung der Folgen.
- **Rückfragen**: Braucht ein Worker eine Entscheidung, erscheint sie unter „Meine Aufmerksamkeit
  erforderlich“; „Antworten und fortsetzen“ plant die Aufgabe mit Ihrer Antwort neu ein.
- **Limits**: Bei einem Nutzungslimit wartet AIDO bis zum gemeldeten Reset (Claude meldet ihn
  selbst; die Topbar zeigt die 5-Stunden-Auslastung) und macht dann allein weiter.
- **Vorsorgliche Pause** (Einstellungen → „Kontingent-Vorsorge“, Standard 90 %): Erreicht das
  5-Stunden- oder Wochenfenster von Claude oder Codex die Schwelle, startet AIDO keine neuen
  Aufrufe dieses Anbieters mehr, beendet den laufenden Schritt sauber und macht nach dem Reset
  selbstständig weiter – auch nach einem Neustart von AIDO. Codex' Stand fragt AIDO ohne
  Modellaufruf ab („System & Hilfe“ → „Codex-Stand jetzt abfragen“); Claude meldet seinen Stand
  bei jedem Aufruf. Ohne verlässliche Werte steht „nicht verfügbar“. Ein Plan, der über der
  Schwelle angefordert wird, wird gespeichert und startet nach dem Reset von selbst.
- **Zusätzliche Prüfungen** (Einstellungen → „Ablauf, Tests und Effizienz“): Pflichtprüfungen
  (z. B. Lint) laufen bei jedem Commit; Prüfungen, die der Reviewer bei konkretem Zweifel
  anfordern darf, führt AIDO lokal aus – ohne weiteren Modellaufruf. Alle Befehle müssen in
  `config.yaml` unter `test_commands` stehen.

## 7. Nach dem Run

- Die Übersicht zeigt automatisch „Run beendet – was ist passiert?“; den vollständigen Bericht
  gibt es unter **Berichte** (auch als Markdown).
- **In main übernehmen**: Die Übersicht bietet die Entscheidung an, ebenso **Git**. Übernommen
  wird nur per Fast-Forward auf den getesteten und geprüften Stand; bei ungespeicherten
  Änderungen in Ihrem Projektordner bricht AIDO ohne Änderung ab. Gepusht wird nichts.
- **Git → Branches aufräumen** löscht nur AIDO-Branches, deren Inhalt schon im Basis- oder
  Integrationsbranch steckt.
- **Git → Geprüfte Checkpoints**: zeigt den letzten getesteten und geprüften Stand und jeden
  Checkpoint. „Hierher zurücksetzen“ (nur beim zuletzt beendeten Run) setzt den
  Integrationsbranch mit Vorschau zurück, sichert den alten Stand und plant die betroffenen
  Aufgaben neu ein. „Letzte Übernahme rückgängig machen“ stellt main wieder her, solange dort
  nichts Neues dazukam.
- **Git → GitHub** (optional, braucht `gh auth login` im Terminal): Stand abfragen, pushen,
  einen Pull Request pro Run anlegen/aktualisieren und mergen – alles ohne KI-Aufruf und mit
  Bestätigung. Gemergt wird nur der geprüfte Commit, nur bei grünen GitHub-Checks; ist main auf
  GitHub geschützt, mergen Sie den PR dort selbst. Automatik (Sicherungs-Push, PR, Merge) nur,
  wenn Sie sie in den Einstellungen einschalten.
- **Berichte**: Nacht- (18–8 Uhr), Tages-, 24-Stunden- und 7-Tage-Bericht sowie die
  **Projektübergabe** (Markdown für einen neuen Chat, JSON-Daten, Importdatei mit den offenen
  Aufgaben) zum Herunterladen – ohne Protokolle, Zugangsdaten und persönliche Pfade.
- **Vor dem Start**: Sind Aufgaben deutlich zu groß oder ohne Akzeptanzkriterien, fragt AIDO
  vor einem echten Run einmal nach („Trotzdem starten“ oder im Board nachschärfen). Die Vorschau
  beim Import und beim Plan zeigt dieselben Hinweise.

## 8. Fehlerbehebung

| Meldung | Abhilfe |
|---|---|
| „Echte Agentenaufrufe sind ausgeschaltet“ | `allow_real_agent_calls: true` in `config.yaml`, AIDO neu starten |
| „Anmeldeprüfung fehlgeschlagen“ | `claude auth status` / `codex login status` prüfen, ggf. neu anmelden, dann „Fortsetzen“ |
| „Sandbox nicht nachgewiesen“ | Einstellungen → „Sicherheitsprüfung jetzt ausführen“; Codex CLI aktuell halten |
| „Codex als Worker passt nicht zur Sandbox“ | Worker auf Claude Code stellen oder für ein vertrauenswürdiges Projekt „Ohne Isolation“ |
| Modell „nicht bestätigt“ | „Verfügbarkeit testen“ oder ein von der CLI gemeldetes Modell wählen |
| Port belegt | in `config.yaml` `port: 8010` setzen |

## 9. Sichern und Fortsetzen

Alle Daten liegen in `%LOCALAPPDATA%\AIDO` (Datenbank `aido.db`, Protokolle, Berichte,
Arbeitsverzeichnisse). Für ein Backup AIDO beenden und den Ordner kopieren. Nach einem Neustart
setzt AIDO offene Runs am gespeicherten Stand fort.

## Neu in Ausbauphase 5 – Kurzanleitung

1. **Stabile AIDO einrichten (einmalig):**
   `C:\Users\Darts\Projects\AIDO\.venv\Scripts\aido.exe install-stable --source <Git-Quelle>`
   – danach immer mit `AIDO starten.cmd` im Installationsordner starten (Details: `docs/UPDATER.md`).
2. **Aktualisieren:** „System & Hilfe → Aktualisierung → Nach Updates suchen → Auf x.y.z
   aktualisieren“. Angeboten werden nur freigegebene Versionen; bei einem Fehler kehrt AIDO selbst
   zur vorherigen Version und zur Datensicherung zurück. „Zurück zu vX“ geht auch von Hand.
3. **Modellwahl:** Einstellungen → Rollen: Anbieter wählen (bleibt immer Ihre Entscheidung),
   Modell/Effort fest oder „Automatisch“. Profil „Automatisch (lernend)“ setzt alles auf
   automatisch. „Lernende Modellwahl“ zeigt Regeln, Gründe und Ergebnisse; Regeln lassen sich
   zurücksetzen. Pro Aufgabe sind Ausnahmen im Aufgabenfenster möglich.
4. **Planer:** „Planen & Importieren → Wer plant?“ – Anbieter, Modell, Effort; dann Vorhaben
   beschreiben, Plan prüfen/bearbeiten, übernehmen. Der manuelle Import bleibt darunter.
5. **Projektregeln:** Einstellungen → „Projektregeln für Agenten“ – Text eintragen, „Regeln
   prüfen“, speichern. Dateien wie `CLAUDE.md` werden nur angezeigt, nicht automatisch übernommen.
6. **AIDO entwickelt AIDO:** siehe `docs/SELF_DEVELOPMENT.md` (oben).
