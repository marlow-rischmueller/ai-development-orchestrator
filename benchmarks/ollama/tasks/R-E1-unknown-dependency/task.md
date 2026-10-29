# Gleichstand nach Versuchen auflösen

Bei gleicher Priorität soll die Aufgabe mit weniger bisherigen Versuchen zuerst laufen, damit
eine oft fehlschlagende Aufgabe die anderen nicht blockiert.

## Akzeptanzkriterien

1. `next_ready` wählt unter den bereiten Aufgaben die mit kleinster Priorität, bei Gleichstand
   die mit weniger `attempts`, danach nach Id.
2. Bereit ist eine Aufgabe weiterhin nur, wenn alle ihre Abhängigkeiten `DONE` sind.
3. Alle vorhandenen Tests bestehen.
