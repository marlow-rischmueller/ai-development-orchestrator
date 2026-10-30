# Fehler in der Wartezeit vor Wiederholungen beheben

`taskhub.retry.backoff` liefert falsche Wartezeiten. Das gewünschte Verhalten beschreibt der
Docstring der Funktion.

## Ziel und Akzeptanzkriterien

1. `backoff` verhält sich wie im Docstring beschrieben, für jede gültige Versuchsnummer.
2. Versuchsnummern kleiner als 1 sind ungültig und führen zu `ValueError`.
3. Signatur und Standardwerte bleiben unverändert. Ergänze Tests, die den Fehler belegen.
