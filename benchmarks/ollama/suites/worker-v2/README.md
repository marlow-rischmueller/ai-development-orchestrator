# Worker-Stufe 2: `worker-v2` (Version 2.0-prepared)

Vertiefte Worker-Benchmarks für vielversprechende Modelle (zunächst `qwen3-coder:30b` und
`qwen3.8:27b`). Die 20 Aufgaben der Suite 1.0 bleiben unverändert als Vorauswahl erhalten;
diese Stufe ist getrennt versioniert, hat eigene Ids (`W2-…`) und ein eigenes Projekt.

**Status:** vorbereitet und selbst geprüft. **Keine Modellmessung**, keine Ausführung von
Modellcode – das setzt die vom Nutzer noch zu entscheidende, nachweislich isolierte
Testumgebung voraus (`docs/ollama/SANDBOX_DECISION_20261030.md`).

## Testprojekt `taskhub`

`fixtures/taskhub/`: kleiner Aufgabendienst mit SQLite-Store (Compare-and-set,
Ereignisse), Scheduler, Wiederholungs-Wartezeit, Konfiguration, Request-Handlern, Leases,
Archiv, Export, Zip-Anhängen und Workspace-Dateien; 13 sichtbare Tests. Synthetisch, keine
echten Daten. Einige Module sind bewusst naiv (Ausgangspunkt der anspruchsvollen Aufgaben);
gezielte Fehler stehen nur im `overlay/` der jeweiligen Fehlerbehebungsaufgabe.

## Zwei Fassungen jeder Aufgabe

| Fassung | Inhalt |
|---|---|
| `goal.md` (zielorientiert) | Was funktionieren muss: Verhalten, öffentliche Schnittstelle, Akzeptanzkriterien. Wo und wie, entscheidet das Modell. |
| `detailed.md` (detailliert vorbereitet) | Zusätzlich: betroffene Dateien, wiederzuverwendende Schnittstellen, Randfälle, typische Fallen und Hinweise – so, wie Claude/Codex eine Aufgabe vorbereiten würden. **Ohne** Lösungscode (automatische Leckprüfung). |

Beide Fassungen werden mit **denselben** verdeckten Tests bewertet. Was die Tests prüfen,
steht als Anforderung auch in der Zielfassung; die Detailfassung macht es nur konkreter.

## Vergleich ohne doppelte Aufgaben

Ein Modelldigest bekommt jede Aufgabe genau **einmal** (Einmal-Regel). Deshalb besteht die
Suite aus 9 Paaren vergleichbarer Aufgaben (gleiche Stufe, gleiche Art). Modell 1 erhält
von jedem Paar eine Aufgabe als Ziel- und die andere als Detailfassung, Modell 2 umgekehrt
(`aidobench workerv2 plan --models …`). Je Modell und Stufe: 3 Ziel- + 3 Detailaufgaben,
insgesamt 18 Messungen je Modell (Runde 1: 6 Worker-Aufgaben, davon 2 je Stufe).

| Id | Stufe | Art (Paar) | Aufgabe | verdeckte Testfunktionen |
|---|---|---|---|---|
| `W2-E1-config-env` | einfach | extend-function | Einstellungen über Umgebungsvariablen überschreiben | 8 |
| `W2-E2-workspace-list` | einfach | extend-function | Dateien eines Workspace auflisten | 6 |
| `W2-E3-backoff-bug` | einfach | bugfix | Fehler in der Wartezeit vor Wiederholungen beheben | 5 |
| `W2-E4-paging-bug` | einfach | bugfix | Seitenweise Auflistung der Aufgaben korrigieren | 5 |
| `W2-E5-config-validation` | einfach | validation | Einstellungen vollständig prüfen | 4 |
| `W2-E6-api-errors` | einfach | validation | Fehlerbehandlung der Aufgaben-API verbessern | 7 |
| `W2-M1-due-date-migration` | mittel | persistence | Fälligkeitsdatum mit Datenbankmigration | 6 |
| `W2-M2-task-tags` | mittel | persistence | Schlagwörter für Aufgaben | 6 |
| `W2-M3-cursor-pagination` | mittel | query-api | Stabile Seitennavigation mit Cursor | 7 |
| `W2-M4-dependency-update` | mittel | cross-module-logic | Abhängigkeiten ändern ohne Zyklen | 6 |
| `W2-M5-event-feed` | mittel | query-api | Ereignis-Feed für die Oberfläche | 6 |
| `W2-M6-retry-scheduling` | mittel | cross-module-logic | Fehlgeschlagene Aufgaben mit Wartezeit wiederholen | 7 |
| `W2-H1-lease-fencing` | anspruchsvoll | concurrency | Leases mit Fencing-Token und atomarer Vergabe | 9 |
| `W2-H2-claim-cap` | anspruchsvoll | concurrency | Aufgaben gleichzeitig und begrenzt vergeben | 7 |
| `W2-H3-resumable-archive` | anspruchsvoll | data-integrity | Archivierung wiederaufnehmbar machen | 6 |
| `W2-H4-atomic-export` | anspruchsvoll | data-integrity | Atomarer, prüfbarer Export und Import | 5 |
| `W2-H5-safe-zip` | anspruchsvoll | safe-paths | Anhänge sicher entpacken | 7 |
| `W2-H6-workspace-guard` | anspruchsvoll | safe-paths | Workspace-Pfade unter Windows absichern | 3 |

