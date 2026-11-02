# Entwurf: Ausführungstreiber für die 24 gespeicherten Worker-Antworten in Windows Sandbox

Stand 02.11.2026. **Nur Planung und Dokumentation – keine Implementierung, keine Ausführung.**
Vor einer Umsetzung: eigene Nutzerfreigabe; vor der ersten Ausführung: eigenes unabhängiges
Review des Treibers und ausdrückliche Freigabe der Ausführung. Grundlage ist der WSB-Pilot
(`src/aido/sandbox/wsb.py`, `wsb_pilot.py`, `wsb_guest.py`) im Stand nach WSB10.

## 1. Ziel und Abgrenzung

- Jede der 24 gespeicherten Worker-Antworten (Benchmark `benchmarks/ollama`, Aufgaben z. B.
  `P-E1-csv-export` … `R-H1-race-and-swallow`) wird **einzeln** gegen die zur Aufgabe
  gehörenden Tests ausgeführt; Ergebnis je Antwort: `passed`/`failed`/`timeout`/`error` oder
  ein Infrastrukturstatus (`output_violation`, `invalid_result`, `stop_failed`, `refused` …).
- Nicht im Umfang: neue Modellaufrufe (Ollama/Claude/Codex), Bewertung/Ranking der Modelle,
  Änderungen an AIDOs Laufzeit-Testauswahl, Parallelbetrieb, Netzwerkzugriff im Gast.
- Der Treiber ist ein eigenständiges Werkzeug (z. B. `aido.sandbox.wsb_answers`), nicht in
  den AIDO-Server eingebunden.

## 2. Ablauf je Antwort (eine frische Sandbox pro Antwort)

1. **Vorbedingungen (Host, ohne Start):** `wsb.exe` vorhanden, keine Sandbox läuft
   (`wsb list` leer, keine Sandbox-Prozesse), Werkzeugordner-Digest = Manifest,
   Pilot-Wurzel besteht `check_pilot_root` (lokales festes Laufwerk, keine Links, keine
   Überschneidung mit Profil/AppData/Repository/Benchmarkdaten), Konfiguration rendert und
   besteht `audit_config` (4096 MB, Netzwerk/vGPU/Audio/Video/Drucker/Zwischenablage aus,
   genau drei Freigaben).
2. **Unveränderliche Eingabekopie:** Antwortdatei(en) und Aufgabentests werden aus dem
   Benchmarkspeicher **gelesen** (nie eingebunden) und mit `copy_tree_safe` in
   `runs\<run-id>\in\project` kopiert (nur reguläre Dateien, Bytebudget, keine Links). Vor
   dem Kopieren: SHA-256 der Quelldateien gegen den im Speicher hinterlegten Hash; nach dem
   Kopieren: `tree_digest` der Eingabe (für die Integritätsprüfung nach dem Lauf).
3. **Zuordnung:** `run-id` = `<stamp>-<aufgabe>-<modell-kurz>-<antwort-hash[:12]>` (nur
   `[a-z0-9-]`); `job.json` enthält Aufgaben-Id, Modell-Id, Antwort-Hash, Test-Hash und die
   feste Pytest-Argumentliste. Der Host führt dieselbe Zuordnung in seinem eigenen Protokoll
   (`answers-run.jsonl`), unabhängig von allem, was der Gast schreibt.
4. **Start und Überwachung:** unverändert `run_staged` – genau ein Start, `wsb exec` als
   SYSTEM mit festem Befehl, Host-Zeitlimit, Ausgabeüberwachung über `OutputWatch`
   (nichts geöffnet oder verfolgt), Abbruch/Strg+C mit verifiziertem Stopp, `on_result`
   liefert den Stoppnachweis auch beim Abbruch.
5. **Verifizierter Stopp vor jeder Verarbeitung:** ohne `stopped=True` und verifizierten
   letzten `stop_checks`-Eintrag (20-s-Ruhefenster) wird **nichts** gelesen, kein Digest
   gebildet und der gesamte Treiber hält an (`stop_failed`, keine weitere Antwort).
6. **Ergebnisübernahme:** `final_audit` (Ordneridentität, keine Links/Hardlinks/ADS/
   ungewöhnlichen Namen, Größenlimit) → `read_guest_result` (≤ 256 KB, strenges Schema,
   Lauf-Id) → Integritätsprüfung von Eingabe, Werkzeugen und Quelle → Eintrag im
   Hostprotokoll. Ergebnisordner bleibt als Rohnachweis erhalten (nie automatisch gelöscht).
7. **Nächste Antwort** erst nach einem unabhängigen Ruhefenster (`wsb list` 20 s leer).

## 3. Schutz vor gefälschten Testergebnissen

Der Testcode der Antwort läuft mit denselben Rechten wie der Gast-Runner und kann
`result.json` mit korrekter Lauf-Id fälschen (bekannte Grenze `forged-valid`). Maßnahmen:

