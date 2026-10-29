# Qualitäts- und Architekturphase 1 (29.10.2026)

Arbeitsbranch `refactor/quality-phase1-20261029`, abgezweigt von
`docs/git-closeout-20261029` @ `f0bfadf` (= `main` @ `fa22d4b` plus der lokale
Git-Abschlussnachweis; Produktcode/Tests identisch zu `main`). `main` wird nicht verändert.

Status dieses Dokuments: **Arbeitsstand** – wird am Ende der Phase mit Ergebnissen,
Testläufen und Reviewbefund aktualisiert (Abschnitt 6–8).

## 1. Ausgangszustand (gemessen)

| Prüfung | Ergebnis |
|---|---|
| Umgebung A (`not loopback and not git_transport`, Host, `--basetemp=.pt`) | 508 passed, 28 skipped, 361,6 s |
| Umgebung B (`loopback or git_transport`, Host, keine AIDO-Instanz aktiv) | siehe Abschnitt 6 |
| Codeumfang | 33 510 Zeilen Python in `src`/`tests`, 14 JS-Module |

Module über 40 KB (Grenze, ab der AIDOs Codex-Reviewer in Sandbox-Projekten eine Datei
nur noch als Ausschnitt sieht, `review_context.FULL_FILE_LIMIT`):

| Modul | Größe |
|---|---|
| `engine/scheduler.py` | 99 340 B, 2 285 Zeilen |
| `storage/engine.py` | 69 624 B |
| `web/engine_api.py` | 52 957 B |
| `updater/launcher.py` | 43 799 B (bewusst eine Datei: wird als stdlib-Launcher kopiert) |

## 2. Befunde

### 2.1 Robustheit (Fehler)

**R1 – Unbegrenzte Wiederholung echter Agentenaufrufe nach unerwarteten Adapterfehlern
(bestätigt, reproduziert).** Der Scheduler behandelt nur `AgentError`, `GitError` und
`ConflictError`. Wirft ein Adapter (oder die Vorbereitung nach dem Anlegen des Aufrufs,
z. B. das Schreiben der Selbsttest-Spezifikation) eine andere Ausnahme, bleibt der
Aufrufdatensatz dauerhaft `running`, zugestellte Nutzernotizen gelten als zugestellt, und
der nächste Tick startet den Agenten mit neuem Idempotenzschlüssel erneut – ohne
Wiederholungsgrenze, alle ~2 s plus Aufrufdauer. Reproduktion mit Fake-Worker, der
`RuntimeError` wirft: 8 Ticks → 7 Workeraufrufe, 7 verwaiste `running`-Datensätze, Aufgabe
bleibt `implementing`. Gilt ebenso für den Reviewer. Verstößt gegen die Invariante
„begrenzte Wiederholungen“ und kann Abonnementkontingent verbrauchen.

**R2 – Planungsthread ohne Auffangbehandlung.** `PlanningService._run` fängt
`AgentError`, `GitError`, `OSError`, `ConflictError`. Jede andere Ausnahme beendet den
Thread; der Plan bleibt bis zum nächsten Prozessstart `running`.

### 2.2 Architektur und Kopplung

**A1 – Anbieterfähigkeiten als verstreute Namensvergleiche.** Sicherheits- und
Kontextentscheidungen hängen an `harness == "codex-cli"`: Codex-Worker in isolierten
Projekten verweigern (`scheduler._preflight`, `overview`, Adapter), Reviewmaterial inline
statt Dateizugriff (`scheduler._review_step`), Projektübersicht für den Planer
(`planning._run`), Selbsttests ohne AIDO-Sandbox-Wrapper (`scheduler._self_test`). Ein
weiterer Anbieter (Ollama) müsste jede Stelle finden; eine vergessene Stelle wäre eine
Sicherheitslücke.

**A2 – Sehr große Module.** `scheduler.py` vereint Run-Lebenszyklus, Startprüfungen,
Worker-, Test-, Review-, Gate-, Integrations-, Fehler- und Kontingentlogik in einer Klasse
und Datei (99 KB). Der eigene Reviewer sieht sie in Sandbox-Projekten nur als Ausschnitt
(dokumentierte offene Entscheidung E1 in `SELF_DEVELOPMENT.md` §6/§7, Empfehlung: teilen).
Gleiches, schwächer, für `storage/engine.py`.

**A3 – Private Querzugriffe.** `planning.py` nutzt `orch._git`, `orch._clock`,
`orch._fresh_checkout` (mit `noqa: SLF001`). Kein Fehler, aber versteckte Kopplung.

### 2.3 Doppelte Logik

- Bereitschaft einer Aufgabe zweimal implementiert (`next_ready_task`, `ready_task_ids`).
- Laufgrenzen (Höchstdauer, Deadline) und Zeitfensterwartung doppelt in
  `_between_tasks` und `_boundary_after_wait`.
