# Qualitäts- und Architekturphase 1 (29.10.2026) – Ergebnis A

Arbeitsbranch `refactor/quality-phase1-20261029`, abgezweigt von
`docs/git-closeout-20261029` @ `f0bfadf` (= `main` @ `fa22d4b` plus der lokale
Git-Abschlussnachweis; Produktcode/Tests identisch zu `main`). `main` wurde nicht verändert.
Nachweise: [`evidence/quality-20261029/`](evidence/quality-20261029/README.md).

## 1. Ausgangszustand (gemessen auf f0bfadf)

| Prüfung | Ergebnis |
|---|---|
| Umgebung A (`not loopback and not git_transport`, Host, `--basetemp=.pt`) | 508 passed, 28 skipped (361,6 s) |
| Umgebung B (`loopback or git_transport`, Host, keine AIDO-Instanz aktiv) | 211 passed (222,4 s) |
| Summe | **719 passed, 28 skipped** – entspricht dem dokumentierten Stand |

Module über 40 KB (Grenze, ab der AIDOs Codex-Reviewer in Sandbox-Projekten eine Datei
nur noch als Ausschnitt sieht, `review_context.FULL_FILE_LIMIT`): `engine/scheduler.py`
99 KB, `storage/engine.py` 70 KB, `web/engine_api.py` 53 KB, `updater/launcher.py` 44 KB.

## 2. Gefundene Probleme

### Fehler (Robustheit)

- **R1 – unbegrenzte Wiederholung echter Agentenaufrufe.** Eine Ausnahme, die kein
  `AgentError` ist (Adapterfehler, Dateisystemfehler bei der Vorbereitung), ließ den
  Aufrufdatensatz dauerhaft `running`; jeder Tick startete den Agenten neu, ohne Grenze
  (Reproduktion: 8 Ticks → 7 Workeraufrufe). Gleiches für Reviewer.
- **R2 – Planungsthread ohne Auffangbehandlung**: unerwartete Ausnahme → Plan bleibt `running`.
- **R3 – widersprüchliche Prompts** für Reviewer/Planer ohne Dateizugriff (isolierter Codex):
  „You may read files“ und später „You cannot open files“.
- Während der unabhängigen Reviews zusätzlich aufgedeckt (alle behoben, §5):
  Aufräumfehler konnte den eigentlichen Fehler verdecken; ein Scheduler-Prozess, der seine
  Lease verloren hatte (z. B. nach Standby), konnte weiterarbeiten und Datensätze des neuen
  Lease-Inhabers verändern; der synchrone Treiber `run_until_idle` hatte keinen Heartbeat.

### Architektur und Kopplung

- **A1** – Sicherheitsregeln je Anbieter als verstreute `harness == "codex-cli"`-Vergleiche
  (Codex-Worker in isolierten Projekten, Inline-Reviewmaterial, Planer-Übersicht,
  Selbsttest-Wrapper) in Scheduler, Planung und Übersicht.
- **A2** – sehr große Module (`scheduler.py`, `storage/engine.py`), offene Entscheidung E1.
- **A3** – private Querzugriffe (`planning.py` auf `orch._git`, `_clock`, `_fresh_checkout`).

### Doppelte Logik / ungenutzter Code

Bereitschaft von Aufgaben, Laufgrenzen und Zeitfensterwarten je doppelt; Abschluss von
Agentenaufrufen doppelt; Reset-Plausibilitätsgrenze doppelt. Ungenutzt:
`GitRepo.is_clean/commits_between/worktree_paths/log_subjects`, `models.OPEN_RUN_STATES`,
`install.release_by_tag`.

### Dokumentation

Falsches Versionslabel („0.3“), veraltete Komponententabelle, „GitHub-PRs offen“ im
Entwicklungsplan, MVP-Dokumente ohne Historienhinweis, unvollständige README-Tabellen,
kein Verzeichnis aktueller vs. historischer Dokumente.

## 3. Priorisierung und Entscheidungen