- **Host-seitige Gegenprüfung statt Vertrauen:** Neben dem Gastergebnis erzeugt der Gast
  keine weitere Wahrheit; daher zählt ein `passed` nur als „vom Gast gemeldet“. Für eine
  belastbare Aussage zwei Stufen:
  1. *Trennung von Testcode und Antwortcode:* Die Aufgabentests liegen getrennt in
     `in\tests` (schreibgeschützt eingebunden, Hash geprüft); der Runner kopiert sie erst
     nach der Antwort in das Arbeitsverzeichnis und ruft Pytest mit `--rootdir` und festem
     `-p no:cacheprovider`, `-o addopts=`, ohne `conftest.py` aus der Antwort (vorher
     entfernt/abgelehnt) auf. Das verhindert nur einfache Fälschungen.
  2. *Zweiter, unabhängiger Lauf mit Kanarienwert:* Der Host erzeugt pro Lauf ein Geheimnis,
     das nur der Runner-Prozess (nicht der Testprozess) per Umgebung erhält und das nur in
     einer Prüfsumme über die JUnit-XML von Pytest erscheint. Ein Testprozess, der den
     Runner-Prozess auslesen kann (gleiche Rechte), kann auch das fälschen – deshalb bleibt
     das Ergebnis als „gastberichtet“ markiert, bis eine stärkere Trennung vorliegt (Runner
     als SYSTEM, Tests als eingeschränkter lokaler Benutzer im Gast, Ergebnis nur vom
     SYSTEM-Prozess geschrieben). **Empfehlung:** diese Benutzertrennung im Gast als
     Voraussetzung für die Nutzung der Ergebnisse als Bewertung; bis dahin Ergebnisse nur
     als vorläufig ausweisen.
- Plausibilitätsprüfungen auf dem Host: Anzahl gesammelter/ausgeführter Tests gegen die
  bekannte Testanzahl der Aufgabe; Laufzeit > 0; Status ↔ Exitcode konsistent; jede
  Abweichung = `invalid_result`.

## 4. Werkzeuge, Grenzen, Ressourcen

- Nur der geprüfte Offline-Werkzeugordner (Python + Pytest-Abhängigkeiten aus dem Manifest);
  keine zusätzlichen Pakete aus Antworten (`requirements.txt` der Antwort wird ignoriert und
  protokolliert). Fehlende Abhängigkeit = `failed`/`error`, nie Nachinstallation.
- Zeit: Pytest-Zeitlimit je Aufgabe (Vorschlag 300 s), Host-Zeitlimit = Pytest + 240 s.
- Ausgabe: ≤ 20 Dateien, ≤ 16 MB (alle Datenströme), Ergebnis ≤ 256 KB, Ausgabeende 8 KB.
- Speicher fest 4096 MB; freier Host-RAM wird protokolliert, Start nur bei ≥ 6 GB frei.
- Gastplatte: Wachstum der VHDX ist nicht begrenzt (bekannte Grenze) – freier Platz auf dem
  Systemlaufwerk vor jedem Lauf ≥ 20 GB, sonst kein Start.
- Netzwerk aus; `pass-probes` einmal vor der Serie als Grenznachweis (Adapter-Ausnahme
  unverändert, vGPU aus).

## 5. Unterbrechungen und Fehler

- Strg+C / Abbruch: aktueller Lauf wird nach `run_staged`-Regeln gestoppt und verifiziert;
  der Treiber schreibt den Zustand (`answers-run.jsonl`: erledigt/offen) atomar und hält an.
  Fortsetzung nur manuell, beginnend mit der ersten offenen Antwort, neuer Lauf-Id und
  frischer Sandbox; kein automatischer Wiederholungsversuch.
- `stop_failed`, unbekannter Sandbox-Zustand, Integritätsabweichung, Werkzeug-Digest
  geändert, Sicherheitsverstoß (`output_violation` durch Links/ADS) → Serie hält sofort an,
  Belege bleiben unverändert, keine weiteren Starts.
- Infrastrukturfehler zählen nie als Testergebnis der Antwort.

## 6. Datenschutz und Isolation

- Kein Zugriff auf DevShare (`192.168.178.41`, Laufwerk `Z:`) oder andere Netzwerkfreigaben;
  die Pilot-Wurzel bleibt `%LOCALAPPDATA%\AIDO-WSB-Pilot`; geschützte Ordner unverändert.
- Benchmarkspeicher wird nur gelesen; Antworten/Modellausgaben gehen nicht in Git.
- Hostprotokoll enthält nur Ids, Hashes, Status und begrenzte Ausgabeenden.

## 7. Prüfbarkeit und Review

- Jede Zeile in `answers-run.jsonl`: Aufgabe, Modell, Antwort-Hash, Test-Hash, Lauf-Id,
  Code-SHA des Treibers, Werkzeug-Digest, Konfigurations-Hash, Start-/Endzeit,
  `stop_checks`, Status, Integrität, Pfad des Rohordners.
- Tests vor jeder Ausführung: Fake-Launcher-Tests für Zuordnung, Halt bei `stop_failed`,
  Fortsetzungslogik, Hash-Abweichung, `conftest`-Ablehnung, Plausibilitätsprüfungen;
  Negativtests im Stil von `tests/test_wsb_nofollow.py` für alle neuen Hostzugriffe.
- **Eigenes unabhängiges Review** (Code + Tests + diesen Entwurf) vor der ersten Ausführung;
  danach eine kleine Probe (1–2 Antworten) mit Freigabe, erst dann die Serie.

## 8. Offene Entscheidungen für den Nutzer

1. Benutzertrennung im Gast (SYSTEM-Runner, Tests als eingeschränkter Benutzer) vor der
   Serie umsetzen – oder Ergebnisse vorerst nur als „gastberichtet/vorläufig“ führen?
2. Zeitlimit je Aufgabe (Vorschlag 300 s) und Mindestwerte für RAM/Plattenplatz.
3. Umfang der ersten Probe und ob die Serie in Teilen (z. B. je Modell) freigegeben wird.
