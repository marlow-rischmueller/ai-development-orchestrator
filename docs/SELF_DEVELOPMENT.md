# Kann AIDO AIDO selbst weiterentwickeln? (Stand 26.10.2026)

**Kurzantwort:** Noch nicht als sichere Daueroption. Die Bausteine sind vorhanden und einzelne
Voraussetzungen sind jetzt nachgewiesen. Es fehlen aber belegbare Bedingungen, vor allem eine
vollständige, grüne AIDO-Testsuite *in der Sandbox* und eine getrennte stabile AIDO-Instanz. AIDO
erzwingt keine Selbstaktualisierung.

## Was schon passt

| Voraussetzung | Stand |
|---|---|
| Laufende Instanz wird nicht verändert | Runs arbeiten nur in Worktrees unter `%LOCALAPPDATA%\AIDO` auf `aido/task/*` und `aido/integration/*`; der ausgecheckte Branch ändert sich nur bei einer bestätigten Übernahme (`merge_mode: integration` ist Standard). |
| Tests prüfen den richtigen Code | `pyproject.toml` setzt `pythonpath = ["src"]`: pytest prüft in jedem Checkout dessen eigenen Code statt der editierbaren Installation im Hauptordner. Vorher hätte AIDO in einem Testcheckout den Code des laufenden Ordners getestet. |
| Unabhängige Prüfung | Tests auf dem exakten Commit, Pflichtprüfungen (z. B. `ruff check .`), Review durch den anderen Anbieter, Gate per SHA. |
| Rückweg | Geprüfte Checkpoints mit verlustfreiem Zurücksetzen, Rückgängigmachen einer Übernahme, Backup-Refs. |
| Übergabe | Projektübergabe für neue Sitzungen ohne Rohprotokolle. |

## Was fehlt (nachprüfbar)

1. **AIDO-Suite in der Sandbox grün.** In dieser Sitzung behoben: das Temp-Verzeichnis und HOME
   liegen jetzt im Checkout, Gits Systemkonfiguration ist abgeschaltet. Das Ergebnis des
   vollständigen Sandbox-Laufs steht im Abschnitt „Nachweis“ unten.
2. **Getrennte stabile Instanz.** AIDO, das AIDO entwickelt, darf nicht aus demselben Ordner
   laufen, in den Übernahmen gehen. Vorgesehen: eine stabile Kopie (eigener Worktree auf einem
   freigegebenen Commit mit eigener venv) als „Werkzeug“, der Entwicklungs-Clone als Projekt. Ein
   Update der stabilen Kopie macht der Nutzer bewusst (`git checkout <freigegebener Commit>`,
   Neustart). Der Rückweg ist der vorherige Commit.
3. **Größe der geänderten Dateien.** Ein isolierter Codex-Reviewer bekommt die geänderten Dateien
   im Prompt (bis ca. 120 KB). `scheduler.py` hat rund 100 KB, Änderungen daran würden also knapp
   oder gekürzt geprüft. Abhilfe: `scheduler.py` in kleinere Module teilen, oder Claude als
   Reviewer verwenden (liest selbst, nur lesend).
4. **Projektanweisungen.** Das AIDO-Repository enthält `CLAUDE.md` mit Regeln für den
   menschlich gesteuerten Claude, etwa „commits allowed“. Ein AIDO-Worker darf nicht selbst
   committen. Vor einem Selbstbetrieb muss geprüft werden, ob der eingeschränkte Worker diese
   Datei lädt; die Regeln wären dann abzugleichen.
5. **Browser-Test.** `tests/test_gui_e2e.py` braucht Edge und eine Loopback-Verbindung, die die
   Sandbox sperrt. Er gehört nicht in den Sandbox-Testbefehl, sondern wird bei der Freigabe von
   Hand ausgeführt.

## Empfohlener Testbefehl (config.yaml), sobald 1. belegt ist

```yaml
sandbox_read_roots:
  - C:\Users\<Sie>\AppData\Local\Programs\Git   # Git für die Tests
test_commands:
  aido-pytest: [C:\Pfad\zur\stabilen\venv\Scripts\python.exe, -m, pytest, -q, -p, no:cacheprovider, --ignore=tests/test_gui_e2e.py]
  aido-ruff: [C:\Pfad\zur\stabilen\venv\Scripts\python.exe, -m, ruff, check, .]
```

Projekteinstellungen: Testbefehl `aido-pytest`, Pflichtprüfung `aido-ruff`, Test-Zeitlimit 60–90 min,
Isolation „Sandbox“, Worker Claude Code, Reviewer Codex.

## Nachweis

Vollständiger Lauf der AIDO-Suite (ohne Browser-Test) in der verifizierten Sandbox, Commit
`0f48c1e`, Git als zusätzliche Lesewurzel: **nach 90 Minuten Zeitlimit abgebrochen, bei rund 32 %
der Tests, 2 Fehler**, danach keine Fortschritte mehr. Ohne Sandbox braucht die Suite etwa 6 Minuten.
Vermutete Ursache für das Hängen: Tests mit FastAPI-`TestClient` brauchen intern eine
Loopback-Verbindung, und die sperrt die Sandbox absichtlich (der unabhängige Reviewer hat dasselbe
beobachtet). In Teilläufen (`tests/test_quality.py`, `tests/test_checks.py`) funktionierten
Temp-Verzeichnis, HOME und Git nach den Korrekturen. Dort verbliebene Fehler kamen von zu langen
Pfaden im sehr tiefen Probe-Ordner; einen vollständig grünen Teillauf gibt es noch nicht.

Nächste Schritte: API-Tests für den Sandbox-Befehl ausklammern oder hinter eine Markierung legen,
die zwei Fehler untersuchen, Laufzeit messen. Erst danach gilt Punkt 1 als erfüllt.
