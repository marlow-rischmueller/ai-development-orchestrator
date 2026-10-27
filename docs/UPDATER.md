# AIDO aktualisieren – stabile Installation und Update per Knopfdruck

Stand: 27.10.2026 (prozessübergreifende Sicherheitskorrektur). Code: `src/aido/updater/`, GUI: „System & Hilfe → Aktualisierung“.

## Kurzanleitung

1. **Einmal einrichten** (ohne Administratorrechte, ca. 2–5 Minuten):

   ```powershell
   C:\Users\Darts\Projects\AIDO\.venv\Scripts\aido.exe install-stable --source https://github.com/marlow-rischmueller/ai-development-orchestrator.git
   ```

   Ohne `--tag` wird die neueste *freigegebene* Version installiert. Solange es noch keine gibt,
   kann mit `--ref <Branch oder Commit>` ausdrücklich ein unveröffentlichter Entwicklungsstand
   installiert werden (wird als „Entwicklungsstand“ gekennzeichnet). Optional `--root <Ordner>`;
   Standard ist `%LOCALAPPDATA%\Programs\AIDO`.
2. **Starten** mit `AIDO starten.cmd` im Installationsordner (Verknüpfung auf den Desktop ziehen).
   AIDO läuft dann wie gewohnt auf http://127.0.0.1:8000.
3. **Aktualisieren:** „System & Hilfe → Aktualisierung → Nach Updates suchen“. Ist eine neuere
   freigegebene Version da, zeigt AIDO Version, Hinweise und Änderungen. „Auf x.y.z aktualisieren“
   → bestätigen. AIDO bereitet alles vor, startet neu und lädt die Seite selbst neu.
4. **Zurück:** „Zurück zu vX“ startet die vorherige Version wieder.

Sie müssen dafür keine Git-, Python- oder Installationsbefehle eingeben.

## Was beim Klick passiert

| Schritt | Wer | Was |
|---|---|---|
| Prüfen | Server | `git fetch` der festgelegten Quelle in einen eigenen Spiegel (`<root>\source.git`), Freigaberegeln prüfen (s. u.) |
| Vorbereiten | Server, laufende Version läuft weiter | `versions\<tag>\src` = genau der Release-Commit, eigene venv, normale Installation (`pip install`, Abhängigkeiten laut `pyproject.toml` von PyPI), Selbsttest (`aido --version`, Schema-Version) |
| Umschalten anfordern | Server | `install.json` bekommt `pending`, Server beendet sich mit Exit-Code 75 |
| Sichern | Launcher | SQLite-Sicherung der Datenbank und Kopie von `config.yaml` nach `<Datenordner>\update-backups\<Zeit>` – erst nach dem Ende des alten Servers, geschlossener Datenbarriere und exklusiver OS-Sperre |
| Starten und prüfen | Launcher | neue Version starten, bis zu 120 s auf `/api/health` mit genau der neuen Versionsnummer warten |
| Wiederherstellen (nur bei Fehler) | Launcher | neue Version stoppen, Datenbank aus der Sicherung zurück, vorherige Version starten; Ergebnis „zurückgerollt“ mit Grund |

Fortschritt und Ergebnis stehen in `<root>\update-state.json` und in der GUI-Karte.

## Welche Versionen angeboten werden (Vertrauensregeln)

Ein Tag wird nur angeboten, wenn **alle** Regeln erfüllt sind:

- Name `v<Major>.<Minor>.<Patch>` und **annotiertes** Tag,
- der Commit liegt im **Freigabe-Branch** der Quelle (Standard `main`) – nur was Sie dort
  übernommen haben, gilt als freigegeben,
- die Tag-Nachricht enthält den **Release-Gate-Nachweis** `AIDO-Release-Gates: passed
  commit=<genau dieser Commit> …`, den `aido release-gates --tag` erzeugt,
- die Versionsnummer in `src/aido/__init__.py` stimmt mit dem Tag überein,
- optional (`update_require_signature: true` in `config.yaml`): `git verify-tag` bestätigt die
  Signatur mit Ihren Schlüsseln,
- die Version ist neuer als die installierte.

Abgelehnte Tags zeigt die GUI mit Grund an. Die Quelle (`update_source`, `update_branch`) kann
nur in `config.yaml` geändert werden, nicht über die Oberfläche; erlaubt sind https-Adressen und
lokale Pfade (keine `ext::`-/ssh-Helfer).

**Grenze:** Ohne Signaturpflicht vertraut AIDO darauf, dass nur Sie Tags in die Quelle schreiben
und `main` ändern können (GitHub-Rechte). Der Gate-Nachweis belegt den Prozess, ist aber keine
Kryptografie. Mit Signaturpflicht ist auch das abgesichert.

## Release-Gates (Freigabe einer neuen stabilen Version)

```powershell
# im sauberen Checkout des freizugebenden Commits, alle AIDO-Instanzen gestoppt
aido release-gates --tag --notes "Was ist neu"
git push origin v0.2.0        # Ihre Entscheidung, nach dem Merge nach main
```