Durch Parametrisierung sind es mehr Einzelfälle (z. B. W2-H6: 23 Fälle).

## Bewertung

- Objektiv wie bisher (`scoring.score_worker`): Edit-Protokoll, sichtbare Tests grün,
  verdeckte Tests vollständig bestanden, keine abgelehnten oder unsicheren Edits. Verdeckte
  Tests laufen ohne `conftest` und ohne Teständerungen des Modells.
- Modellcode läuft **nur** in einer nachgewiesen isolierten Umgebung; ohne sie verweigert
  die Bewertung (unverändert).
- Auswertung (`workerv2.summarize`): je Modell × Stufe × Fassung Bestehensquote mit
  Wilson-Untergrenze; je Paar, ob nur die Detail-, nur die Zielfassung, beide oder keine
  bestanden wurde. Nicht objektiv bewertete Fälle (Infrastruktur) zählen getrennt, nie als
  Fehlschlag. Es wird keine Signifikanz behauptet.
- Profil `W` (Manifest): wie A (Temperatur 0,2, top_p 0,9, Denken aus), aber 32k Kontext, weil
  das gesamte Projekt im Prompt steht (Prompts bis ca. 7 700 Token geschätzt). GPU-Nachweis
  und Warm-up wie in den bisherigen Kampagnen.

### Bekannte Grenze: „Auswahl in der Datenbank“ (W2-M5, Reviews W5–W7)

Ob eine Abfrage „in der Datenbank“ auswählt, ist eine Strukturfrage, die sich mit einem
verdeckten Test nur näherungsweise prüfen lässt. Nach drei Runden (SQL-Text → Zeilenzähler →
zählende Sicht) wird der Test **nicht weiter** an neue Umgehungen angepasst (Nutzervorgabe
30.10.2026, analog zur Reviewer-Stichwortprüfung). Aktueller Stand: eine Sicht zählt die
Ereignisse, deren `detail` SQLite ausliefert (≤ `limit` + 1 je Aufruf). Bekannte Lücken
(W7): (a) korrekte, von SQLite nicht abgeflachte Abfragen (z. B. `SELECT DISTINCT`-Unterabfrage,
materialisierte CTE) werden abgelehnt – die Aufgabenstellung schreibt die einfache Abfrageform
vor; (b) wer zuerst nur `id, task_id, kind` aller Ereignisse lädt, in Python filtert und dann
die Details nachlädt, wird nicht erkannt. Beide Fälle beurteilen die blinden
Inhaltsbewertungen (Korrektheit/Aufgabentreue); Rohantworten bleiben für eine spätere
Neubewertung gespeichert.

## Prüfen ohne Modell

```powershell
cd benchmarks/ollama
..\..\.venv\Scripts\python.exe -m aidobench workerv2 validate     # Struktur, Paare, Leckprüfung, Promptbudget
..\..\.venv\Scripts\python.exe -m aidobench workerv2 self-check   # Start ungelöst, Referenz löst alles (nur Referenzcode)
..\..\.venv\Scripts\python.exe -m aidobench workerv2 plan --models qwen3-coder:30b,qwen3.8:27b
```

Selbsttests: `tests/test_ollama_worker_v2.py`.

## Noch offen (nach der Sandbox-Entscheidung)

Kampagnenanbindung (Fassung je Fall im Plan und Ledger, Profil `W`, Bewertung über das
isolierte Test-Backend) und Blindpakete für die Bewertung durch Claude und Codex.
