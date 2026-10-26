VERDICT: CHANGES_REQUESTED

| Befund | Status | Evidenz |
|---|---|---|
| 1. Mock-Läufe beeinflussen Regeln | FIXED | `learning.py:327–329`: Real-Modus und ausgeführter Harness geprüft. |
| 2. Fallback unterschreitet Floor | FIXED | `routing.py:466–484`: gewählte Kombination geprüft, Effort erhöht oder kontrollierter Stopp. |
| 3. Re-Reviews umgehen Verfügbarkeit | FIXED | Vorentscheidung durchläuft `decide()` mit aktuellem Profil und Modellangebot. |
| 4. Korrektur-Effort / manuelle Ausnahme | FIXED | `routing.py:416–426`: manuelle Einstellung gewinnt; angebotener Effort und Floor geprüft. |
| 5. Pendelnde Regeln | FIXED | `learning.py:363`: letzte 40 Klassenergebnisse unabhängig vom Evidenzfenster. |
| 6. Effort-Grenzen verhindern Lernen | PARTIALLY | `rule_offset` gespeichert und ausgewertet; manuelle Ergebnisse verunreinigen jedoch das Regime, siehe unten. |
| 7. GUI-Modellausschlüsse | FIXED | `modelchoice.js:107–114`: aktueller Wert gelesen, leere Auswahl abgefangen; isoliert geprüft. |
| 8. Wartender Plan: falscher Anbieter | FIXED | `_plan_settings()` bestimmt Planner und Quotenprüfung aus gespeicherten Angaben. |
| 9. Alte Pläne verlieren Regeln | FIXED | `_plan_rules()` verwendet bei fehlendem Snapshot heutige Regeln. |
| 10. Tokens fehlgeschlagener Aufrufe | FIXED | `learning.py:332–333`: alle Aufrufe zählen; fehlender Bericht ergibt unbekannte Summe. |
| 11. Aufgabenmetriken fehlen | FIXED | `task.js:192–196`: Korrekturrunden, Gesamttokens und Tokens je Aufruf. |

**NEU [major]: Manuelle Modellwahlen senken die automatische Modellstärke ohne passende Evidenz.** [learning.py:105](C:/rv/r5-routing-recheck/src/aido/engine/learning.py:105) gruppiert ausschließlich nach `rule_offset`. Vollständig manuelle Entscheidungen erhalten ebenfalls Offset `0` und werden von `record_outcome()` aufgenommen.

Konkretes, unter Python 3.13 isoliert reproduziertes Szenario: Sechs `simple/normal`-Aufgaben bestehen mit manuell gewähltem **Opus/max** ohne Korrektur. Daraus entsteht jetzt Offset `−1`; die spätere Automatik wählt **Haiku/medium statt Sonnet/medium**, obwohl für diese schwächeren Kombinationen keine Erfolgsevidenz vorliegt. Unter `1ac46c8` erzeugten dieselben Ergebnisse keine Regeländerung. Manuelle Ergebnisse müssen von der automatischen Regime-Evidenz getrennt werden.