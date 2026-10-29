# Aktueller Nachweisstand nach Integration (29.10.2026)

Die unabhängige IR-1-Nachprüfung hat exakt
`6db597361683cd842f5f8c13821f75a3bc056b42` mit **APPROVED** bewertet:
[unveränderter Originalbericht](independent-review-6db5973.md), zuvor lokal unter
`.agent-output/independent-review-ir1-6db5973.md`, jetzt zusätzlich versioniert.
Anschließend wurde diese SHA nach ausdrücklicher Freigabe nach main integriert
und normal gepusht. Lokal/live GitHub bestätigt; [Integrationsnachweis](../consolidation-20261029/README.md).
Vollständige Host-Suite auf b413274: 719 passed, 28 skipped; unabhängiger
gezielter Nachlauf auf 6db5973: 149 passed. Keine Erweiterung zum Gesamtreview aller
historischen Produktfunktionen und kein neuer Sandbox-/Live-Modellnachweis.

Der folgende Implementierungsbericht ist historisch. Seine damals noch fehlende
unabhängige Freigabe und main-Integration sind inzwischen durch die obigen Nachweise
abgeschlossen. Aktueller Dokumentations-/Git-Abschluss: [GIT_CLOSEOUT.md](../../GIT_CLOSEOUT.md).

---

# IR-1: konsistente Freigabe vor der finalen Übernahme

Stand: 29.10.2026. Branch `fix/ir1-integration-gate`, ab unverändertem Kandidaten
`4890dbedbc0409c01061b29ba69ccc6c76f8d906` (`prep/main-release-20261028`).
Code und Regressionstests: `b4132741671d7e96d5eb9f0b81d4c2fb650283c2`.
Die nachfolgende Dokumentation verändert diesen Code nicht.

## Ursache und begrenzte Korrektur

Der unabhängige Review von 4890dbe meldete IR-1 als Major: `_verify_evidence()`
akzeptierte irgendeine Freigabe für die integrierte Aufgaben-SHA. Das reguläre
Gate verlangte bereits vollständige Reviewabdeckung und weitere Nachweise.
Insbesondere blieben abgeschlossene Runs mit historischen, bei der Migration
mit NULL ergänzten Reviewfeldern übernehmbar.

Die vorhandene Reproduktion `.agent-output/independent-4890dbe-repro.py` wurde vor
der Änderung auf Windows mit der bestehenden venv ausgeführt: reguläres Gate
`blocked`, aber sowohl lokaler Abschluss als auch Fake-GitHub-Merge verschoben
den jeweiligen temporären Zielbranch. Keine echten Benutzerprojekte beteiligt.

`gate.evaluate_run_gate()` bündelt nun die unveränderte reguläre Gate-Policy:
eingefrorene Run-Einstellungen und Einstellungsversion, erforderliche Rollen,
zulässige Harnesses, jüngster relevanter Review, vollständiger Kontext und
Coverage, keine blockierenden Befunde, exakte SHA, erfolgreiche Haupttests,
Pflichtprüfungen und erlaubte vom Reviewer angeforderte Prüfungen. Scheduler und
Git-Abschluss verwenden diese Funktion; `evaluate_gate()` wurde nicht gelockert.

Der Abschluss prüft `integrated_sha` anhand des vorhandenen Git-Commitobjekts.
Ein bereinigter Taskbranch oder später verändertes `head_sha` ersetzt diesen
Stand nicht. Die zusätzliche bisherige Abschlussbedingung, dass auch andere
aufgezeichnete Prüfungen zuletzt bestanden sein müssen, bleibt erhalten.
Fehlende Nachweise verweigern die Übernahme mit Aufgabe, SHA, konkretem
Gate-Grund und Hinweis auf die erforderliche erneute vollständige Prüfung.

Die bereits bestehende GitHub-Prüfung geerbter Runs ist als kleine gemeinsame
Funktion in `finalize.py` verfügbar und gilt nun auch lokal: Frühere, noch nicht
im Ziel enthaltene Runs brauchen ihre eigenen vollständigen Nachweise unter
ihren eigenen Einstellungen; die Kette muss an die Zielbasis anschließen.
Für einen neuen lokalen Zielbranch dient der bestehende Basisbranch als Anker.
Fehlt auch dieser, wird die Übernahme sicher verweigert.

Geändert: `src/aido/engine/{gate,finalize,github,scheduler}.py` und
`tests/test_integration_evidence.py`. Keine neue Migration und keine Produktfeatures.

## Nachweise

Windows 11 (26200), Python 3.13.16 aus `.venv/Scripts/python.exe`.
Alle hier genannten Läufe auf dem Host, ohne AIDOs Sandbox. Vor Beginn der
Host-Prüfungen und erneut unmittelbar vor Auswahl B bestätigte die Prozessabfrage
die Abwesenheit von Python-/AIDO-/uvicorn-Prozessen. Temporäre Daten und Repositories, Mock-/Fake-Agenten;
Testbefehle der synthetischen Runs werden durch `FakeTestRunner` simuliert.
Die AIDO-pytest-Tests selbst und der lokale Git-Transport wurden tatsächlich ausgeführt.

