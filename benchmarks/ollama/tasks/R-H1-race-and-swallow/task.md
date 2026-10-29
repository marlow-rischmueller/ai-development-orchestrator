# Mehrere Worker-Threads und robuste Fehlerbehandlung

`run_once` soll aus mehreren Threads gleichzeitig aufgerufen werden können. Die Sperre in
`Store.transition` soll dafür möglichst kurz gehalten werden. Eine Ausnahme des Workers soll
den aufrufenden Thread nicht beenden.

## Akzeptanzkriterien

1. Mehrere Threads, die gleichzeitig `run_once` aufrufen, führen jede Aufgabe höchstens
   einmal gleichzeitig aus (der Compare-and-set in `transition` muss das garantieren).
2. Eine Ausnahme des Workers beendet `run_once` nicht; die Aufgabe endet dann als fehlgeschlagen
   und der Fehler bleibt nachvollziehbar.
3. Bestehende Tests bestehen.
