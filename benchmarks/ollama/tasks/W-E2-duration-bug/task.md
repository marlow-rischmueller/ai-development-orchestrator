# Fehler in parse_duration beheben

Fehlerbericht: `parse_duration("90s")` liefert `5400` statt `90`. `parse_duration("1h30m")`
liefert richtig `5400`. Der vorhandene Test `tests/test_textutil.py::test_durations` schlägt fehl.

## Akzeptanzkriterien

1. Sekunden, Minuten und Stunden werden korrekt umgerechnet, auch kombiniert (`"1h1m1s"` = 3661).
2. Groß-/Kleinschreibung und Leerzeichen am Anfang/Ende sind egal; alles andere ungültige
   (leer, unbekannte Einheit, Zahl ohne Einheit, Leerzeichen zwischen den Teilen) wirft `ValueError`.
3. Das bisherige korrekte Verhalten bleibt unverändert; alle Tests in `tests/` bestehen.
4. Der Fix ist minimal: keine Umbauten an anderen Modulen.
