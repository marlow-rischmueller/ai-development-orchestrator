# AIDO entwickelt AIDO – Stand Ausbauphase 5 (26.10.2026, nachts)

**Kurzantwort: Ja, ein erster echter Durchlauf ist gelungen.** Eine getrennte stabile AIDO hat über
ihre Oberfläche das AIDO-Entwicklungsrepository geplant, umgesetzt, getestet, unabhängig reviewen
lassen und in einen Integrationsbranch übernommen (Nachweis: `docs/evidence/phase5/`).

## Einrichtung (einmalig, ohne Adminrechte)

1. `aido install-stable --source <Quelle> [--tag vX | --ref <Branch>] --root <Ordner>` – eigene
   Quellkopie und venv je Version (inkl. pytest/ruff), getrennt vom Entwicklungsordner.
2. Datenordner: Standard sind die normalen AIDO-Datenordner; für den Probelauf wurde
   `C:\Users\Darts\AIDO-stable-home` per `AIDO_HOME` verwendet. `config.yaml` mit
   `allow_real_agent_calls: true`, `sandbox_read_roots` (Git) und Testbefehlen:

   ```yaml
   test_commands:
     aido-pytest: ["{aido_python}", -m, pytest, -q, -p, no:cacheprovider, --basetemp=.pytest-tmp, -m, not loopback and not git_transport]
     aido-ruff: ["{aido_python}", -m, ruff, check, .]
     aido-format: ["{aido_python}", -m, ruff, format, --check, src, tests]
   ```

   `{aido_python}` ist der Interpreter der laufenden stabilen Version – bleibt nach Updates gültig.
3. In der GUI: Projekt registrieren, Testbefehl `aido-pytest`, Pflichtprüfungen `aido-ruff` und
   `aido-format`, Sandbox, Worker Claude Code, Reviewer/Planer Codex (Modell/Effort automatisch),
   Basis-Branch = Entwicklungsbranch, Projektregeln eintragen.
4. Planen → Plan übernehmen → Run starten. Das Ergebnis liegt auf `aido/integration/…`.
5. **Vor einer Übernahme:** Testumgebung B außerhalb der Sandbox bei gestoppter AIDO ausführen;
   für eine neue stabile Version `aido release-gates --tag` (A, B, Lint, Format).

## Was der erste Lauf zeigte

- Lauf 1 deckte zwei echte Regressionen im Entwicklungsbranch auf (die Gates griffen); der Worker
  korrigierte richtigerweise nur seinen eigenen Anteil. Nach Reparatur der Basis lief Lauf 2 ohne
  Korrekturrunde durch (Review: 0 Befunde).
- Grenzen: Die Risiko-Erkennung der Modellwahl stufte die Aufgabe per Stichwort zu Unrecht als
  „sensibel“ ein; Umgebung B bleibt ein bewusster manueller Schritt.

---

# Kann AIDO AIDO selbst weiterentwickeln? (Stand 26.10.2026, Abend)

**Kurzantwort:** Fast. Die frühere Hürde „AIDO-Suite in der Sandbox nicht grün“ ist aufgeklärt.
Mit dem unten stehenden Testbefehl laufen alle Tests, die keine Loopback-Verbindung brauchen, in
der Sandbox grün und schnell (Nachweis unten). Für eine sichere Routine fehlen noch drei
organisatorische Schritte, die nur Sie entscheiden bzw. ausführen können: die getrennte stabile
Instanz, die Prüfung des Loopback-Teils außerhalb der Sandbox als Freigabeschritt und
Projektregeln für die Agenten. Das sind keine neuen Funktionen. Eine echte Lücke bleibt bei der
Größe der Dateien für den Codex-Reviewer.

## 1. Ursachen der bisherigen Sandbox-Testprobleme (reproduziert)

Bisher: vollständiger Lauf in der Sandbox nach 90 min bei ~32 % abgebrochen, 2 Fehler; ohne
Sandbox ~6 min. Gezielte Läufe mit genau AIDOs Sandbox-Profil und -Umgebung
(`SandboxedTestRunner`, Git als Lesewurzel) ergaben vier voneinander unabhängige Ursachen:

