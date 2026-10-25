# AIDO unter Windows 11 – Einrichtung und Bedienung

Diese Anleitung beschreibt den normalen Weg: einmal einrichten, danach alles im Browser.

## 1. Voraussetzungen (einmalig)

| Werkzeug | Prüfen in PowerShell | Hinweis |
|---|---|---|
| Python 3.13 | `py -3.13 --version` | von python.org |
| Git | `git --version` | Git for Windows |
| Claude Code CLI | `claude --version`, dann `claude auth status` | muss `"authMethod": "claude.ai"` zeigen (Pro-Abo) |
| Codex CLI | `codex --version`, dann `codex login status` | muss „Logged in using ChatGPT“ zeigen (Plus-Abo) |
| Node.js | `node --version` | wird für die npm-Installation von Codex gebraucht |

**Keine API-Schlüssel.** Sind `ANTHROPIC_API_KEY`, `ANTHROPIC_AUTH_TOKEN`, `OPENAI_API_KEY` oder
`CODEX_API_KEY` gesetzt, verweigert AIDO echte Läufe (Schutz vor Pay-as-you-go-Abrechnung).
Prüfen: `Get-ChildItem Env: | Where-Object Name -match 'API_KEY|AUTH_TOKEN'`.

## 2. AIDO installieren

```powershell
cd C:\Users\<du>\Projects\AIDO
py -3.13 -m venv .venv
.venv\Scripts\python.exe -m pip install -e ".[dev]"
.venv\Scripts\aido.exe doctor
```

## 3. Echte Agentenläufe freischalten (einmalig)

Datei `%APPDATA%\AIDO\config.yaml` anlegen (Ordner ggf. erstellen):

```yaml
allow_real_agent_calls: true
```

Ohne diese Zeile läuft AIDO nur im Mock-Modus (keine Modellnutzung).

## 4. Starten

```powershell
.venv\Scripts\aido.exe serve
```

Dann im Browser `http://127.0.0.1:8000` öffnen. Das Fenster offen lassen; `Strg+C` beendet
AIDO. Ein laufender Schritt wird beim nächsten Start automatisch wiederholt.

Optional ohne Fenster: in der Windows-Aufgabenplanung eine Aufgabe „Bei Anmeldung“ mit
`C:\...\AIDO\.venv\Scripts\aido.exe serve` anlegen. **Energiesparmodus:** Schläft der Rechner,
ruht auch AIDO. Für Nachtläufe in den Energieoptionen den Ruhezustand während des Fensters
deaktivieren – AIDO ändert diese Einstellung nicht selbst.

## 5. Projekt einrichten (im Browser)

1. **Projects → Register:** absoluten Pfad des Git-Repositorys eintragen (z. B.
   `C:\Users\<du>\Projects\meine-app`). Das Repository wird dabei nicht verändert.
2. Oben rechts das Projekt auswählen.
3. **Project settings:**
   - *Agent mode* `real` (Claude Code entwickelt, Codex reviewt) oder `mock` zum Ausprobieren.
   - *Approved test command*, z. B. `python-unittest` oder `python-pytest`. Weitere Befehle nur
     über `config.yaml` (`test_commands:`), nie über den Browser.
   - Haken bei *I trust this local project*: Tests führen von der KI geschriebenen Code auf
     diesem Rechner aus; eine geprüfte Sandbox gibt es unter Windows nicht.
   - *Max correction rounds* 2 (Standard) oder 3.
   - Modelle: Worker `sonnet` (oder `opus` für schwierige Aufgaben), Reviewer `gpt-6.1-sol`.
4. **Tasks:** mindestens drei Aufgaben anlegen oder als Markdown importieren:

```markdown
## Titel der Aufgabe
Beschreibung …
Acceptance: konkrete, prüfbare Kriterien
Priority: 1

## Zweite Aufgabe
Beschreibung …
Depends: T1
Priority: 2
```

Abhängige Aufgaben starten erst, wenn ihre Vorgänger geprüft **und integriert** sind.

## 6. Entwicklungslauf

