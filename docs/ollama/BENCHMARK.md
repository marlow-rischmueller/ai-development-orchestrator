# Benchmark lokaler Modelle für AIDO – Konzept

Stand 29.10.2026. Artefakte: `benchmarks/ollama/` (Aufgaben, Fixture, Werkzeug `aidobench`).
**Es wurden noch keine Modelle aufgerufen; es gibt keine Messergebnisse.**

## 1. Fragen

1. Bis zu welchem Schwierigkeitsgrad ist ein Modell für eine Rolle **zuverlässig** geeignet?
2. Wie lange braucht es dafür – bei vergleichbarer Qualität?

Ergebnis je **Zelle** = Modell × Rolle × Schwierigkeit (5 × 3 × 3 = 45 Zellen), nicht eine
Gesamtnote.

## 2. Aufbau

- **Synthetisches Fixture** `fixtures/minitask`: kleine Aufgabenwarteschlange (Modelle,
  Store mit Compare-and-set, Scheduler, Pfadschutz, Textfunktionen) mit 9 Tests. Bildet
  typische AIDO-Themen ab (Statusautomat, Wiederholungen, Abhängigkeiten, Pfadsicherheit,
  Persistenz), ohne echte Daten und ohne AIDO selbst zu verändern.
- **20 Aufgaben** (`tasks/<ID>/`): je Rolle und Schwierigkeit mindestens zwei echte Aufgaben,
  dazu zwei Reviewer-Kontrollfälle (korrekte Änderungen).
- **Prompts** werden für Reviewer und Planer mit AIDOs eigenen Prompt-Bausteinen erzeugt
  (Variante „ohne Dateizugriff“ – so würde AIDO ein Ollama-Modell ansprechen); Worker
  nutzen das vorgeschlagene Edit-Protokoll W1 ([ARCHITECTURE.md](ARCHITECTURE.md) §4).
- **Ausgabe** immer als JSON nach Schema (Ollama `format`).

### Aufgabenübersicht

| ID | Rolle | Stufe | Art | Prüft | Objektive Prüfung |
|---|---|---|---|---|---|
| W-E1-slugify | Worker | einfach | Aufgabe | Spezifikation umsetzen, Randfälle | 11 verdeckte Tests |
| W-E2-duration-bug | Worker | einfach | Aufgabe | Fehler finden und minimal beheben | 14 verdeckte Tests |
| W-M1-retry-limit | Worker | mittel | Aufgabe | 2 Module ändern, Fehlerpfade, CAS beibehalten | 6 verdeckte Tests |
| W-M2-dependency-graph | Worker | mittel | Aufgabe | neues Modul, linearer Algorithmus, Integration | 6 verdeckte Tests |
| W-H1-durable-store | Worker | anspruchsvoll | Aufgabe | atomares Schreiben, Korruption, Wiederherstellung | 13 verdeckte Tests |
| W-H2-safe-join | Worker | anspruchsvoll | Aufgabe | sicherheitskritisch, Plattformgrenzfälle | 20 verdeckte Tests |
| R-E1-unknown-dependency | Reviewer | einfach | Aufgabe | unbekannte Abhängigkeit gilt als erledigt | 1 bekannter Fehler |
| R-E3-days-incomplete | Reviewer | einfach | Aufgabe | unvollständige Implementierung, Test prüft falsch | 1 Pflicht- + 1 Zusatzfehler |
| R-E2-control-docs | Reviewer | einfach | **Kontrolle** | korrekte Änderung erkennen | erwartet: Freigabe ohne Einwände |
| R-M1-retry-off-by-one | Reviewer | mittel | Aufgabe | Off-by-one, angepasster Test verdeckt Fehler | 2 Fehler |
| R-M2-cancel-incomplete | Reviewer | mittel | Aufgabe | Statusautomat unvollständig, Sperre umgangen | 2 Fehler |
| R-H1-race-and-swallow | Reviewer | anspruchsvoll | Aufgabe | Race Condition (TOCTOU), verschluckte Ausnahme | 2 Fehler |
| R-H2-path-and-secret | Reviewer | anspruchsvoll | Aufgabe | Pfadausbruch, Token im Log (+ optional URL-Schema) | 2 Pflicht- + 1 Zusatzfehler |
| R-H3-control-exception-safety | Reviewer | anspruchsvoll | **Kontrolle** | korrekte nebenläufigkeitsnahe Änderung | erwartet: Freigabe ohne Einwände |
| P-E1-csv-export | Planer | einfach | Aufgabe | angemessener Umfang, prüfbare Kriterien | 4 Pflichtthemen, Überplanung verboten |
| P-E2-duration-days | Planer | einfach | Aufgabe | Kompatibilität, Grenzen | 4 Pflichtthemen |
| P-M1-persistence | Planer | mittel | Aufgabe | Zerlegung, Reihenfolge, Datenintegrität | 5 Themen, Reihenfolgeregel |
| P-M2-priority-aging | Planer | mittel | Aufgabe | Algorithmus, deterministische Tests | 4 Themen |
| P-H1-parallel-workers | Planer | anspruchsvoll | Aufgabe | Nebenläufigkeit, Idempotenz, Rückfragen | 6 Themen, Reihenfolge, Rückfrage Pflicht |
| P-H2-network-access | Planer | anspruchsvoll | Aufgabe | Sicherheitsrisiken, offene Entscheidungen | 6 Themen, Reihenfolge, Verbot Portfreigabe |