| # | Maßnahme | Entscheidung | Begründung |
|---|---|---|---|
| 1 | R1/R2 beheben, Aufrufabschluss zentralisieren | umgesetzt | Kontingentschutz, begrenzte Wiederholungen sind Kerninvariante |
| 2 | Fähigkeitstabelle je Anbieter (A1) | umgesetzt | eine Quelle für Sicherheitsregeln; Voraussetzung für Ollama |
| 3 | Doppelte Logik, ungenutzter Code | umgesetzt | geringes Risiko, weniger Divergenzgefahr |
| 4 | `scheduler.py` aufteilen (A2/E1) | umgesetzt | jede Datei < 40 KB → vollständig reviewbar |
| 5 | `storage/engine.py` aufteilen | umgesetzt | gleiche Begründung, rein mechanisch |
| 6 | R3 Prompt-Widerspruch | umgesetzt | betrifft heutige isolierte Codex-Reviews und künftige lokale Modelle |
| 7 | Dokumentation | umgesetzt | |
| 8 | `web/engine_api.py` (53 KB) teilen | **nicht umgesetzt** | ein Closure-Router mit gemeinsamen Hilfen; Aufteilung erfordert Router-Kontextobjekt und Umbau aller Routen – Nutzen geringer als Risiko in dieser Phase |
| 9 | `updater/launcher.py` teilen | **nicht umgesetzt** | wird als einzelne stdlib-Datei kopiert; Teilen würde das Updatedesign ändern |
| 10 | A3 private Querzugriffe | **nicht umgesetzt** | kosmetisch, betrifft mehrere Module; als Restschuld notiert |
| 11 | Harness-Regeln im JavaScript (`settings.js`) aus dem Server liefern | **nicht umgesetzt** | GUI-Änderung ohne Browser-E2E-Lauf in dieser Phase; Server erzwingt die Regeln ohnehin |

## 4. Umgesetzte Änderungen

| Commit | Inhalt |
|---|---|
| `507d118` | `_call_agent`: jeder Agentenaufruf endet mit Datensatz; unerwartete Ausnahmen → begrenzte technische Wiederholung; Notizen kehren zurück; Planungsthread fängt alles ab; Duplikate und toter Code entfernt |
| `02a790a` | `agents/capabilities.py`: Fähigkeitstabelle; Scheduler, Planung, Übersicht nutzen sie; Adapterprüfung bleibt |
| `2df2dd8` | `scheduler.py` → `scheduler` (Lebenszyklus, `tick`, Helfer), `run_start`, `worker_step`, `verification`, `task_outcome` (Mixins, 85 Definitionen per AST als unverändert verglichen) |
| `eedcbb8` | `storage/engine.py` → `engine`, `store_base`, `evidence`, `plans_messages` (91 Definitionen unverändert, kein SQL/Schema geändert) |
| `8f50834` | Architektur, Entwicklungsplan, README, Dokumentverzeichnis `docs/README.md`, Historienhinweise |
| `8d3e779` | Prompt-Einleitung entspricht dem tatsächlichen Dateizugriff (R3) |
| `1d54fde` | Review 1: Aufrufdatensatz vor Aufräumen abschließen; verwaiste `running`-Aufrufe → begrenzte Wiederholung; Import-Kompatibilität; Index-Formulierung |
| `030bc5f` | Review 2: Lease-Prüfung vor jedem Schritt, Heartbeat bricht laufenden Schritt bei Lease-Verlust ab, bedingtes Schließen verwaister Aufrufe, `MAX_TITLE` |
| `0211b98` | Review 3: Lease-Besitz in derselben Transaktion wie das Schließen verwaister Aufrufe; Heartbeat und Fehlermeldung für `run_until_idle` |
| `0cd2267` | Review 4 (low): `run_until_idle` fragt den Lease-Besitz vor dem Rückkehren erneut ab |
| `630ac33` | Review 5 (medium): ein Speicherfehler bei dieser letzten Prüfung bleibt ein Speicherfehler statt „Übernahme“ |
| *(Abschluss)* | dieser Bericht, Nachweise, Übergabe |

Veränderte Architektur: siehe `ARCHITECTURE.md` (Abschnitte „Module size and the
orchestrator mixins“, „Provider capabilities“, Invarianten). Öffentliche Namen von
`aido.engine.scheduler` und `aido.storage.engine` bleiben importierbar (Test
`test_names_from_before_the_module_split_stay_importable`). Keine Datenbankmigration.

**Besonders geschützt und unverändert**: Updater/`DataGate`/Launcher, gemeinsame
Gate-Policy (`evaluate_run_gate`, IR-1), Git-/GitHub-Abschluss, Sandbox-Profil und Proben,
Umgebungsfilter, Rollenwerkzeuge, Datenbankschema. Geändert am Scheduler-Service wurde nur
die Lease-Absicherung (zusätzliche Prüfung, keine gelockerte).

## 5. Tests

Neue Tests (alle schlagen auf dem jeweils vorherigen Stand fehl und bestehen danach):
`tests/test_agent_failures.py` (14: begrenzte Wiederholung Worker/Reviewer, Notizen,
Planer, Aufräumfehler, verwaiste Aufrufe, Lease-Verlust vor/während eines Ticks,
Heartbeat, synchroner Treiber, Import-Kompatibilität), `tests/test_capabilities.py` (4),
`tests/test_review_context.py` (+1 Planer-Prompt, +2 Zusicherungen). Kein Test entfernt,
abgeschwächt oder neu markiert.

