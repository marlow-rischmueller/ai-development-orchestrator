# Aufgaben gleichzeitig und begrenzt vergeben

Mehrere Worker-Prozesse rufen gleichzeitig `taskhub.scheduler.claim_next` auf derselben
Datenbank auf. Heute kann das zu Ausnahmen führen, und es gibt keine Obergrenze für
gleichzeitig laufende Aufgaben.

## Betroffene Dateien

- `taskhub/scheduler.py`: `claim_next`.
- `taskhub/store.py`: neue Methode für eine atomare Vergabe.
- Wiederverwenden: `scheduler.ready(tasks)`, `Store._tx()` (`BEGIN IMMEDIATE`), `_task`,
  `_event`.

## Anforderungen

1. Ursache heute: `claim_next` liest (`next_ready`) und schreibt (`transition`) in zwei
   getrennten Schritten (Prüfen-dann-Handeln). Zwei Worker wählen dieselbe Aufgabe; der
   zweite bekommt `Conflict`.
2. Lösung: Auswahl, Grenzprüfung und Statusänderung in **einer** Schreibtransaktion im
   Store, z. B. `Store.claim(select, max_running)`; innerhalb der Transaktion alle Aufgaben
   lesen, laufende zählen, mit `select` (= `ready`) die erste bereite wählen, auf `running`
   setzen, `attempts + 1`, Ereignis `status:running` schreiben.
3. Der Store darf `taskhub.scheduler` nicht importieren (Zirkelimport) – die
   Auswahlfunktion als Parameter übergeben.
4. Verbindungs-`timeout` großzügig wählen (z. B. 30 s), damit wartende Worker nicht mit
   „database is locked“ scheitern.
5. `claim_next(store, *, max_running=None)`: `max_running < 1` → `ValueError`.

## Randfälle

- 8 Threads mit eigenen `Store`-Objekten holen sich 20 Aufgaben: jede genau einmal.
- Mit Grenze 3 und 8 gleichzeitigen Aufrufen: genau 3 Erfolge.
- Eine Kette a → b: auch bei vielen Workern startet zuerst nur a.

## Akzeptanzkriterien

- Bestehende Tests bestehen; neue Tests für Reihenfolge, Nebenläufigkeit ohne Doppelte,
  Grenze unter Last, Ketten und ungültige Grenze.
