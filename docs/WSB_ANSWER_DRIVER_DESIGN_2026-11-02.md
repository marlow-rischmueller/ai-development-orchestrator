# Ausführungstreiber für gespeicherte Worker-Antworten in Windows Sandbox

Stand **03.11.2026** (ersetzt den Planungsstand vom 02.11.2026; korrigiert nach dem externen
Review WSB10-EXT, Befunde WSB13-1…6). **Implementiert, nur offline mit Fakes und synthetischen
Antworten getestet. Nie mit echten Worker-Antworten und nie mit echter Sandbox ausgeführt.**
Die Ausführung echter Antworten braucht (1) ein unabhängiges Review dieses Treibers, (2) eine
bestandene Windows-Gegenprobe der WSB13-Korrekturen und (3) die ausdrückliche Nutzerfreigabe.

Code: `benchmarks/ollama/aidobench/wsbdriver.py` (CLI `aidobench answers plan|run`), Kern
`src/aido/sandbox/wsb.py`. Tests: `tests/test_wsb_answer_driver.py`, `tests/test_wsb13.py`.

## 1. Ziel und Abgrenzung

- Eine gespeicherte Worker-Antwort (Benchmark `benchmarks/ollama`, zunächst die 24 Antworten
  = 12 Modelle × `W-E1-slugify`/`W-E2-duration-bug`, später `worker-v2`) wird gegen die
  sichtbaren und verdeckten Tests ihrer Aufgabe ausgeführt – je pytest-Aufruf eine frische
  Sandbox.
- Bewertung bleibt `scoring.score_worker` (unverändert); der Treiber ersetzt nur das
  Test-Backend (`WsbTestRunner` statt des Codex-Sandbox-Runners, der unter Windows nicht
  startet).
- Nicht im Umfang: Modellaufrufe, Parallelbetrieb, GUI, Scheduler, automatische Übernahme von
  Code, beliebige Projektstrukturen.

## 2. Ablauf je Antwort

1. **Manifest** (`schema: 1`, streng): je Antwort genau `entry`, `campaign`, `task_id`,
   `model`, `model_digest` (leer = unbekannt, nie erfunden), `answer_file` (ein einfacher
   Name, `.md`/`.json`), `answer_sha256`; optional `approval {by,date,scope}` und
   `expected_hidden_total {task: n}`. Doppelte Einträge oder doppelte
   Kampagne/Aufgabe/Modell-Paare werden abgelehnt; nur Worker-Aufgaben.
2. **Import nur als Text (WSB13-4):** Antwortordner auf lokalem festem Laufwerk, Kette vor
   jeder Auflösung von der Wurzel abwärts geprüft, Datei als sie selbst geöffnet, **genau ein
   Name** (kein Hardlink), ≤ 512 KB, SHA-256 **der gelesenen Bytes** = Ledger-Hash, UTF-8.
   Keine Verzeichnisstruktur der Antwort wird übernommen.
3. **Arbeitsbereiche auf dem Host:** `score_worker` kopiert das Aufgaben-Fixture (Repository,
   vertrauenswürdig) und schreibt die JSON-Edits der Antwort als **neue Textdateien**
   (Pfadregeln, keine Linkauflösung). Auf dem Host wird nichts ausgeführt.
4. **Staging:** `stage_run` kopiert den Arbeitsbereich (keine Links, keine Hardlinks, Limits)
   in `runs\<lauf-id>\in\project`; Lauf-Id = `a<zeit>-<zufall>-<nr>-<n>`, nie wiederverwendet.
   pytest-Argumente: die von `score_worker` ohne Interpreter-Präfix und ohne Host-`--basetemp`.
5. **Lauf:** `run_staged` – ein Start, Überwachung über den Prüf-Thread (WSB13-2), Frist vor
   Fertig-Markierung, Stopp und Client-Ende getrennt geprüft (WSB13-3).
6. **Nur ein „settled“ Lauf zählt:** VM verifiziert gestoppt **und** Host-Client beendet
   **und** kein hängender Prüfaufruf (`wsb_pilot.settled`). Danach Eingabe- und
   Werkzeug-Digest erneut. Jede Abweichung → `DriverHalt`, die Serie endet.
7. **Ergebnisübernahme:** nur über `OutputWatch.read_result` nach bestandenem `final_audit`
   desselben, vor dem Start gehaltenen Ordner-Handles (WSB13-1); einen pfadbasierten Leser
   gibt es nicht mehr. Ungültiges Gastergebnis = Infrastrukturausgang (`error`), nie ein
   Testergebnis der Antwort, und kein Halt (Lauf war sauber beendet).

## 3. Vier getrennte Zustände (WSB13-6)

