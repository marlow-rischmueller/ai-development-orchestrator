# Prioritätsreihenfolge dokumentieren und testen

Die Reihenfolge von `Store.all()` und `next_ready` soll im Code dokumentiert und mit einem
Test abgesichert werden. Verhalten ändert sich nicht.

## Akzeptanzkriterien

1. Docstrings erklären die Reihenfolge (Priorität aufsteigend, dann Id).
2. Ein neuer Test prüft, dass bei gleicher Priorität die kleinere Id zuerst bereit ist und eine
   Aufgabe mit unerledigter Abhängigkeit übersprungen wird.
3. Kein geändertes Verhalten; alle Tests bestehen.