40 neue Regressionstests (20 lokal, 20 mit lokalem Bare-Repo/FakeGh): unvollständiger
Kontext/Coverage, spätere Ablehnung oder technischer Reviewfehler trotz alter
Freigabe, blockierende Befunde, falsche Rolle/Harness/Einstellungsversion/SHA,
fehlende oder fehlgeschlagene Tests, fehlende Pflicht-/angeforderte Prüfungen,
weitere fehlgeschlagene Prüfungen, eingefrorene Einstellungen, bereinigte
Taskbranches, geerbte Altfreigaben samt erneuter vollständiger Prüfung und
automatische Übernahme trotz ausdrücklicher Berechtigung. Nur die 20 Varianten
mit echtem lokalem Git-Transport sind `git_transport` markiert. Die lokalen
Varianten bleiben in Auswahl A; keine bestehenden Marker verändert.

Der Migrationstest kopiert einen synthetisch abgeschlossenen Run in ein mit
den echten Migrationen aufgebautes v4-Schema und führt anschließend die echte
v4→v5-Migration aus. NULL-Nachweise bleiben ungültig. Kein realer Upgradebestand.

- Erster relevanter Regressionslauf: 122 passed, 4 failed (318,95 s).
  Alle vier Fehler waren ein falsch aufgebauter neuer Test-Snapshot
  (`settings_json` ohne äußere `settings`/`settings_version`), anschließend korrigiert.
  Bestehende relevante Tests ohne neue Fehler.
- Erneuter vollständiger IR-1-Regressionslauf: **40 passed**, 1 Warnung, 132,06 s.
  Befehl: `.venv/Scripts/python.exe -m pytest -q -p no:cacheprovider --basetemp=.i2
  tests/test_integration_evidence.py --junitxml=.agent-output/ir1-regression-final.xml`.
- Vollständige Auswahl A auf b413274: **508 passed, 28 skipped, 211 deselected**,
  3 Warnungen, 470,65 s, Exit 0. Befehl:
  `.venv/Scripts/python.exe -m pytest -q -p no:cacheprovider --basetemp=.p5
  -m "not loopback and not git_transport" --junitxml=.agent-output/ir1-b413274-A.xml`.
- Vollständige Auswahl B auf b413274: **211 passed, 536 deselected**, 3 Warnungen,
  293,67 s, Exit 0. Befehl:
  `.venv/Scripts/python.exe -m pytest -q -p no:cacheprovider --basetemp=.p6
  -m "loopback or git_transport" --junitxml=.agent-output/ir1-b413274-B.xml`.
- Zusammen **719 passed, 28 skipped, keine Fehler**. JUnit-Abgleich mit den
  unabhängigen Kandidaten-Inventaren: 747 Fälle, keine A/B-Überschneidung,
  kein bisheriger Fall fehlt; exakt 40 zusätzliche Fälle aus dem neuen Testmodul.
  Die 28 Skips bleiben die Windows-Fälle für POSIX-Berechtigungen bzw. Symlinks.
  Warnungen: bestehende Starlette/httpx-Abkündigung und zweimal Nicht-Sammeln
  der Datenklasse `TestRecord` (je voller Auswahl).
- `.venv/Scripts/python.exe -m ruff check .` → **All checks passed**.
- `.venv/Scripts/python.exe -m ruff format --check src tests` → **97 files already formatted**.
- `git diff --check` → bestanden. `git diff b413274 -- src tests` → leer;
  sämtliche vollständigen Tests gelten exakt für den gesicherten Code/Testcommit.

Die JUnit-Dateien liegen ignoriert unter `.agent-output/`. Eigene Testordner
`.ir`, `.i2`, `.p5` und `.p6` wurden nach Prüfung ihrer absoluten Pfade entfernt;
bestehende Prüfdaten bleiben erhalten. Abschließende Prozessabfrage: keine
Python-/AIDO-/uvicorn-Prozesse.

## Grenzen und unabhängige Nachprüfung

Kein neuer Sandbox-Nachweis, kein echter Modellaufruf, keine GitHub-Live-Übernahme,
keine Prüfung auf macOS/POSIX und keine Änderung der stabilen Installation oder
realer Benutzerdaten. Die Migration ist echt, ihre Eingabedaten sind synthetisch.
Historische unvollständige Reviews werden gesperrt; dieser Fix erzeugt keine
nachträgliche Freigabe und ergänzt keinen neuen UI-/Wiederaufnahmeablauf für Altruns.

Diese Sitzung ist Implementierung und Eigenprüfung, **keine unabhängige Freigabe**.
Eine getrennte Codex-Sitzung soll den finalen Branch-HEAD und den Bereich
`4890dbe..HEAD` prüfen, insbesondere die gemeinsame Policy, die SHA-Bindung,
eingefrorene Einstellungen, Alt-/geerbte Runs, Prüfpflichten und Markerabdeckung.
Der genaue finale HEAD ist dem Abschlussbericht bzw. `git rev-parse HEAD` zu entnehmen.
Dokumentationsnachfolger erweitern keinen unabhängigen Codereview.

Kandidat, main und origin/main bleiben unverändert; kein Merge, Push,
Force-Push, Branch-Löschen, Tag, Release oder Deployment. Rückweg ist die Auswahl
des unveränderten Kandidaten; keine veröffentlichte Historie wird zurückgesetzt.
