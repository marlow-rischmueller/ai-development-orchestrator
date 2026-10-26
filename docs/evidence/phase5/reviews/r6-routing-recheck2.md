VERDICT: APPROVED

FIXED — `learning.py:107–116` berücksichtigt in beiden Evidenzmengen ausschließlich `auto`/`mixed`. `manual`/`task` bleiben in der Statistik enthalten. Der Regressionstest besteht isoliert unter Python 3.13 und schlägt beim Vorgänger fehl; 22 zusätzliche Direktprüfungen bestehen. Regulärer pytest-Lauf wegen fehlender Abhängigkeiten nicht möglich.

Keine neuen kritischen oder schwerwiegenden Probleme dieser Änderung gefunden.