| # | Ursache | Nachweis | Art |
|---|---|---|---|
| U1 | **Loopback gesperrt → jede asyncio-Ereignisschleife hängt für immer.** Unter Windows emuliert CPython `socket.socketpair()` über eine Loopback-TCP-Verbindung (`_fallback_socketpair`). AIDOs Profil sperrt das Netz einschließlich Loopback; die Verbindung wird verworfen statt abgelehnt, `accept()` wartet ewig. `asyncio.new_event_loop()` (ProactorEventLoop) braucht diese Verbindung, also auch FastAPI-`TestClient` (anyio-Portal), uvicorn und der Browser-Test. | `python -c "socket.socketpair()"` in der Sandbox: nach 600 s noch blockiert. Stack eines `TestClient`-Tests: `TestClient → anyio start_blocking_portal → asyncio.new_event_loop → _make_self_pipe → _fallback_socketpair → accept`. `AF_UNIX` gibt es in CPython unter Windows nicht. | Einschränkung der Testumgebung (gewollte Sicherheitsgrenze), kein Programmfehler |
| U2 | **Der erste `TestClient`-Test blockierte den ganzen Lauf.** `test_engine_api.py` kommt alphabetisch nach 200 von ~580 Tests (≈ 32–34 %), daher der Stillstand „bei etwa 32 %“ bis zum Zeitlimit. | Teillauf der 200 Tests davor: 199 bestanden in 200 s | Folge von U1 |
| U3 | **`$GIT_DIR` zu lang in tiefen Checkouts.** AIDOs Prüf-Checkouts liegen unter `%LOCALAPPDATA%\AIDO\checkouts\<32 Zeichen>` (77 Zeichen). Darunter legen pytest und AIDOs Temp-Ordner `.aido-tmp-…\pytest-of-unknown\pytest-0\<Testname>` an, darin die Test-Repos samt Worktrees. Git for Windows bricht ab mit `fatal: '$GIT_DIR' too big`. AIDO behandelt das richtig als begrenzte technische Wiederholung mit Wartezeit, aber zwei Tests warteten mit unbegrenzter `while`-Schleife auf einen Status, und die Testuhr läuft nicht weiter: **Endlosschleife statt Fehler**. | Auch **ohne Sandbox** mit gleich tiefem `--basetemp` reproduziert; mit `--basetemp=.pytest-tmp` in gleicher Tiefe bestanden (2,6 s). `LongPathsEnabled` ist auf diesem Rechner nicht gesetzt. | Testfehler (unbegrenzte Schleife) + Pfadlängen-Grenze der Umgebung |
| U4 | **Fehler 1 von 2: `test_cli.py::test_python_module_entry_point`** – „No module named aido“. Der Kindprozess `python -m aido` erbt nicht pytests `pythonpath = ["src"]` und importiert AIDO über die editierbare Installation der venv, also aus `C:\…\Projects\AIDO\src`. In der Sandbox ist dieser Ordner nicht lesbar. **Ohne Sandbox testete der Test dadurch stillschweigend den Code des Hauptordners statt des geprüften Checkouts** (nachgewiesen: aus einem anderen Checkout importiert der Kindprozess `…\Projects\AIDO\src\aido\__init__.py`). Gleiches gilt für den echten Server-Test in `test_serve.py`. | Teillauf; Importpfad-Nachweis | **echter Fehler** in den Tests (für die Eigenentwicklung relevant) |
| U5 | **Git-Transport zu lokalen Bare-Repos unmöglich.** `git push/fetch/clone/ls-remote` zu einem lokalen Pfad startet `git-upload-pack`/`git-receive-pack` über `sh.exe` (MSYS2). `sh.exe` startet in der Sandbox nicht (Exit `0xC0000142`, STATUS_DLL_INIT_FAILED). Betrifft die GitHub-Tests, die einen lokalen Bare-Server benutzen. | Sonde in der Sandbox mit `GIT_TRACE=1` | Einschränkung der Testumgebung |
| U6 | (Nebenbefund) Die Codex-Sandbox **überschreibt `TMP`/`TEMP`** mit ihrem eigenen, nicht beschreibbaren AppContainer-Ordner. AIDOs Werte kommen nur über `TMPDIR` an. Python nutzt `TMPDIR` zuerst und funktioniert. Werkzeuge, die nur `TEMP/TMP` lesen (z. B. Node `os.tmpdir()`), schreiben dort ins Leere. | Umgebungsausgabe in der Sandbox | Einschränkung; dokumentiert in `SECURITY.md` |

Wahrscheinlich war der zweite der „2 Fehler“ von damals U3 oder U5, denn der damalige Lauf lag in
einem sehr tiefen Ordner. Das genaue Protokoll von damals liegt nicht mehr vor. Beide Ursachen sind
jetzt einzeln reproduziert.

## 2. Was geändert wurde (nur Tests und Test-Konfiguration)