| Zustand | Feld | Bedeutung |
|---|---|---|
| Metadatenzugriffe während des Laufs | – | Einträge nur relativ zum gehaltenen Handle, als sie selbst, nur `FILE_READ_ATTRIBUTES\|SYNCHRONIZE`, auf dem Prüf-Thread, je Aufruf ≤ `inspect_timeout` |
| Inhaltszugriffe nach verifiziertem Stopp | – | `final_audit`, dann `read_result`; beide zeitbegrenzt |
| VM-Stopp | `stopped` | 20 s leere `wsb list`-Antworten |
| Host-Client-Beendigung | `client_ended` | `wsb exec`-Client bestätigt beendet |
| vollständiges Aufräumen | `cleanup_complete` | beide oben; sonst `stop_failed` – auch bei Strg+C |
| hängender Prüfaufruf | `io_stalled` | nichts gelesen, Serie endet |
| Ergebnisintegrität | `trust`, `provisional` | immer `guest_reported` / `True` (s. §4) |

## 4. Ergebnisintegrität (`forged-valid`)

Antwortcode und verdeckte Tests laufen im selben Gastprozess; Antwortcode kann pytest
manipulieren und ein gültiges `passed` samt plausibler Zählung ausgeben. Daher:

- Jedes Ergebnis trägt `trust: "guest_reported"`, `provisional: true`, **`accepted: false`**.
  Kein Code wird aufgrund eines Gast-`passed` übernommen.
- Plausibilität: Anzahl gesammelter verdeckter Tests = Referenzlauf (`expected_hidden_total`),
  sonst `valid: false`. Das fängt Sammelfehler, **keine** gezielte Fälschung.
- Verdeckter Lauf ohne `conftest` und in eigenem, frischem Arbeitsbereich und eigener Sandbox
  (Test-Edits der Antwort werden dort verworfen).
- Manipulationssicher wird die Bewertung erst mit getrennter Testausführung (z. B. Runner als
  SYSTEM, Tests als eingeschränkter Gastbenutzer, Ergebnis nur vom Runner geschrieben, oder
  verdeckte Tests außerhalb des Prozesses der Antwort). **Nicht umgesetzt**; bis dahin sind
  alle Werte vorläufig und durch die unabhängige Prüfung (Claude/Codex) zu ergänzen.

## 5. Unterbrechungen, Halt und Wiederaufnahme

- Journal (`--journal`, außerhalb der Pilot-Wurzel): nur anhängend, eine Zeile je Ereignis
  (`series_start`, `answer_start`, `sandbox_start`, `sandbox_end` mit vollständigem
  `SandboxRun`, `integrity`, `answer_done`, `halt`, `interrupted`).
- Strg+C: Lauf wird nach `run_staged`-Regeln gestoppt, `sandbox_end` mit dem Endzustand und
  `interrupted` werden geschrieben, die Unterbrechung wird weitergereicht.
- Nach einem `halt` startet nichts, bis ein Mensch das Journal geprüft und `--acknowledge-halt`
  gesetzt hat. Erledigte Antworten (`answer_done`, gleicher Schlüssel Eintrag+Hash) werden nie
  erneut ausgeführt.

## 6. Vorbedingungen (`preflight`, vor jedem Serienstart)

Pilot-Wurzel besteht `check_pilot_root` (nie das Repository), Werkzeug-Digest = Manifest,
`wsb.exe` vorhanden, keine Sandbox läuft, ≥ 6 GB freier RAM, ≥ 20 GB frei auf dem
Systemlaufwerk. Ausführung nur mit `approval` im Manifest **und** `--execute`; `plan` startet
nie etwas.

## 7. Protokoll je Lauf

Aufgabe, Modell, Modelldigest (oder leer), Kampagne, Ledger-Eintrag, Antwort-Hash,
`code_digest` (Treiber-, Sandbox- und Bewertungsquellen), `git_head`, Werkzeug-Digest,
Konfigurations-Hash, Eingabe-Digest, pytest-Argumente, Lauf-Ordner, `SandboxRun` (Status,
`stop_checks`, `client_ended`, `cleanup_complete`, `io_stalled`, Ereignisse), Ergebnis mit
`trust`/`provisional`/`accepted`/`plausible`/`valid`.

## 8. Offene Grenzen

1. **WSB13-2 nicht vollständig geschlossen:** ein blockierter nativer Aufruf wird verlassen,
   nicht abgebrochen; ob Blockaden real auftreten und nach dem VM-Stopp enden, ist nicht live
   gemessen (Gegenprobe vorbereitet: `docs/evidence/wsb-pilot-20261030/wsb13/`).
2. Ergebnis fälschbar (§4).
3. Zwei Sandbox-Starts je Antwort (sichtbar, verdeckt) – für 24 Antworten ca. 48 Starts.
4. Die Antworten liegen bisher auf der Netzfreigabe; der Treiber liest nur lokal. Der Export
   der 24 Antworten in einen lokalen Importordner samt Manifest ist ein eigener, vom Nutzer
   freizugebender Schritt (keine Netzfreigabe aus dem Treiber).
