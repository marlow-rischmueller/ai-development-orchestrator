# Lokale Worker mit vorbereiteten Aufgaben (Stand 30.10.2026)

Produktentscheidung vom 30.10.2026: Gesamtplanung, Architektur, Zerlegung, Abhängigkeiten,
Akzeptanzkriterien und Sicherheitsanforderungen bleiben bei Claude bzw. Codex. Lokale Modelle
übernehmen geeignete Umsetzungsaufgaben und zusätzliche, beratende Reviews.

## Zwei Aufgabenformen

| | A – zielorientiert | B – detailliert vorbereitet |
|---|---|---|
| Inhalt | Ziel, Verhalten, öffentliche Schnittstelle, Akzeptanzkriterien | zusätzlich betroffene Dateien, vorhandene Schnittstellen, Randfälle, typische Fallen, Hinweise zur Struktur |
| Wer entscheidet das Wie? | das lokale Modell | das lokale Modell – mit Leitplanken |
| Lösungscode | nein | **nein** (automatische Leckprüfung in der Benchmark-Suite) |
| Kosten der Vorbereitung | gering | ein Planungsaufruf von Claude/Codex je Aufgabe |

## Warum die Detailform helfen sollte (Hypothesen, noch ungemessen)

Aus Runde 1 (nur Leseeindrücke, Worker nicht ausgeführt) und typischen Fehlern lokaler
Modelle: übersehene Randfälle (`bool` als `int`, NaN, `C:x`-Pfade), Prüfen-dann-Handeln
statt einer Transaktion, falsche Datei geändert, Schnittstelle verändert. Genau diese
Punkte benennt die Detailform. AIDOs Worker-Kontext W1 legt außerdem im Auftrag genannte
Dateien zuerst in den Prompt – die Detailform verbessert damit auch die Kontextauswahl.

## Messung (vorbereitet: Suite `worker-v2`)

18 ausführbare Aufgaben in 9 vergleichbaren Paaren (6 je Stufe), jede mit beiden
Fassungen und denselben verdeckten Tests; je Modell jede Aufgabe genau einmal, die Fassung
je Paar gegengewichtet. Details: `benchmarks/ollama/suites/worker-v2/README.md`.
Gemessen wird erst nach der Sandbox-Entscheidung.

Auswertung je Modell und Stufe: Bestehensquote „Ziel“ vs. „Detail“ (mit Wilson-Untergrenze)
und je Paar „nur Detail bestanden / nur Ziel / beide / keine“. Daraus soll die Regel
entstehen, **welche Aufgaben ein Modell selbstständig löst** (Ziel reicht) und **wo es die
Vorbereitung braucht** (nur Detail).

## Vorschlag für den späteren Produktausbau (nicht umgesetzt)

1. Planer-Ausgabe um einen optionalen Abschnitt „Vorbereitung für lokale Worker“ je Aufgabe
   erweitern (Dateien, Schnittstellen, Randfälle, Fallen) – erzeugt von Claude/Codex, vom
   Nutzer freigegeben, beim Laufstart eingefroren.
2. Ob ein Task an einen lokalen Worker geht, entscheidet weiterhin der Nutzer (keine
   automatische Modellwahl); AIDO zeigt die gemessene Eignung je Stufe und Fassung an.
3. Korrekturrunden lokaler Worker erhalten die Testausgabe und die Befunde wie bisher; die
   Vorbereitung bleibt Teil des Auftrags.

Diese Punkte setzen die Messergebnisse voraus; vorher wird nichts davon gebaut.