- Agentenaufruf-Abschluss (Erfolg/Fehler, Dauer, Kontingentschnappschuss) doppelt in
  Worker- und Reviewerschritt.
- Plausibilitätsgrenze für Reset-Zeiten doppelt (`MAX_PLAUSIBLE_RESET` und
  `timedelta(days=8)` in `planning.py`).

### 2.4 Ungenutzter Code

`GitRepo.is_clean`, `commits_between`, `worktree_paths`, `log_subjects`,
`models.OPEN_RUN_STATES` (die offene Run-Definition ist `Run.is_open` über `finished_at`;
die Konstante war irreführend), `updater.install.release_by_tag`. Geprüft per Volltextsuche
in `src`, `tests`, statischen JS-Dateien und Nachweisskripten.

### 2.5 Dokumentation

- `ARCHITECTURE.md` trägt den Titel „AIDO 0.3“, Version ist 0.2.0; Komponententabelle
  ohne `factory`, `quota`, `window`, `checkpoints`, `handoff` im Kopf, ohne Hinweis auf
  Sicherheitsgrenzen je Anbieter.
- `DEVELOPMENT_PLAN.md` führt GitHub-PRs als offen (seit Ausbauphase 3 umgesetzt).
- `WEB_DASHBOARD.md`, `PRODUCT_REQUIREMENTS.md`, `ACCEPTANCE_CRITERIA.md` beschreiben den
  v0.1/MVP-Stand ohne deutlichen Hinweis, dass sie historisch sind.
- README-Befehlstabelle ohne `install-stable` und `release-gates`.
- Kein Dokumentverzeichnis, das aktuelle von historischen Dokumenten trennt.

### 2.6 Tests

Insgesamt aussagekräftig (Commitbindung, Gate, Recovery, Koordination, Migrationen mit
temporären Daten). Fehlend: Regressionstests für R1/R2. Zeitabhängigkeit gering (10
`sleep`-Stellen, jeweils kurz und begründet). Die Aufteilung A/B ist dokumentiert und
überprüfbar; keine Änderung nötig.

## 3. Priorisierung

| # | Maßnahme | Risiko bestehender Funktionen | Nutzen | Aufwand | Entscheidung |
|---|---|---|---|---|---|
| 1 | R1/R2 beheben, Aufrufabschluss zentralisieren, Regressionstests | gering | hoch (Kontingent, begrenzte Wiederholung) | klein | **umsetzen** |
| 2 | A1: eine Fähigkeitstabelle je Anbieter (`agents/capabilities.py`) | mittel (sicherheitsrelevant, gut getestet) | hoch (Sicherheit, Ollama-Vorbereitung) | klein–mittel | **umsetzen**, Adapterprüfung bleibt zusätzlich |
| 3 | Doppelte Logik 2.3, ungenutzter Code 2.4 | gering | mittel | klein | **umsetzen** |
| 4 | A2: `scheduler.py` nach Ablaufstufen in Dateien < 40 KB teilen (API unverändert) | mittel (mechanisch, 719 Tests) | hoch (Reviewbarkeit, E1) | mittel | **umsetzen** |
| 5 | A2: `storage/engine.py` teilen | gering | mittel | mittel | nach 4 bewerten |
| 6 | Dokumentation 2.5 | keins | mittel | klein | **umsetzen** |
| 7 | `web/engine_api.py` (53 KB, ein Closure-Router) teilen | mittel | gering–mittel | mittel | **nicht jetzt** (siehe 5.) |
| 8 | Launcher teilen | hoch | – | – | **nein**: Einzeldatei-Kopie ist Teil des Updatedesigns |
| 9 | A3 private Querzugriffe | gering | gering | klein | nur wo ohnehin berührt |

## 4. Besonders geschützte Bereiche

Updater/`DataGate`/Launcher, gemeinsame Gate-Policy (`evaluate_run_gate`, IR-1),
Git-/GitHub-Abschluss (`finalize.py`, `github.py`, `git/repo.py` außer Entfernen
ungenutzter Lesemethoden), Sandbox-Profil und Proben, Umgebungsfilter, Rollenwerkzeuge,
Datenbankschema (keine Migration). Diese Dateien werden nicht inhaltlich verändert.

## 5. Bewusst nicht umgesetzt

Siehe Tabelle Abschnitt 3 (Zeilen 7–9); Begründungen und Restschulden in Abschnitt 8.

## 6. Durchgeführte Änderungen

(wird fortgeschrieben)

## 7. Tests und Reviews

(wird fortgeschrieben)

## 8. Verbleibende technische Schulden

(wird fortgeschrieben)
