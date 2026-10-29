# Abhängigkeitsgraph prüfen: Zyklen und unbekannte Abhängigkeiten

Aufgaben mit zyklischen oder unbekannten Abhängigkeiten werden heute nie bereit; niemand
merkt es. Der Store soll seine Aufgaben prüfen können.

## Akzeptanzkriterien

1. Neues Modul `minitask/graph.py` mit
   - `find_cycle(tasks: list[Task]) -> list[str] | None`: `None` ohne Zyklus, sonst die Ids
     eines Zyklus mit gleicher erster und letzter Id, z. B. `["a", "b", "a"]`; jede Id hängt
     von der nächsten ab. Selbstabhängigkeit ergibt `["a", "a"]`. Abhängigkeiten auf
     unbekannte Ids werden dabei ignoriert.
   - `unknown_dependencies(tasks) -> dict[str, list[str]]`: je Aufgabe mit unbekannten
     Abhängigkeiten deren Ids in der angegebenen Reihenfolge; Aufgaben ohne solche fehlen.
2. `Store.validate() -> None` wirft `ValueError` mit `"unknown dependency"` und den Ids, wenn
   eine Abhängigkeit unbekannt ist, sonst bei einem Zyklus `ValueError` mit `"cycle: "` und
   den Ids mit `" -> "` verbunden (z. B. `"cycle: a -> b -> a"`).
3. Laufzeit höchstens linear in Aufgaben plus Abhängigkeiten (keine Prüfung aller Pfade);
   1000 Aufgaben in einer Kette werden ohne Rekursionsfehler geprüft.
4. `next_ready` und die vorhandenen Tests bleiben unverändert gültig.
