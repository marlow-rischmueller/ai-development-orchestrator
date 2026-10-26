# Echter GitHub-Integrationstest – 26.10.2026

Privates Wegwerf-Repository `marlow-rischmueller/aido-github-demo` (nur für diesen Test angelegt,
keine wichtigen Daten). AIDO lief als eigene Instanz mit eigenem Datenordner (`AIDO_HOME`) auf
`127.0.0.1:8765`, Code-Stand dieses Branches. Alle Schritte wurden über die AIDO-Oberfläche
ausgelöst (Edge, per Playwright gesteuert, Bildschirmfotos lokal); ein paar Fehlerfälle zusätzlich
direkt über dieselbe HTTP-API, die die Oberfläche benutzt. Anmeldung: vorhandenes `gh`-Login
(Schlüsselbund) und Git Credential Manager; keine Zugangsdaten gelesen, kopiert oder protokolliert.
Echte Agenten nur mit den Abo-Anmeldungen (Claude Pro, ChatGPT Plus).

## Ablauf 1 – vollständiger Weg bis zum Merge (Run `20261026-102729-2f6e`)

| # | Schritt (Oberfläche) | Ergebnis |
|---|---|---|
| 1 | Projekt registrieren (System & Hilfe) | ok |
| 2 | Einstellungen: echte Agenten, Worker Claude `sonnet`/medium, Reviewer Codex `gpt-6.1-sol`/high, Sandbox, Tests `python-unittest`, Pflichtprüfung `py-compile` | gespeichert (Version 2) |
| 3 | Aufgabe T1 „Funktion klein() ergänzen“ im Board anlegen, Run starten | Sandbox nachgewiesen, Run läuft |
| 4 | Claude setzt um → Commit `961d7c6` | 2 Dateien, +14/−1 |
| 5 | AIDO-Tests in der Sandbox auf `961d7c6` | `python-unittest` passed (3 Tests), `py-compile` passed |
| 6 | Codex-Review auf `961d7c6` | approved, keine Befunde, anderer Anbieter |
| 7 | Git → GitHub-Stand abfragen → Integrationsbranch pushen | auf GitHub `961d7c6` |
| 8 | „PR anlegen“ | PR #1, Basis `main`, Kopf `961d7c6`, `MERGEABLE/CLEAN` |
| 9 | PR-Text prüfen | Tabelle mit Aufgabe, Commit, Tests (mit Zusammenfassung), Review (Modell/Effort, Anbieter), Sandbox, Basis- und Endstand – nach den Korrekturen unten |
| 10 | Merge-Sperren mit echten GitHub-Commit-Status (`aido-demo/ci`) | `failure` → „Fehlgeschlagene GitHub-Checks: aido-demo/ci“; `pending` → „GitHub-Checks laufen noch“; beide Male `main` unverändert |
| 11 | Status `success`, „In main mergen“ | gemergt |
| 12 | Kontrolle | GitHub `main` = `961d7c6` (Elter `3dd2212`, kein Merge-Commit), PR #1 `MERGED` mit Merge-Commit = `961d7c6` – genau der geprüfte Commit |
| 13 | Git → „In main übernehmen“ (lokal) | lokales `main` = `origin/main` = `961d7c6` (Fast-Forward der Arbeitskopie) |

## Ablauf 2 – Fehlerfälle (Run `20261026-104338-3d28`, PR #2)

T2 „Funktion umkehren()“ mit echten Agenten (Commit `bc0dd35`, Tests + Review ok), PR #2 per
Oberfläche angelegt. Danach:

| Fall | Wie erzeugt | AIDO-Verhalten |
|---|---|---|
| Git ohne Anmeldung | Server mit leerem `GH_CONFIG_DIR`, ohne Git-System-/Global-Konfiguration (kein Credential Manager) | Status, Push, PR, Merge abgelehnt in ca. 10 s, ohne Rückfrage/Hängen: „Git hat keine GitHub-Anmeldung – … `gh auth login` und danach `gh auth setup-git` …“ |
| nur `gh` ohne Anmeldung | nur `GH_CONFIG_DIR` leer | Branchstatus funktioniert weiter (Git), PR-Abfrage/PR/Merge abgelehnt: „Nicht bei GitHub angemeldet – … `gh auth login`“; `main` unverändert |
| Netzwerk weg | `HTTPS_PROXY` auf geschlossenen lokalen Port | „GitHub ist nicht erreichbar (Netzwerk)“ |
| Basis auf GitHub bewegt | fremder Commit `7976528` auf `main` (zweiter Klon) | Merge abgelehnt (409): „main auf GitHub hat neue Commits …“; `main` bleibt `7976528` |
| fremder Commit auf dem Integrationsbranch | Commit `8d25db3` auf `aido/integration/…3d28` gepusht; **GitHub selbst meldet PR #2 als `MERGEABLE/CLEAN`** | Status „GitHub hat Commits, die lokal fehlen“, kein Merge-Knopf mehr, Hinweis; Merge per API abgelehnt („steht auf GitHub auf 8d25db3292, nicht auf dem geprüften Commit …“); PR-Aktualisierung → Push abgelehnt („kein Force-Push“); Remote-Branch unverändert `8d25db3` |

## Ablauf 3 – Automatik (Run `20261026-105324-2f14`, PR #3)

