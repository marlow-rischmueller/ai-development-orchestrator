# Fehler in der Wartezeit vor Wiederholungen beheben

`taskhub.retry.backoff` liefert falsche Wartezeiten. Das gewünschte Verhalten beschreibt der
Docstring der Funktion.

## Betroffene Dateien

- `taskhub/retry.py` (`backoff`); Tests unter `tests/` ergänzen.
- Signatur `backoff(attempt, base=1.0, factor=2.0, cap=60.0)` und Standardwerte bleiben.

## Soll-Verhalten

- Versuch 1 wartet `base`, Versuch 2 `base * factor`, Versuch 3 `base * factor²` usw.;
  mit den Standardwerten also 1, 2, 4, 8, … Sekunden.
- Das Ergebnis ist nie größer als `cap` (z. B. Versuch 7 mit Standardwerten: 60, nicht 64).
- `attempt < 1` → `ValueError`.

## Randfälle

- Der aktuelle Code rechnet mit dem Exponenten `attempt` statt `attempt - 1` und begrenzt
  nicht auf `cap`.
- Sehr große Versuchsnummern (z. B. 5000) dürfen nicht zu einem Überlauf (`OverflowError`)
  führen; das Ergebnis ist dann `cap`.

## Akzeptanzkriterien

- Bestehende Tests bestehen; neue Tests prüfen die ersten Werte, die Obergrenze, große
  Versuchsnummern und ungültige Eingaben.
