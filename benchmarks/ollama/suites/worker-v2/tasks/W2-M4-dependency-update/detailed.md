# Abhängigkeiten ändern ohne Zyklen

Nutzer sollen die Abhängigkeiten einer wartenden Aufgabe nachträglich ändern können, ohne
dass dabei Zyklen entstehen, die den Scheduler blockieren würden.

## Betroffene Dateien

- `taskhub/store.py`: neue Methode, z. B. `Store.set_dependencies(task_id, depends_on)`.
- `taskhub/api.py`: neuer Handler `update_dependencies(store, task_id, depends_on)` und eine
  Hilfsfunktion zur Zyklenprüfung.
- Wiederverwenden: `task_out`, `Store.all`, `NotFound`/`Conflict`, `Status`.

## Anforderungen

1. Prüfreihenfolge im Handler: Form von `depends_on` (Liste von `str`) → Doppelte/eigene Id
   (400) → Aufgabe existiert (404) → alle Abhängigkeiten existieren (400) → Status
   `queued` (409) → Zyklus (409, Meldung enthält `cycle`, z. B. den Pfad `a -> b -> a`).
2. Zyklenprüfung: Graph aller Aufgaben (`id → depends_on`) bilden, den Eintrag der Aufgabe
   durch die neue Liste ersetzen und prüfen, ob die Aufgabe von sich selbst aus erreichbar
   ist (Tiefen- oder Breitensuche mit `seen`-Menge, damit gemeinsame Knoten nicht doppelt
   besucht werden und Rauten keine Fehlalarme erzeugen).
3. Speichern als Compare-and-set: `UPDATE … SET depends_on = ? WHERE id = ? AND
   status = 'queued'`; trifft die Bedingung nicht (mehr) zu, `Conflict` bzw. `NotFound`
   werfen und im Handler als 409/404 beantworten. Ein Ereignis (`events`) für die Änderung
   ist erwünscht.
4. Antwort bei Erfolg `(200, task_out(task))` mit den neuen Abhängigkeiten.

## Randfälle

- Zyklus über drei Aufgaben (c → a → b → c).
- Leere Liste ist erlaubt (Abhängigkeiten entfernen).
- Status hat sich zwischen Prüfung und Speichern geändert → 409, nichts geändert.

## Akzeptanzkriterien

- Bestehende Tests bestehen; neue Tests für Erfolg, Zyklen, Raute, alle Fehlerfälle und
  Persistenz.