- `tests/conftest.py`: einmalige 5-s-Probe, ob eine Loopback-Socketpair möglich ist. Wenn nicht,
  schlägt `socket.socketpair()` **sofort** mit Erklärung fehl, statt ewig zu hängen. Tests, die die
  `TestClient`-Fixture benutzen, werden automatisch als `loopback` markiert.
- Marker `loopback` (asyncio/TestClient/Server/Browser) und `git_transport` (lokales Bare-Repo) in
  `pyproject.toml`. Markiert sind ganze Module (`test_web`, `test_engine_api`,
  `test_engine_api_expansion`, `test_gui_e2e`, `test_github`) und einzelne Tests in
  `test_handoff`/`test_serve`.
- `own_sources_env()` in `tests/engine_helpers.py`: Kind-Pythons laden den Code des geprüften
  Checkouts (U4).
- `Env.tick_until()`: begrenzte Warteschleife, die mit dem letzten Ereignis fehlschlägt (U3).
- Kein Test wurde gelöscht oder übersprungen. Getrennt wird nur, **wo** ein Test läuft.

## 3. Zwei Testumgebungen – begründet und überprüfbar

| Umgebung | Befehl | Tests | Läuft |
|---|---|---|---|
| A: Sandbox (jeder Commit, durch AIDO) | `python -m pytest -q -p no:cacheprovider --basetemp=.pytest-tmp -m "not loopback and not git_transport"` | ~400 | automatisch, isoliert |
| B: Loopback-/Git-Transport-Prüfung (vor einer Übernahme in die stabile Instanz) | `python -m pytest -q -p no:cacheprovider -m "loopback or git_transport"` | ~184 | außerhalb der Sandbox, durch Sie |

Begründung: Die Sandbox muss Loopback sperren, sonst könnte agentengeschriebener Code die
unauthentifizierte API der laufenden AIDO-Instanz auf 127.0.0.1 erreichen (Aufgaben anlegen,
Einstellungen ändern). Unter Windows braucht aber jede asyncio-Schleife Loopback. Beides
gleichzeitig geht nicht.

Überprüfbarkeit:
- A + B = vollständige Suite. `pytest --co -m "…"` zeigt die Zahlen; die Summen müssen
  `pytest --co` ergeben.
- Ein neuer Loopback-Test ohne Marker hängt nicht, sondern schlägt in A sofort mit dem Hinweis auf
  den Marker fehl.
- Missbrauchsrisiko: Ein Worker könnte einen fehlschlagenden Test mit `loopback` markieren, um A
  grün zu machen. Gegenmittel: B läuft vor jeder Übernahme in die stabile Instanz. Der Reviewer
  sieht Marker-Änderungen im Diff. Neue Marker-Vergaben gehören in die Review-Checkliste
  (Abschnitt 6).

Warum B nicht automatisch läuft: B führt agentengeschriebenen Code ohne Isolation aus. Dieser Code
kann auch die Loopback-API der laufenden AIDO-Instanz erreichen. Das Risiko entspricht dem ohnehin
nötigen Schritt, die neue Version als stabile AIDO zu starten. Deshalb gehört B genau zu diesem
bewusst bestätigten Schritt, nach Tests und Review und **bei gestoppter stabiler Instanz** (jede
laufende AIDO-Instanz stoppen; ein anderer Port schützt nicht, denn lokaler Code kann jeden Port
erreichen, und die Host/Origin-Prüfung hält keine lokalen Prozesse ab). Eine automatische
Ausführung bräuchte eine stärkere Isolation (WSL2, separat entschieden) oder eine
authentifizierte API.

## 4. Getrennte stabile Instanz – empfohlene einfachste Form

Heute läuft AIDO aus `C:\Users\Darts\Projects\AIDO` (editierbare Installation, `src` direkt). Wird
derselbe Ordner als Projekt registriert, ändert „In main übernehmen“ (Fast-Forward der
Arbeitskopie) sofort die Dateien der laufenden Instanz. Statische GUI-Dateien wirken sofort,
Python-Code nach dem nächsten Neustart. Daher:

1. **Stabile Kopie als eigener Clone** (kein Worktree, damit Refs, Locks und Hooks getrennt sind):
   `git clone C:\Users\Darts\Projects\AIDO C:\Users\Darts\AIDO-stable`, dort
   `git checkout <freigegebener Commit>` (losgelöst).
2. **Eigene venv mit normaler (nicht editierbarer) Installation**:
   `py -3.13 -m venv .venv` und `.venv\Scripts\pip install .[dev]`. AIDO läuft dann aus
   `site-packages`, nicht aus einem Quellordner, der sich ändern könnte.