Pflicht-Gates: Testumgebung A (sandbox-geeignet), Testumgebung B (Loopback/Git-Transport, führt
Code ohne Isolation aus – deshalb müssen alle AIDO-Instanzen gestoppt sein; Port 8000 wird
geprüft), `ruff check .`, `ruff format --check src tests`. Schlägt eines fehl, entsteht kein Tag.
Ohne erfüllte Gates bietet der Updater nichts an.

## Datenschutz und Wiederherstellung

- Projekte, Aufgaben, Einstellungen und die Datenbank liegen weiter in `%APPDATA%\AIDO` und
  `%LOCALAPPDATA%\AIDO`; der Installationsordner enthält nur Programmversionen. Zugangsdaten
  (Claude-/Codex-/gh-Logins) gehören den CLIs und werden nicht berührt.
- Vor jedem Umschalten entsteht eine Sicherung. Eine neue Version darf die Datenbank migrieren;
  schlägt ihr Start fehl, wird genau diese Sicherung zurückgespielt.
- Updates sind gesperrt, solange ein Run arbeitet oder ein Plan erstellt wird (erst pausieren
  oder beenden) – laufende Entwicklungsaufträge werden nicht unbemerkt unterbrochen.
- **Manuelles Zurück** nach einem gelungenen Update: Kennt die alte Version das Datenbankformat
  (gleiche Schema-Version), bleibt die Datenbank unverändert. Ist das Format neuer, sagt die GUI
  das vorher und setzt die Daten nur nach ausdrücklicher Bestätigung auf die Sicherung vor dem
  Update zurück (Änderungen seitdem gehen dann verloren).
- Nach fehlgeschlagener *Vorbereitung* arbeitet die laufende Version weiter, sobald die
  Wechselabsicht verlässlich zurückgenommen und die gemeinsame Datenbarriere geöffnet wurde.

## Trennung von der Entwicklung

Eine AIDO, die aus einem Entwicklungsordner läuft (`aido serve` in der Entwicklungs-venv),
zeigt keinen Update-Knopf. Die stabile Installation hat eigene Quellkopien und venvs je Version;
ein Worker, der im registrierten Entwicklungsrepository arbeitet, kann sie nicht verändern.

## Bewertete Alternativen

| Ansatz | Bewertung |
|---|---|
| `pip install --upgrade git+…` in die laufende venv | unter Windows gesperrte Dateien, kein sauberer Rückweg, halbe Installation bei Abbruch |
| `git pull` im Programmordner | gleiche Probleme, plus Verwechslung mit der Entwicklung |
| Installer/MSI, Auto-Update-Frameworks | Zusatzkomponenten, Signatur-Infrastruktur, Adminrechte |
| **Versionen nebeneinander + kleiner Launcher (gewählt)** | alte Version bleibt vollständig erhalten, Umschalten erst nach fertiger Vorbereitung, Wiederherstellung = vorherige Version + Datensicherung, nur Standardbibliothek im Launcher |

## Getestet

Siehe `docs/evidence/phase5/README.md`: echter Ablauf über die GUI mit zwei freigegebenen
Testversionen aus einem lokalen Git-Repository, einer defekten dritten Version (automatische
Rückkehr) und einem manuellen Zurück; Unit-Tests in `tests/test_updater.py`.

## Grenzen (ehrlich)

- Ein Server der Installation hält während seiner ganzen Laufzeit eine exklusive Sperre
  (`<root>\server.lock`). Wurde der Launcher mitten im Umschalten beendet, zieht der nächste Start
  zuerst die Startfreigabe aller bisher gestarteten Server zurück (Eintrag `launch` in
  `install.json`) und stellt die Sicherung erst wieder her, wenn die Sperre frei ist und auf dem
  Port niemand antwortet (sonst fordert er Sie auf, das alte AIDO-Fenster zu schließen). Ein
  überlebender Server, der die Sperre erst später nimmt, sieht die zurückgezogene Freigabe und
  beendet sich, bevor er Port oder Datenbank berührt – auch nach beliebig langer Verzögerung.
  Voraussetzung auf beiden Seiten: der Server wurde von einem Launcher ab diesem Stand *mit*
  Token gestartet (das ist bei jedem Versionswechsel der Fall) und die Zielversion kennt die
  Prüfung. Server ohne Token (Start durch einen älteren Launcher, oder ein normaler Start, bei
  dem `install.json` nicht schreibbar war) und ältere Zielversionen prüfen nichts; für sie bleibt
  nur die Wartezeit (10 s + bis zu 15 s).
- Pro Installation läuft nur ein Launcher (`<root>\launcher.lock`); ein zweiter Start meldet
  „AIDO läuft bereits“ und schreibt nichts. Ein durch ein Update erneuerter Launcher übernimmt
  die Sperre von seinem Vorgänger. Launcher vor diesem Stand kennen die Sperre nicht, bis AIDO
  einmal neu gestartet wurde.
