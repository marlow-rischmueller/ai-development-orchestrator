# Keine hängenden Aufgaben nach Worker-Ausnahmen

Wirft der Worker eine Ausnahme, bleibt die Aufgabe heute für immer `RUNNING`.

## Akzeptanzkriterien

1. Wirft der Worker (auch `KeyboardInterrupt`), wird die Aufgabe `FAILED`, bevor die Ausnahme
   unverändert an den Aufrufer weitergegeben wird.
2. Der Statuswechsel läuft über `Store.transition` (Compare-and-set).
3. Das Verhalten ohne Ausnahme bleibt unverändert; Tests decken beide Ausnahmearten ab.