3. Die stabile Instanz nutzt die normalen AIDO-Daten (`%APPDATA%\AIDO`, `%LOCALAPPDATA%\AIDO`) und
   Port 8000.
4. **Entwicklungsprojekt** = `C:\Users\Darts\Projects\AIDO` (oder ein weiterer Clone), in der
   stabilen AIDO registriert. AIDO arbeitet dort wie bei jedem Projekt nur auf `aido/*`-Branches
   und in Worktrees unter `%LOCALAPPDATA%\AIDO`.
5. Testbefehle in `%APPDATA%\AIDO\config.yaml` mit dem Python der **stabilen** venv (es hat pytest
   und ruff). pytest lädt dank `pythonpath = ["src"]` und `own_sources_env()` trotzdem den Code des
   geprüften Checkouts:

   ```yaml
   sandbox_read_roots:
     - C:\Users\Darts\AppData\Local\Programs\Git
   test_commands:
     aido-pytest: [C:\Users\Darts\AIDO-stable\.venv\Scripts\python.exe, -m, pytest, -q, -p, no:cacheprovider, --basetemp=.pytest-tmp, -m, not loopback and not git_transport]
     aido-ruff: [C:\Users\Darts\AIDO-stable\.venv\Scripts\python.exe, -m, ruff, check, .]
     aido-format: [C:\Users\Darts\AIDO-stable\.venv\Scripts\python.exe, -m, ruff, format, --check, src, tests]
   ```

   Projekteinstellungen: Testbefehl `aido-pytest`, Pflichtprüfungen `aido-ruff` und
   `aido-format`, Test-Zeitlimit 30 min (gemessen: siehe Nachweis), Isolation „Sandbox“, Worker
   Claude Code, Reviewer Codex, Übernahme „Nur Integrationsbranch“, keine GitHub-Automatik.
6. **Update der stabilen Instanz** (bewusst, durch Sie): Integrationsstand prüfen, B ausführen
   (stabile AIDO dafür stoppen), dann in `AIDO-stable` `git fetch` + `git checkout <Commit>` +
   `pip install .` + Neustart. **Rückweg:** vorheriger Commit, gleiche drei Befehle.

## 5. Projektanweisungen (`CLAUDE.md`) – geprüft

Mit einem Kanarienwort in einer `CLAUDE.md` belegt (positiver Gegentest mit Standard-Einstellungen
erkennt es): **AIDOs Claude-Worker lädt die `CLAUDE.md` des Repositorys nicht** – weder mit
`--restricted` (Sandbox-Projekte) noch mit `--setting-sources user`. Die Regeln für den
menschlich gesteuerten Claude (z. B. „Commits erlaubt“) kollidieren also nicht. Der Worker hat
ohnehin kein Git und keine Shell außer dem freigegebenen Test.

Folge: Der Worker kennt AIDOs Coding- und Sicherheitsregeln aber auch nicht (kein `shell=True`,
keine API-Schlüssel, pathlib, Tests im Mock-Modus …). Bis es dafür eine Funktion gibt (siehe
Abschnitt 7, Entscheidung E3), sollten diese Regeln in Aufgabenbeschreibung und
Akzeptanzkriterien stehen.

## 6. Review-Mechanismus für die Eigenentwicklung

- Codex als Reviewer arbeitet in Sandbox-Projekten ohne Dateizugriff und bekommt die geänderten
  Dateien in den Prompt: **höchstens 60 000 Zeichen je Datei, 120 000 insgesamt**
  (`scheduler._changed_file_contents`). `engine/scheduler.py` (92 KB) und `storage/engine.py`
  (68 KB) sind damit **immer gekürzt**; das Ende sieht der Reviewer nur im Diff. Das ist die
  wichtigste verbleibende Lücke.
  Optionen: (a) die beiden Dateien in Module unter 60 KB teilen (beste Lösung, erste sinnvolle
  Aufgabe für AIDO selbst, aber nur mit B vor der Übernahme); (b) Grenzen anheben (mehr
  Kontingent je Review); (c) Claude als Reviewer (liest selbst, aber gleicher Anbieter wie der
  Worker).
- Review-Checkliste für AIDO-Aufgaben (in die Akzeptanzkriterien aufnehmen): keine neuen
  `loopback`/`git_transport`-Marker ohne Begründung; keine Lockerung von Sandbox-Profil,
  Loopback-Wächter, API-Schlüssel-Sperre oder Host/Origin-Prüfung; Tests im Mock-Modus.

