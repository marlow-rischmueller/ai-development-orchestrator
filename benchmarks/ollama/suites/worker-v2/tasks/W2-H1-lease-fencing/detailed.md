# Leases mit Fencing-Token und atomarer Vergabe

`taskhub.lease.LeaseStore` vergibt benannte Leases (Sperren mit Ablaufzeit). Mehrere Prozesse
nutzen dieselbe Datenbank. Bisher kann ein ehemaliger Inhaber nach Ablauf die Lease eines
neuen Inhabers freigeben, und gleichzeitige Anfragen können mehrere Gewinner haben.

## Betroffene Dateien

- `taskhub/lease.py` (nur diese Datei); Tests unter `tests/` ergänzen.
- Vorbild für Transaktionen: `Store._tx()` in `taskhub/store.py` (`BEGIN IMMEDIATE`).

## Anforderungen

1. Schnittstelle:
   - `acquire(name, owner, ttl, now) -> int | None`,
   - `renew(name, token, ttl, now) -> bool`,
   - `release(name, token) -> bool`,
   - `holder(name, now) -> str | None`.
   `ttl <= 0` → `ValueError` (bei `acquire` und `renew`).
2. Atomarität: Prüfen und Schreiben in **einer** Schreibtransaktion
   (`BEGIN IMMEDIATE`), damit zwei Verbindungen nicht beide „frei“ lesen und beide
   schreiben. Großzügiges `timeout` beim Verbinden, damit wartende Aufrufer nicht mit
   „database is locked“ scheitern.
3. Fencing-Token: je Name ein dauerhaft gespeicherter Zähler (z. B. Tabelle
   `lease_tokens(name, last)`), der bei jeder erfolgreichen Vergabe um eins steigt – auch
   nach `release`, wenn die Lease-Zeile gelöscht wurde. Das Token wird mit der Lease
   gespeichert.
4. `renew`: `UPDATE … WHERE name = ? AND token = ? AND expires_at > now`. `release`:
   `DELETE … WHERE name = ? AND token = ?`. Rückgabe, ob genau eine Zeile betroffen war.
5. Bestehende Datenbanken: fehlende Spalte `token` per `ALTER TABLE` ergänzen.

## Randfälle

- Ablauf genau bei `now == expires_at` gilt als abgelaufen.
- Nach der Übernahme durch B gibt A's `release` `False` zurück und B bleibt Inhaber.
- Zwölf Threads mit eigenen `LeaseStore`-Objekten rufen gleichzeitig `acquire` auf: genau
  ein Token, keine Ausnahme.

## Akzeptanzkriterien

- Bestehende Tests bestehen (der Rückgabewert von `acquire` bleibt wahr/falsch-tauglich);
  neue Tests für Tokens, Ablauf, `renew`, veraltete Freigabe, Neustart und Nebenläufigkeit.
