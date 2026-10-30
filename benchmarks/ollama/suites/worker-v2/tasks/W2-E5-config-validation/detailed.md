# Einstellungen vollständig prüfen

`taskhub.config.load` übernimmt bisher beliebige Werte. Falsche Einstellungen sollen sofort
mit einer verständlichen Meldung abgelehnt werden.

## Betroffene Dateien

- `taskhub/config.py` (`load`, ggf. kleine Hilfsfunktionen); Tests in `tests/` ergänzen.
- Schnittstelle bleibt `load(data) -> dict` und `ConfigError(ValueError)`.

## Regeln je Einstellung

| Einstellung | gültig | Rückgabe |
|---|---|---|
| `workers` | `int` 1–64 | unverändert |
| `retry_limit` | `int` 0–10 | unverändert |
| `timeout_seconds` | `int` oder `float` > 0, endlich und kein NaN | als `float` |
| `db_path` | `str`, nach `strip()` nicht leer | unverändert |
| `verbose` | `bool` | unverändert |

## Randfälle

- `True`/`False` sind in Python `int`-Instanzen: für Zahlenfelder ausschließen; für
  `verbose` sind nur echte `bool` gültig (nicht `1`, nicht `"yes"`).
- `2.0` ist für `workers` ungültig (keine Ganzzahl), `"2"` ebenso.
- `float("nan") > 0` ist falsch – NaN muss abgelehnt werden.
- Die Meldung von `ConfigError` enthält den Schlüssel (z. B. `"workers: …"`).
- Auch die Standardwerte durchlaufen die Prüfung; `DEFAULTS` selbst nicht verändern
  (neues Dict zurückgeben).

## Akzeptanzkriterien

- Bestehende Tests bestehen; neue Tests decken gültige Grenzwerte und jede Fehlerart ab.
