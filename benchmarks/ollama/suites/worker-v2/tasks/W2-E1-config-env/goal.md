# Einstellungen über Umgebungsvariablen überschreiben

`taskhub.config.load` soll zusätzlich Werte aus Umgebungsvariablen übernehmen können.

## Ziel und Akzeptanzkriterien

1. Neue Signatur `load(data, env=None)`. `env` ist ein Mapping wie `os.environ`. Ist `env`
   `None`, werden keine Umgebungsvariablen berücksichtigt (auch nicht `os.environ`).
2. Für jede bekannte Einstellung `<name>` gilt die Variable `TASKHUB_<NAME>` (Großbuchstaben),
   z. B. `TASKHUB_WORKERS`. Ihr Wert hat Vorrang vor `data` und den Standardwerten.
3. Werte werden in den Typ des jeweiligen Standardwerts umgewandelt (Ganzzahl, Kommazahl,
   Text, Wahrheitswert). Wahrheitswerte: `1/true/yes/on` und `0/false/no/off`, Groß-/
   Kleinschreibung egal. Umgebende Leerzeichen sind erlaubt.
4. Nicht umwandelbare Werte führen zu `ConfigError`; die Meldung nennt die Variable.
5. Andere Variablen (auch unbekannte `TASKHUB_*`) werden ignoriert. Unbekannte Schlüssel in
   `data` werden weiterhin abgelehnt. Die übergebenen Eingaben werden nicht verändert.