| Stand | A | B | Ruff / Format / diff-check |
|---|---|---|---|
| `f0bfadf` (Ausgang) | 508 passed, 28 skipped | 211 passed | – |
| `2df2dd8` (Scheduler geteilt) | 516 passed, 28 skipped | – | – |
| `8f50834` (Review 1) | 516 passed, 28 skipped | 211 passed | sauber |
| `1d54fde` (Review 2) | 520 passed, 28 skipped | 211 passed | sauber |
| `030bc5f` (Review 3) | 523 passed, 28 skipped | 211 passed | sauber |
| `0211b98` (Review 4) | abgebrochen bei ca. 50 %, durch `0cd2267` ersetzt | – | – |
| `0cd2267` | abgebrochen, durch `630ac33` ersetzt | – | – |
| `630ac33` (**Endstand Code**) | 527 passed, 28 skipped, 377,5 s | 211 passed, 220,1 s | sauber (107 Dateien formatiert) |

Ausführung: Host, Windows 11, Python 3.13.16, `.venv`, kurze `--basetemp`, getrennte
Arbeitsbäume, vor B keine AIDO-Instanz. Keine Sandbox-Ausführung von A (Host-Lauf), keine
echten Modell- oder GitHub-Aufrufe. Die 28 Übersprungenen sind die bekannten
POSIX-/Symlink-Tests.

## 6. Unabhängige Reviews (Codex CLI 0.165, `codex exec --sandbox read-only`, getrennter Arbeitsbaum)

| Review | Bereich | Ergebnis | Behandlung |
|---|---|---|---|
| 1 | `f0bfadf..8f50834` | CHANGES_REQUESTED: 2 medium, 2 low | 3 behoben, 1 begründet abgelehnt (ConflictError-Weitergabe würde unbegrenzte Neustarts öffnen) – in Review 2 als „sound“ bestätigt |
| 2 | `8f50834..1d54fde` | CHANGES_REQUESTED: 1 medium, 1 low | behoben in `030bc5f` |
| 3 | `1d54fde..030bc5f` | CHANGES_REQUESTED: 1 medium, 1 low | behoben in `0211b98` |
| 4 | `030bc5f..0211b98` | **APPROVED** (1 low) | low behoben in `0cd2267`; Formulierung der Abbruchzeit präzisiert |
| 5 | `0211b98..0cd2267` | CHANGES_REQUESTED (1 medium) | behoben in `630ac33` |
| 6 | `0cd2267..630ac33` | **APPROVED**, keine Befunde | `CONTEXT_COMPLETE: false` nur, weil die früheren Berichte im Prüf-Arbeitsbaum fehlten (unversioniert); erster Versuch durch ChatGPT-Plus-Limit abgebrochen, nach dem gemeldeten Reset wiederholt |

(Ein erster Versuch von Review 2 brach mit „Selected model is at capacity“ ab und wurde
wiederholt.) Berichte unverändert in `evidence/quality-20261029/`.

## 7. Verbleibende technische Schulden und Risiken

- **Lease-Verlust während eines laufenden Schritts**: Ein Prozess, der mitten in einem
  Schritt seine Lease verliert (z. B. Standby > 90 s), kann diesen einen Schritt noch zu Ende
  schreiben, bis der Heartbeat ihn abbricht (Erneuerung alle 15 s bei Abfrage alle 2 s, also nach etwa 16 s plus Verzögerungen). Folgeschritte und das Schließen fremder
  Aufrufe sind jetzt abgesichert. Vollständiges Fencing bräuchte eine Besitzprüfung in jeder
  Schreibtransaktion (eigene Designentscheidung). Mildernd: Keep-awake während Runs.
- `web/engine_api.py` (53 KB) und `updater/launcher.py` (44 KB) bleiben über 40 KB.
- Private Querzugriffe von `planning.py` auf den Orchestrator.
- GUI-Logik dupliziert Anbieterregeln (`settings.js`); der Server erzwingt sie.
- Die Mixin-Aufteilung ordnet Dateien, ändert aber nicht die Kopplung innerhalb der
  Klasse; eine echte Zerlegung in Komponenten wäre ein eigener Schritt.
- Bestehende Grenzen aus `SECURITY.md`/`UPDATER.md` unverändert (u. a. Umgebung B manuell,
  alte stabile Installation mit altem Launcher).

## 8. Ergebnis

Phase 1 ist auf dem Branch vollständig umgesetzt, getestet und unabhängig geprüft: Endstand
`630ac33` mit 738 passed, 28 skipped und Codex-Review APPROVED ohne Befunde. Kein Merge nach
`main`, keine Änderung an der stabilen Installation.
