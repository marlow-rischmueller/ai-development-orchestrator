# Einstellungen vollständig prüfen

`taskhub.config.load` übernimmt bisher beliebige Werte. Falsche Einstellungen sollen sofort
mit einer verständlichen Meldung abgelehnt werden.

## Ziel und Akzeptanzkriterien

1. `load` prüft jeden Wert und wirft bei ungültigen Werten `ConfigError`; die Meldung nennt
   den Namen der Einstellung.
2. Gültig sind: `workers` ganze Zahl 1–64, `retry_limit` ganze Zahl 0–10,
   `timeout_seconds` endliche Zahl größer 0 (als Kommazahl zurückgegeben; NaN und
   unendlich sind ungültig), `db_path` nicht leerer
   Text, `verbose` Wahrheitswert. Wahrheitswerte zählen nicht als Zahlen.
3. Unbekannte Einstellungen werden weiterhin abgelehnt; `DEFAULTS` wird nie verändert.