Einstellungen per Oberfläche: Push nach jeder Aufgabe, PR am Run-Ende, automatischer Merge,
Basis-Branch-Aktualisierung erlaubt. T3 „zeichen_zaehlen()“ (Commit `5c99f69`, Tests + Review ok).

- Sicherungs-Push nach der Aufgabe: ok (Ereignis `github_pushed`).
- PR #3 automatisch angelegt (Ereignis `github_pr`, „automatic“).
- Automatischer Merge: korrekt abgelehnt, weil `main` auf GitHub den fremden Commit hat; als
  Ereignis `github_failed` mit Grund festgehalten.
- Run 3 baut auf dem nicht gemergten Run 2 auf; PR #3 enthält daher auch T2 (`bc0dd35`). Der
  PR-Text listet jetzt beide (T2 mit Herkunft „aus Run …, noch nicht in main“).

## Bei diesem Test gefundene und behobene Fehler

| # | Problem | Behebung | Test |
|---|---|---|---|
| G1 | GitHub-Karte: die Oberfläche baut die Git-Seite alle 3 s neu; das Ergebnis der mehrere Sekunden dauernden Abfrage landete in einem bereits ersetzten Element – **der GitHub-Stand war nie sichtbar** | Ergebnis wird je Projekt zwischengespeichert und bei jedem Neuaufbau gezeichnet; „wird abgefragt …“-Zustand; Abfragezeit | live (Oberfläche) |
| G2 | PR-Text ohne Reviewer-Modell (Codex meldet keins), ohne Testzusammenfassung, Isolation, Basis/Endstand | angefordertes Modell + Effort, Anbieter-Unabhängigkeit, Testzusammenfassung, Sandbox, Basis/Endstand | `test_pull_request_per_run_with_evidence_and_update` |
| G3 | Echte GitHub-Checks melden `UNSTABLE`; AIDO prüfte das vor den Checks → unklare Meldung „nicht sauber mergebar (MERGEABLE, UNSTABLE)“ | Checks zuerst, Meldung nennt den Check | 2 neue Fälle mit dem echten `StatusContext`-Format |
| G4 | Nach dem Merge zeigte lokales `main` „abweichend – GitHub hat andere Commits“, obwohl es nur zurücklag | „GitHub neuer – lokal mit git pull aktualisieren“ bzw. „GitHub hat Commits, die lokal fehlen“ | `test_status_shows_repository_and_branch_relations` |
| G5 | Gemergter PR bot „PR anlegen“ an (würde bei GitHub scheitern) | Hinweis „Gemergt …“ statt Knöpfen | live |
| G6 | Merge-Knopf auch, wenn der PR auf einen fremden, ungeprüften Commit zeigt; Ablehnung nannte nur „Stand geändert“ bzw. „bitte zuerst pushen“ (unmöglich) | Knopf nur bei PR-Kopf = geprüfter Commit, sonst Erklärung; präzise Ablehnungen | `test_a_foreign_commit_on_the_remote_integration_branch_is_never_merged` |
| G7 | Fehlende Git-Anmeldung: Hinweis nur `gh auth setup-git` (hilft nicht ohne gh-Login) und „für den Push“ auch bei Lesezugriffen | Hinweis `gh auth login` + `gh auth setup-git` | `test_missing_logins_and_network_errors_are_explained_without_secrets` (echte Fehlertexte) |
| G8 | PR eines Runs, der auf einem nicht gemergten Run aufbaut, verschwieg dessen Commits; die Merge-Prüfung prüfte nur die Aufgaben des aktuellen Runs | PR-Text listet alle geprüften Aufgaben zwischen GitHub-Basis und Kopf; Merge verlangt Nachweise auch der früheren Runs und eine lückenlose Kette geprüfter Basen | `test_a_run_on_an_unmerged_run_lists_and_checks_the_inherited_commits` |

## Nicht getestet bzw. nur simuliert

- **Erfolgreicher *automatischer* Merge auf GitHub**: nur mit lokalem Bare-Repository. Live
  verhinderte der absichtlich erzeugte fremde Commit auf `main` den Fast-Forward (korrekt). Der
  manuelle Merge nutzt dieselbe Funktion und war live erfolgreich.
- **Geschützter Basisbranch** (Branch Protection lehnt den direkten Fast-Forward ab): nicht
  eingerichtet; die Meldung dafür ist nur mit simulierten Ausgaben geprüft.
- **„Changes requested“ eines GitHub-Reviewers**: beim eigenen PR nicht möglich; nur simuliert.
- **Zeitüberschreitung von GitHub** (statt Verbindungsfehler): nur simuliert.
- **Aufräumen**: AIDO löscht keine Remote-Branches (gewollt); die Branches der drei Runs und PR #2/#3
  bleiben im Demo-Repository offen.

## Zustand des Demo-Repositorys nach dem Test

`main` = `7976528` (fremder Simulations-Commit auf `961d7c6`); PR #1 gemergt; PR #2 offen mit
fremdem Commit `8d25db3`; PR #3 offen (T2+T3), wegen des fremden `main`-Commits nicht per
Fast-Forward mergebar. Das Repository kann gelöscht werden (`gh repo delete
marlow-rischmueller/aido-github-demo` – nur durch Sie).
