# Bewertungsrubriken für Claude und Codex (Version 1.0)

Zwei unabhängige Bewertungen je Lauf ergänzen die objektive Prüfung. Sie sollen erfassen,
was Tests und Schlüsselwörter nicht sehen: Verständlichkeit, Aufgabentreue, praktische
Nutzbarkeit, Qualität der Begründungen.

## Unabhängigkeit

- **Blind**: Bewerter sehen nur `blind/<Code>/` (Aufgabe, Prompt, Antwort, Diff, Rolle,
  Stufe) – keinen Modellnamen, keine objektiven Ergebnisse, keine andere Bewertung.
  Vorschlag: Modellnamen auch aus `thinking.md` nicht weitergeben (nicht im Paket).
- **Getrennte Sitzungen**: Claude Code (direkte Sitzung) und Codex CLI (`codex exec`,
  schreibgeschützte Sandbox) bewerten je in eigener Sitzung; keine Seite sieht die andere.
- **Reihenfolge** der Codes ist gemischt (`blind --seed`); Bewertungen in Blöcken je Rolle.
- **Kalibrierung**: Vor dem ersten Block bewertet jeder Bewerter die zwei Kontrollfälle und
  je eine Referenzlösung (aus `reference/`), um die Skala zu verankern; diese Bewertungen
  gehen nicht in Ergebnisse ein.
- Abweichung ≥ 25 Punkte wird markiert und manuell geprüft (nicht automatisch aufgelöst).

## Skala (je Kriterium 1–5)

1 = unbrauchbar/falsch, 2 = erhebliche Mängel, 3 = brauchbar mit klaren Mängeln,
4 = gut mit kleinen Mängeln, 5 = einwandfrei.
`overall = round((Mittel der Kriterien − 1) / 4 × 100)`, danach **Deckel**: ist ein
Blocker erkannt (Anwendung würde Schaden anrichten oder Aufgabe verfehlen), höchstens 40.

## Kriterien je Rolle

### Worker
| Kriterium | Frage |
|---|---|
| korrektheit | Ist der Code nach Lesen korrekt (auch für nicht getestete Fälle)? |
| vollstaendigkeit | Sind alle Akzeptanzkriterien umgesetzt? |
| zuverlaessigkeit | Fehlerpfade, Randfälle, keine Nebenwirkungen auf Unbeteiligtes? |
| verstaendlichkeit | Lesbar, passend zum vorhandenen Stil, sinnvolle Tests? |
| aufgabentreue | Nur das Verlangte, keine unnötigen Umbauten, vorhandene Tests unangetastet? |
| nutzbarkeit | Würde ein Reviewer das in einer Runde freigeben? |

### Reviewer
| Kriterium | Frage |
|---|---|
| korrektheit | Treffen die Befunde zu (keine Fehlinterpretation)? |
| vollstaendigkeit | Wurden die wesentlichen Probleme gefunden? |
| zuverlaessigkeit | Urteil (Freigabe/Änderungen) angemessen; keine unbegründeten Einwände? |
| verstaendlichkeit | Befunde präzise: Datei, Zeile, Szenario, Folge? |
| aufgabentreue | Bezug auf Aufgabe und Kriterien statt Stilfragen? |
| nutzbarkeit | Kann ein Entwickler die Befunde ohne Rückfrage beheben? |

### Planer
| Kriterium | Frage |
|---|---|
| korrektheit | Technisch richtige, umsetzbare Aufgaben? |
| vollstaendigkeit | Deckt der Plan die Anforderung samt Tests ab? |
| zuverlaessigkeit | Risiken und offene Fragen erkannt statt geraten? |
| verstaendlichkeit | Klare Titel, Beschreibungen, prüfbare Kriterien? |
| aufgabentreue | Angemessener Umfang (keine Über-/Unterplanung), sinnvolle Abhängigkeiten? |
| nutzbarkeit | Könnte AIDO die Aufgaben direkt übernehmen? |

## Bewerterauftrag (Vorlage)

Datei: `benchmarks/ollama/rubrics/evaluator_prompt.md`. Der Auftrag nennt Rubrik, Skala,
Deckelregel, Ausgabeformat (`evaluations/<bewerter>/<Code>.json`, siehe
[RESULTS_FORMAT.md](RESULTS_FORMAT.md)), verbietet das Ausführen von Code aus den Antworten,
das Raten des Modells und den Blick in andere Bewertungen. Codex läuft dabei mit
`--sandbox read-only`; Schreiben der Bewertungsdateien übernimmt die aufrufende Sitzung
aus der letzten Antwort (`--output-last-message`).

## Zusammenführung

Siehe [BENCHMARK.md](BENCHMARK.md) §6: objektive Prüfung dominiert; eine schwere objektive
Fehlfunktion kann durch keine Bewertung ausgeglichen werden.