## 7. Was konkret noch geschehen muss (Reihenfolge)

1. **Diesen Branch prüfen und übernehmen** (Ihre Entscheidung; enthält die Test-Trennung).
2. **Stabile Instanz einrichten** (Abschnitt 4, Schritte 1–3; ca. 10 min, ohne Administratorrechte).
3. **`config.yaml` ergänzen** (Abschnitt 4, Schritt 5) und das Entwicklungsprojekt in der stabilen
   AIDO registrieren; Einstellungen wie angegeben.
4. **Erste kleine, risikoarme Aufgabe** (z. B. Text- oder Doku-Änderung) als Probelauf, danach B
   ausführen.
5. Entscheidungen:
   - **E1:** Dateigröße für den Codex-Reviewer – Teilung von `scheduler.py`/`storage/engine.py`
     (empfohlen) oder Grenzen anheben. *Nachtrag 29.10.2026:* Die Prompt-Grenzen sind seit
     Phase 5 durch `engine/review_context.py` ersetzt (Ausschnitte über 40 KB); beide Module
     wurden auf `refactor/quality-phase1-20261029` unter 40 KB je Datei aufgeteilt
     (`docs/QUALITY_PHASE_2026-10-29.md`).
   - **E2:** B weiterhin manuell (empfohlen, bis WSL2 oder eine authentifizierte API vorhanden ist).
   - **E3:** Ob AIDO ein Feld „Projektregeln für Agenten“ bekommen soll (von Ihnen gepflegt, in
     AIDOs Einstellungen statt im Repository; landet in Worker- und Reviewer-Prompt).

## Nachweis (26.10.2026)

Sandbox-Läufe: mit AIDOs `SandboxedTestRunner` (gleiches Profil, gleiche Umgebung, Git als
zusätzliche Lesewurzel). Ausnahmen sind in der Spalte „Ort“ gekennzeichnet: die Läufe „ohne
Sandbox gleich“, „Umgebung B auf dem Host“ und „Ganze Suite auf dem Host“ liefen **außerhalb** der
Sandbox. Überall: Python der AIDO-venv, Windows 11 26200, Codex CLI 0.164.0, `LongPathsEnabled`
nicht gesetzt.

| Lauf | Stand | Ort | Befehl / Auswahl | Ergebnis |
|---|---|---|---|---|
| `socket.socketpair()` | – | `C:\sbx\mini` | `python -c …` | nach 600 s noch blockiert (Zeitlimit) |
| 1 `TestClient`-Test | `133b1cc` | `C:\sbx\aido` | `test_web.py::test_dashboard_is_served_with_security_headers` | hängt; Stack siehe U1 |
| Teil 1 (200 Tests vor `test_engine_api`) | `133b1cc` | `C:\sbx\aido` | 8 Dateien | 199 passed, 1 failed (U4) in 200 s |
| Teil 2 (übrige Nicht-API-Dateien) | Arbeitsstand | `C:\sbx\aido` | 6 Dateien | 138 passed, 27 skipped (POSIX/Symlink) in 156 s |
| API/Server-Dateien mit Wächter | Arbeitsstand | `C:\sbx\aido` | 8 Dateien | kein Hängen mehr: 131 s; alle Fehler = Loopback-Hinweis bzw. Git-Transport (U5) |
| Einzeltest in Tiefe 72 | Arbeitsstand | `C:\sbx\deep\…` (Sandbox und ohne Sandbox) | `test_duplicate_ticks…` | hängt (U3), ohne Sandbox gleich |
| **Umgebung A, echte Checkout-Tiefe (80 Zeichen)** | `211e8c9` | `%LOCALAPPDATA%\AIDOprob\checkouts\<32>` | Befehl aus Abschnitt 3 | **372 passed, 28 skipped, 184 deselected, 0 failed in 6:04 min** |
| Umgebung B auf dem Host | `211e8c9`, `1e5f334` | Hauptordner, **ohne Sandbox** | `-m "loopback or git_transport"` | 5 von 6 Läufen grün (184 bzw. 185 passed); 1 Lauf mit 1 Fehler (Test nicht ermittelt, danach nicht wieder aufgetreten – offen) |
| Ganze Suite auf dem Host | `1e5f334` | Hauptordner, **ohne Sandbox** | `pytest` | 557 passed, 28 skipped in 6:03 min |

Die 28 übersprungenen Tests sind in beiden Umgebungen dieselben (POSIX-Rechte, Symlinks ohne
Entwicklermodus).