- Die Adresse für die Gesundheitsprüfung nach einem Zurück mit Datenrücksetzung bestimmt die
  Zielversion selbst (`aido.config.load_config()` auf der gesicherten `config.yaml` plus
  `AIDO_HOST`/`AIDO_PORT`), also mit genau der YAML-Auslegung ihres Servers. Gelingt das nicht
  (zwei Versuche à höchstens 120 s), wird nichts umgeschaltet und nichts zurückgesetzt; die
  laufende Version startet wieder und die GUI meldet den Grund.
- Die neue Version nimmt nach dem Start nichts an – keine Run-Schritte, Starts oder Pläne und
  keine schreibende Anfrage der Oberfläche (Aufgaben, Regeln, Planübernahme …; Antwort 409) –,
  bis der Launcher den Wechsel in `install.json` bestätigt hat (meist wenige Sekunden); wurde
  stattdessen zurückgekehrt oder ist die Datei unlesbar, bleibt diese Sperre bestehen. Dasselbe
  gilt, wenn ein abgebrochener Wechsel nicht zurückgenommen werden konnte (Hinweis „bitte AIDO
  neu starten“). Die gemeinsame Datenbarriere schützt jetzt auch separate Scheduler und
  bereits eingelassene Schreibanfragen. Neue Schreibanfragen sind bereits während der
  Vorbereitung gesperrt; laufende verhindern die Reservierung. Nachweise: `evidence/phase5/coordination/README.md`.
- Volle Datenträger und gesperrte Dateien: `update-state.json` ist nur Anzeige – fehlt oder
  veraltet sie, läuft alles weiter. `install.json` muss lesbar sein: Bleibt sie unlesbar, startet
  der Launcher **keinen** Server (Exit-Code 3). Eine offene Wechselabsicht oder eine nicht
  lösbare gemeinsame Datenbarriere verhindert ebenfalls den Start, auch bei einfachen Updates.
  Ohne offene Wechselabsicht und bei offener Barriere bleibt ein gewöhnlicher Start möglich,
  wenn lediglich das Starttoken nicht gespeichert werden kann.
  Nach dem Freimachen von Platz bzw. dem Schließen des sperrenden Programms AIDO
  einfach erneut starten.
- Ein neuer Launcher aus einem Update übernimmt beim nächsten Neustart (er führt den Wechsel dann
  selbst aus). Der allererste Wechsel durch einen Launcher ohne Sicherungsverzeichnis (vor dieser
  Version) legt keine Sicherungsdaten an – ein späterer Rückweg über eine Schema-Grenze wird dann
  abgelehnt statt riskiert.
- Ohne `update_require_signature` gilt das Vertrauensmodell „nur Sie können Tags und `main` der
  Quelle schreiben“.

## Gemeinsame Datenbarriere und Einführung

`update-coordination.lock` und `update-coordination.json` liegen im Datenordner außerhalb
aller DB-Sicherungen. Vollständige HTTP-Schreibanfragen, Scheduler-Schritte und Planerarbeit
halten gemeinsame Betriebssystem-Sperren; Wartungsübergänge, Migration, Snapshot und Restore
brauchen die exklusive Sperre. Eine laufende Operation führt beim Updateversuch zu 409 statt
unbegrenztem Warten. Auch CLI-Prozesse ohne Launcher-Umgebung erkennen die dauerhafte Sperre.

Ein Prozessabbruch gibt nur die OS-Sperre frei. Der Launcher löst die dauerhafte Sperre erst,
wenn keine Wechsel-/Wiederherstellungsabsicht mehr offen ist. Alte Prozesse werden nach dem
Wechsel anhand einer Generation abgewiesen; separate Scheduler müssen neu gestartet werden.
Unlesbare Zustände bleiben geschlossen. Koordinationsdateien niemals manuell löschen.

Verwaiste Planungen werden beim Web-/CLI-Start unter exklusiver Datensperre bereinigt,
auch bei deaktiviertem eingebettetem Scheduler. Eine noch lebende Operation kann einen
weiteren Prozessstart deshalb vorübergehend verhindern; nach ihrem Ende erneut starten.
Die Recovery wartet höchstens zwei Sekunden. Ein unbestätigter Zielserver verändert dabei
keine Pläne. Der spätere Scheduler-Lease-Erwerb unterbricht keine HTTP-Planer.

Für die erste Einführung müssen alle alten AIDO-Prozesse beendet und Code sowie Launcher
gemeinsam aktualisiert werden. Alte laufende Programme kennen dieses Protokoll nicht. Updates
und Rückkehr zu Zielversionen ohne `coordination_protocol = 1` werden verweigert. Die vorhandene
stabile Benutzerinstallation wurde im Rahmen der Codekorrektur nicht verändert.

Bewertung der Alternativen, genaue Testarten und Einschränkungen:
[`coordination/README.md`](evidence/phase5/coordination/README.md).
