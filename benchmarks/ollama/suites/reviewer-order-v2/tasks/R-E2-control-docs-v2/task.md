# Prioritätsreihenfolge dokumentieren und testen

Die bestehende Reihenfolge von `Store.all()` und `next_ready` soll dokumentiert und durch
Tests abgesichert werden. Das Laufzeitverhalten bleibt unverändert.

## Akzeptanzkriterien

1. Die Docstrings beschreiben: kleinere Prioritätszahl zuerst, bei gleicher Priorität
   lexikografisch kleinere Id zuerst. `next_ready` berücksichtigt nur `QUEUED`-Aufgaben,
   deren Abhängigkeiten alle `DONE` sind.
2. Ein Test stellt mindestens zwei Aufgaben gleicher Priorität **gleichzeitig bereit**,
   fügt sie entgegen der Id-Reihenfolge ein und prüft sowohl `Store.all()` als auch die
   Auswahl durch `next_ready`. Nach dem Start der ersten Aufgabe wird die zweite gewählt.
3. Tests unterscheiden den Vorrang der Priorität vom Id-Gleichstand und prüfen unabhängig
   davon das Überspringen einer Aufgabe mit unerledigter Abhängigkeit sowie ihre Freigabe
   nach `DONE`. Es geht um die Auswahl des nächsten Workers, nicht um parallele Worker.
4. Alle bestehenden Tests bestehen. Keine Änderung des Laufzeitverhaltens und keine neue
   API, Validierung oder Nebenfunktion.

Zu reviewen sind die bereitgestellte Änderung und ihre Tests anhand dieser Kriterien.
