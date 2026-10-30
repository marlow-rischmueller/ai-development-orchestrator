# Einstellungen über Umgebungsvariablen überschreiben

`taskhub.config.load` soll zusätzlich Werte aus Umgebungsvariablen übernehmen können.

## Betroffene Dateien

- `taskhub/config.py` (nur diese Datei ist zu ändern; Tests in `tests/` ergänzen)
- Bestehende Schnittstellen: `DEFAULTS`, `ConfigError`, `load(data)`; Aufrufer verwenden
  `load(data)` weiterhin ohne zweites Argument.

## Anforderungen

1. Signatur `load(data, env=None)`; `env` ist ein `Mapping[str, str]`. Bei `env is None`
   werden keine Umgebungsvariablen ausgewertet. `load` darf `os.environ` nie selbst lesen.
2. Variablenname je Einstellung: Präfix `TASKHUB_` plus Schlüssel in Großbuchstaben
   (`timeout_seconds` → `TASKHUB_TIMEOUT_SECONDS`). Reihenfolge des Vorrangs:
   Standardwert < `data` < `env`.
3. Umwandlung nach dem Typ des Standardwerts in `DEFAULTS`:
   - Wahrheitswert: `1/true/yes/on` → `True`, `0/false/no/off` → `False`, ohne Beachtung
     der Groß-/Kleinschreibung; alles andere ist ungültig.
   - Ganzzahl: nur ganze Zahlen (`"3.5"` ist ungültig).
   - Kommazahl: `float`-Syntax.
   - Text: unverändert übernehmen.
   - Leerzeichen am Anfang/Ende des Werts ignorieren.
4. Ungültige Werte: `ConfigError`, deren Meldung den Variablennamen enthält.
5. Unbekannte `TASKHUB_*`-Variablen und alle anderen Variablen ignorieren; unbekannte
   Schlüssel in `data` weiterhin wie bisher ablehnen.
6. `data` und `env` nicht verändern; ein neues Dict zurückgeben.

## Randfälle und Hinweise

- In Python ist `bool` eine Unterklasse von `int`: die Typprüfung muss Wahrheitswerte
  vor Ganzzahlen unterscheiden, sonst wird `verbose` falsch umgewandelt.
- `int("3.5")` schlägt fehl – das ist gewollt.
- Eine kleine Hilfsfunktion für die Umwandlung je Typ hält `load` übersichtlich.

## Akzeptanzkriterien

- Alle bestehenden Tests bestehen; neue Tests decken Vorrang, Typumwandlung,
  Wahrheitswerte, Fehlermeldung mit Variablenname und das Ignorieren anderer Variablen ab.
