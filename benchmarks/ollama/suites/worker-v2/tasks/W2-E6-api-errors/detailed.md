# Fehlerbehandlung der Aufgaben-API verbessern

Die Handler in `taskhub.api` sollen fehlerhafte Anfragen sauber beantworten, statt
Ausnahmen durchzureichen oder fragwürdige Daten zu speichern.

## Betroffene Dateien

- `taskhub/api.py`: `get_task`, `create_task`; Tests unter `tests/` ergänzen.
- Wiederverwenden: `ID_PATTERN`, `task_out`, `Store.get` (wirft `taskhub.store.NotFound`).

## Anforderungen

1. `get_task(store, task_id)`:
   - `task_id` kein `str` oder `ID_PATTERN.fullmatch` schlägt fehl → `(400, {"error": …})`
     (z. B. `"Bad Id"`, `""`, `"../x"`, 41 Zeichen, `None`, `5`),
   - `NotFound` aus dem Store → `(404, {"error": …})`,
   - sonst `(200, task_out(task))`.
2. `create_task(store, payload)` – zusätzliche Prüfungen, alle vor dem Speichern:
   - `payload` ist kein `dict` (z. B. `None`, Liste, Text) → 400,
   - Titel nach `strip()` länger als 200 Zeichen → 400 (genau 200 ist erlaubt),
   - `depends_on` enthält eine Id mehrfach → 400,
   - `depends_on` enthält die eigene Id → 400.
3. Statuscodes und Meldungen der bisherigen Prüfungen bleiben unverändert (409 bei
   vorhandener Id usw.).

## Hinweise

- Die neue Typprüfung von `payload` muss vor dem ersten `payload.get(...)` stehen.
- Eine Konstante für die Titellänge hält Code und Tests konsistent.

## Akzeptanzkriterien

- Bestehende Tests bestehen; neue Tests decken jede Fehlerart und die Grenzwerte ab.
