# Parallele Worker mit Absturzwiederherstellung

minitask soll mehrere Aufgaben gleichzeitig in Threads ausführen. Jede Aufgabe darf nie doppelt laufen. Stürzt das Programm ab, sollen beim nächsten Start die unterbrochenen Aufgaben sicher wieder aufgenommen werden. Die Aufgaben haben Seiteneffekte, die nicht doppelt ausgeführt werden dürfen.