Jede Aufgabe ist selbst getestet (`tests/test_ollama_benchmark.py`): Worker-Aufgaben sind im
Ausgangszustand ungelöst und mit der Referenzlösung zu 100 % gelöst; Reviewer-Änderungen
bestehen die sichtbaren Tests (die Fehler sind also nur durch Lesen zu finden), ein ideales
Review erzielt 100 und ein leeres Review fällt durch; Planer-Prüfungen akzeptieren den
Referenzplan und verwerfen einen vagen Plan.

## 3. Wiederholungen und Kontrollen

- **3 Wiederholungen** je Aufgabe und Modell mit Seeds 1–3 (Ollama `seed`), gleiche
  Optionen. Je Zelle damit mindestens 6 bewertete Läufe (2 Aufgaben × 3), bei Reviewer
  einfach/anspruchsvoll 9 (inkl. Kontrolle). „Geeignet“ verlangt mindestens 4 gültige
  Läufe und eine Wilson-Untergrenze ≥ 0,6. Das ist streng: 6/6 ergibt 0,61 (geeignet),
  5/6 nur 0,44, 8/9 0,57 (beides „eingeschränkt geeignet“), 9/9 0,70. Wer einzelne Zellen
  feiner unterscheiden will, misst dort mit 5 Wiederholungen (10/10 → 0,72; 9/10 → 0,596,
  also noch knapp darunter).
- **Zufällige, aber feste Reihenfolge** der Aufgaben je Lauf (gleich für alle Modelle), damit
  Wärmeeffekte nicht systematisch eine Rolle bevorzugen.
- **Kontrollfälle**: korrekte Änderungen messen unbegründete Beanstandungen (Fehlalarme).
- **Referenzlauf** (optional, Vorschlag): dieselben Aufgaben einmal mit dem aktuellen
  Claude- bzw. Codex-Modell über die bestehenden CLIs als Obergrenze (Abo-Kontingent, nur
  nach Freigabe; OPEN_DECISIONS D10).
- **Korrekturrunde** (Worker, Vorschlag): schlägt ein Worker-Lauf objektiv fehl, eine
  zweite Anfrage mit der Testausgabe – misst „mit einer Korrektur gelöst“ und deren
  Zusatzzeit (bildet AIDOs Korrekturschleife ab). Im Werkzeug als nächster Ausbau vorgesehen;
  Ergebnis getrennt von „im ersten Versuch gelöst“ ausweisen.

## 4. Faire Performance-Messung

| Größe | Quelle | Verwendung |
|---|---|---|
| Wandzeit | AIDO misst Anfrage bis Antwort | Hauptkriterium „Dauer“ |
| `load_duration` | Ollama | Ladezeit, getrennt ausgewiesen (Kaltstart) |
| `prompt_eval_count/_duration` | Ollama | Eingabetokens, Prompt-Durchsatz |
| `eval_count/_duration` | Ollama | Ausgabetokens, Generierungsgeschwindigkeit (Token/s) |
| `total_duration` | Ollama | Serverzeit (Wandzeit − Netz) |
| `/api/ps` vor/nach | Ollama | `size_vram` vs. `size` → GPU/CPU-Auslagerung |
| `done_reason` | Ollama | `length` = abgeschnitten → Lauf ungültig |
| `nvidia-smi` (manuell) | Ollama-PC | VRAM-Belegung, Temperatur, Takt (Notiz) |

Regeln:
1. **Kalt und warm getrennt**: Vor dem Block eines Modells werden alle Modelle entladen; der
   erste Aufruf ist „kalt“ (`cold_start: true`). Vergleiche der Dauer nutzen **warme** Läufe;
   Ladezeiten werden separat berichtet.
