# Leases mit Fencing-Token und atomarer Vergabe

`taskhub.lease.LeaseStore` vergibt benannte Leases (Sperren mit Ablaufzeit). Mehrere Prozesse
nutzen dieselbe Datenbank. Bisher kann ein ehemaliger Inhaber nach Ablauf die Lease eines
neuen Inhabers freigeben, und gleichzeitige Anfragen können mehrere Gewinner haben.

## Ziel und Akzeptanzkriterien

1. `acquire(name, owner, ttl, now)` gibt bei Erfolg ein Fencing-Token (ganze Zahl) zurück,
   sonst `None`. Tokens je Name wachsen streng mit jeder erfolgreichen Vergabe – auch über
   Freigaben und einen Neustart (neues `LeaseStore`-Objekt) hinweg. `ttl <= 0` → `ValueError`.
2. Eine noch gültige Lease blockiert andere; nach Ablauf (`now >= Ablaufzeit`) kann sie neu
   vergeben werden.
3. `renew(name, token, ttl, now) -> bool` verlängert nur für den aktuellen, nicht abgelaufenen
   Inhaber. `release(name, token) -> bool` gibt nur mit dem aktuellen Token frei; ein
   veraltetes Token ändert nichts.
4. `holder(name, now)` liefert den aktuellen Inhaber oder `None`.
5. Gleichzeitige `acquire`-Aufrufe aus mehreren Threads/Prozessen auf denselben Namen haben
   genau einen Gewinner und werfen keine Fehler.
