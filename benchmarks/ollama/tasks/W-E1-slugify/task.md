# slugify nach Spezifikation implementieren

`minitask.textutil.slugify(text, max_length=40)` ist noch nicht implementiert. Die Funktion
erzeugt aus einem Aufgabentitel einen kurzen, dateinamentauglichen Bezeichner.

## Akzeptanzkriterien

1. Ergebnis enthält nur `a-z`, `0-9` und `-`; Großbuchstaben werden kleingeschrieben.
2. Deutsche Umlaute werden umschrieben: `ä→ae`, `ö→oe`, `ü→ue`, `ß→ss` (auch aus Großbuchstaben).
3. Andere Akzente werden entfernt (`é→e`, `ñ→n`); Zeichen ohne ASCII-Entsprechung entfallen.
4. Jede Folge anderer Zeichen (Leerzeichen, Satzzeichen, Unterstriche …) wird zu genau einem `-`;
   am Anfang und Ende steht kein `-`.
5. Höchstens `max_length` Zeichen; nach dem Kürzen steht am Ende kein `-`.
6. Bleibt nichts übrig, ist das Ergebnis `"task"`.
7. Die vorhandenen Tests in `tests/` bestehen weiterhin.