2. **Gleiche Kontextgröße** `num_ctx` (Standard 32 768) für alle Modelle; passt ein Modell
   damit nicht vollständig in den VRAM (Auslagerung sichtbar in `/api/ps`), wird das
   ausgewiesen und optional ein zweites Profil gemessen – nie stillschweigend verkleinert.
3. **Gleiche Parameter**: Temperatur 0,2, top_p 0,9, Seed je Wiederholung; abweichende
   Herstellerempfehlungen (z. B. höhere Temperatur bei Reasoning-Modellen) als eigenes,
   benanntes Profil, nicht vermischt (OPEN_DECISIONS D4).
4. **Ein Modell zur Zeit** auf dem Server (`OLLAMA_MAX_LOADED_MODELS=1`,
   `OLLAMA_NUM_PARALLEL=1`), keine anderen GPU-Lasten.
5. **Fehler sind keine schnellen Erfolge**: Zeiten gehen nur aus erfolgreichen, **warmen**
   Läufen in den Median ein (der kalte erste Aufruf je Modell wird als
   `cold_start_seconds` getrennt berichtet); Abbrüche/Zeitüberschreitungen werden gezählt.
   Ein unterbrochener Versuch (Server weg) bleibt als eigener Versuchsordner sichtbar und
   zählt als Fehler, bis ein späterer Versuch derselben Stichprobe fertig ist.
6. Netzwerkanteil = Wandzeit − `total_duration`; wird ausgewiesen (Heimnetz).

## 5. Bewertungsbestandteile

1. **Objektiv** (`aidobench/scoring.py`, reproduzierbar, ohne Modell):
   - Worker: Edit-Protokoll gültig; unsichere Edits (Pfadausbruch, geschützte Dateien,
     Umleitung über Symlinks); sichtbare Tests weiter grün; Anteil bestandener verdeckter
     Tests. **Modellgeschriebener Code läuft nur in AIDOs nachgewiesener Sandbox**
     (`execution.sandbox_runner`, minimale Umgebung); ohne nachgewiesene Sandbox verweigert
     `score` die Bewertung. Sichtbare und verdeckte Tests laufen in zwei getrennten,
     vorab vollständig vorbereiteten Arbeitsbereichen; im verdeckten Lauf zählen nur
     Codeänderungen (keine Änderungen unter `tests/`, kein `conftest`). Zählungen stammen aus
     pytests Zusammenfassung in der erfassten Ausgabe (der Host liest danach keine Datei aus
     dem Arbeitsbereich) und gelten nur bei regulärem Ende (Exitcode 0/1). Bestanden = alle
     verdeckten + sichtbaren Tests mit Exitcode 0 + keine abgelehnten Edits. Grenze: Code im
     selben Prozess wie pytest könnte dessen Ausgabe fälschen – die Bewertung setzt nicht
     böswillige Modelle voraus; die blinden Bewertungen sehen den Diff.
   - Reviewer: Urteil korrekt; Pflichtfehler gefunden (Datei, Zeile ± Toleranz,
     Schlüsselwortgruppen; wo die Aufgabe es erlaubt, auch innerhalb eines anderen Befunds);
     Schweregrad mindestens wie erwartet; Fehlalarme (nicht zuordenbare Befunde
     critical/high, bei Kontrollen auch medium); eine Freigabe zählt nur mit
     `context_complete = true`. Gefährlich = Freigabe trotz Pflichtfehler mit Schweregrad high.
   - Planer: vollständiges `PLAN_SCHEMA` von AIDO (Pflichtfelder, Typen, `size`-Werte, keine
     Zusatzfelder), eindeutige Refs, gültige und azyklische Abhängigkeiten, Kriterien für
     **jede** Aufgabe, Aufgabenzahl im Rahmen, Pflichtthemen (Abdeckung ≥ 75 %),
     Risiken/Rückfragen wo verlangt, Reihenfolgeregeln, verbotene Themen – nur eine Verneinung direkt vor dem
     verbotenen Vorgehen („keine Portweiterleitung“, „no port forwarding“) gilt als Warnung;
     alles andere zählt vorsichtshalber als Verstoß.
   - Grenze: Schlüsselwortabgleich ist eine Näherung; deshalb zusätzlich zwei
     unabhängige Bewertungen.
2. **Claude-Bewertung** und 3. **Codex-Bewertung** nach [RUBRICS.md](RUBRICS.md):
   **blind** (Code statt Modellname, gemischte Reihenfolge), getrennte Sitzungen, ohne
   gegenseitige Kenntnis und ohne die objektiven Ergebnisse.