**Start run** im Abschnitt *Development run*. Optional: Zeitfenster (Berliner Zeit, z. B.
22:00–06:00), maximale Aufgaben, maximale Minuten.

Was dann automatisch passiert, pro Aufgabe:

1. Eigener Branch `aido/task/<key>-<run>-a<n>` und Worktree im AIDO-Datenordner.
2. Claude Code implementiert (nur Dateiänderungen im Worktree, keine Web-Zugriffe, Bash nur für
   den freigegebenen Testbefehl). AIDO committet selbst.
3. AIDO führt den freigegebenen Testbefehl in einer frischen Kopie genau dieses Commits aus.
4. Codex prüft genau diesen Commit schreibgeschützt und liefert ein strukturiertes Urteil.
5. Bei Befunden oder roten Tests: **ein** zusammengefasster Korrekturauftrag, neuer Commit, neue
   Tests und neuer Review – höchstens so viele Runden wie eingestellt, danach `blocked`.
6. Freigabe nur, wenn Tests **und** Review für dieselbe vollständige SHA vorliegen. Dann wird
   `aido/integration/<run>` auf genau diesen Commit vorgespult (fast-forward).
7. Die nächste bereite Aufgabe startet ohne Eingabe.

`main` wird nie verändert. Übernehmen Sie geprüfte Arbeit selbst, z. B.:

```powershell
git switch main
git merge --ff-only aido/integration/<run-id>
```

Ein neuer Lauf setzt automatisch auf dem letzten Integrationsstand auf, solange dieser noch nicht
in `main` ist.

### Bedienknöpfe

| Knopf | Wirkung |
|---|---|
| Pause | nach dem aktuellen Schritt keine neuen Agentenaufrufe |
| Resume | weiter ab gespeichertem Stand (auch nach Limit, Login-Problem, Stop) |
| Stop after current task | aktuelle Aufgabe fertigstellen, keine neue beginnen |
| Stop now | laufenden Agentenprozess abbrechen; der Schritt wird bei Resume wiederholt |
| Close run | Lauf beenden; eine unfertige Aufgabe wird `blocked` (Branch bleibt erhalten) |

### Zustände

`running`, `waiting_limit` (Nutzungslimit: Zeitpunkt wird in UTC und Berliner Zeit angezeigt;
bekannt nur, wenn die CLI ihn meldet, sonst vorsichtiger Backoff), `waiting_window`
(außerhalb des Zeitfensters), `paused`, `stopped`, `needs_user` (z. B. Login abgelaufen –
in PowerShell `claude auth login` bzw. `codex login`, dann **Resume**), `completed`.

Aufgaben: `queued`/`ready`, `implementing`, `testing`, `reviewing`, `changes_requested`,
`correcting`, `approved`, `integrating`, `integrated`, `completed`, `blocked`, `cancelled`.
Eine blockierte Aufgabe kann mit **Re-queue** neu angestoßen werden.

## 7. Berichte

*Reviews and tests* zeigt jedes Review mit vollständiger SHA, Urteil und Befunden sowie jeden
Testlauf. **Show report** / **Download report** liefert den Laufbericht; er liegt außerdem unter
`%LOCALAPPDATA%\AIDO\reports\<run-id>\run-report.md|json`. Logs der Agenten- und Testaufrufe:
`%LOCALAPPDATA%\AIDO\logs\<run-id>\`.

## 8. Grenzen (ehrlich)

- Kontingent/Tokens sind AIDO unbekannt und werden nicht angezeigt.
- Das tatsächlich verwendete Codex-Modell meldet die CLI nicht; angezeigt wird das angeforderte.
- Tests laufen ohne Sandbox; nur für vertrauenswürdige eigene Projekte verwenden.
- Ein abgebrochener Agentenaufruf wird neu gestartet (auf dem vorhandenen Worktree-Stand), nicht
  innerhalb derselben Sitzung fortgesetzt.
- Ein Prozess derselben Windows-Benutzerkennung könnte AIDOs Datenbank verändern; das Gate
  schützt gegen Agentenbehauptungen, nicht gegen Manipulation durch den eigenen Benutzer.