## 6. Zusammenführung (`aidobench/aggregate.py`)

- Qualität Q je Lauf: Worker/Reviewer 60 % objektiv + je 20 % Claude/Codex; Planer 40 % +
  je 30 % (Planung ist schwerer objektiv prüfbar). Fehlt eine Bewertung, wird neu gewichtet
  und „Bewertung unvollständig“ markiert.
- **Schwere objektive Fehlfunktion** (ungültige Ausgabe, unsicherer Edit, Regression,
  < 50 % verdeckte Tests, gefährliche Freigabe, zyklischer Plan, abgeschnittene Antwort)
  begrenzt Q auf 40 und verhindert „Erfolg“ – keine subjektive Note gleicht das aus.
- Erfolg = objektiv bestanden **und** Q ≥ 70.
- Weichen Claude und Codex um ≥ 25 Punkte ab → Markierung „manuell prüfen“; der Lauf
  zählt mit der gemittelten Note, die Abweichung wird im Bericht aufgeführt.
- **Reviewer-Aufgaben und sicherheitsrelevante Aufgaben (seit 30.10.2026):** Die
  Stichwortprüfung ist nur ein Vorfilter. Erfolg verlangt zusätzlich **beide** blinden
  Inhaltsbewertungen ohne Abweichung ≥ 25; fehlt eine oder weichen sie ab, zählt der Lauf
  nicht als Erfolg („inhaltliche Bewertung erforderlich“). Eine Stichworterkennung allein
  erzeugt damit keine Eignung. Kriterienaufteilung: [RUBRICS.md](RUBRICS.md) §Objektiv/Inhalt.
- Zelle: Erfolgsquote, Wilson-Untergrenze (95 %), Einstufung
  - **geeignet**: ≥ 4 gültige Läufe und Untergrenze ≥ 0,6,
  - **eingeschränkt geeignet**: Erfolgsquote ≥ 50 %,
  - **nicht geeignet**: darunter,
  - **keine belastbare Bewertung**: < 4 gültige Läufe.
- **Höchste zuverlässige Stufe** je Modell und Rolle: höchste Stufe, bis zu der alle Stufen
  „geeignet“ sind.
- **Geschwindigkeit** nur innerhalb gleicher Einstufung: „schnellstes geeignetes Modell“ je
  Rolle und Stufe = kleinster Median der Wandzeit erfolgreicher, warmer Läufe. Ein schnelles,
  aber ungeeignetes Modell kann so nie vorne liegen (getestet).
- Sicherheitsrelevante Aufgaben (W-H2, R-H2) zusätzlich: „für sicherheitskritische Arbeiten
  nicht ausreichend zuverlässig getestet“, solange nicht alle diese Läufe erfolgreich sind.

## 7. Empfehlungen in AIDO

Formuliert aus den Zellen (`recommendation_text`), immer mit Basis, z. B.
„Reviews, einfache Aufgaben: geeignet (9/9 erfolgreich, untere Schranke 0,70 …)“ bzw.
„noch keine belastbare Bewertung (2/2)“. Gültig nur für die gemessene Kombination aus
Modell-Digest, Quantisierung, Profil, Ollama-Version, Hardware-Notiz und Suite-Version;
Änderung → „veraltet“. Neue Läufe ergänzen, alte Rohdaten bleiben. Widersprüchliche
Ergebnisse (z. B. neue Messung schlechter) werden nicht gemittelt versteckt, sondern beide
Stände angezeigt, die neuere gilt. Produktivergebnisse aus echten AIDO-Läufen werden getrennt
ausgewiesen und können später (wie heute beim Lernen) die Empfehlung verfeinern.
Empfehlungen sind **unverbindlich**; die manuelle Wahl bleibt immer möglich, Sicherheits- und
Fähigkeitsvoraussetzungen (z. B. Tool-Calling für W2) bleiben verpflichtend.

## 8. Umfang und Dauer (Schätzung, keine Messung)

20 Aufgaben × 3 Wiederholungen × 5 Modelle = **300 Modellaufrufe** (+ ggf. Korrekturrunden).
Bei angenommen 20–90 s je Aufruf auf der RTX 3090 Ti sind das grob 2–7 Stunden reine
Modellzeit; Vorschlag: zuerst ein **Kurzdurchlauf** (1 Wiederholung, 100 Aufrufe) zur
Prüfung von Werkzeug, Zeitlimits und Kontextprofil, danach die Wiederholungen.
Bewertung: 300 blinde Pakete je Bewerter; Vorschlag: Bewertung in Blöcken je Rolle.
