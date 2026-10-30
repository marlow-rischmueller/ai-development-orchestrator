# Übergabe an Claude und Nutzer: Sandbox und Reviewer-Korrektur

Stand: 30.10.2026. Beauftragte Vorbereitung abgeschlossen; unabhängig zu prüfen und noch
nicht in Claudes Entwicklungsbranch integriert. Keine neuen Modellmessungen.

## Git und Abgrenzung

- Tatsächlicher Start: sauberer Branch `feat/ollama-integration-20261029` bei
  **`ee0f7c26b25a27413a0b48a82a4e7643e27c2ad2`**.
- Eigener Branch: **`codex/sandbox-reviewer-v2-20261030`**.
- Eigener Worktree: **`C:\Users\Darts\Projects\AIDO\.worktrees\codex-sbv2`**.
- Commit A: **`c36d3f5316ae3f56e4a25ca1a0c0d66f912942d6`**, Sandbox-Untersuchung und
  harmlose Startdiagnose.
- Commit B / getesteter Code-Endstand: **`5a82405684206e3543850ed6428393de06ec1494`**,
  neue Reviewer-Kandidaten, Referenzen, Tests und Suite-Audit.
- Die Abschlussdokumentation folgt als eigener Nachfolgecommit. Exakten Dokumentations-Tip
  mit `git rev-parse codex/sandbox-reviewer-v2-20261030` ermitteln; er ändert keinen Testcode.
- `main` bei Beginn und letzter Prüfung unverändert
  `fa22d4be89d30c7c707658027b2d55105a87f775`; keine Pushes, Releases oder Branch-Löschungen.
  Bestehende Testworktrees und produktive AIDO-Daten blieben unangetastet.
- Währenddessen beobachtet: Claudes Hauptarbeitsbaum wechselte selbst auf
  `feat/ollama-local-workers-reviewers-20261030` bei `8f0d730` mit eigenen uncommitteten
  Runtime-Änderungen. Diese wurden weder übernommen noch verändert. Unser Ausgangspunkt
  bleibt bewusst der bestätigte `ee0f7c2`.

## Ergebnis A

Installierte und von AIDO hier gewählte CLI: **0.166.0**. Eine zusätzliche npm-Installation
0.164.0 liegt vor. Der bekannte Fehler besteht unter dem unveränderten AIDO-Profil weiter:
``elevated Windows sandbox requires effective `:root` read access``.
Der harmlose Payload startet nicht. Es gibt keinen neuen positiven Isolationsnachweis und
keinen Test der 24 gespeicherten Worker-Antworten.

[Technischer Bericht](SANDBOX_INVESTIGATION_2026-10-30.md) trennt lokale Nachweise,
Herstellerdokumentation und offene Annahmen. Verglichen werden bestehendes Backend/MXC,
Windows Sandbox, dedizierte Windows-/Linux-VM, WSL2, Container und separater Testrechner.
Empfohlen: **Datei-/Patch-Export und eine vorbereitete Windows-VM ohne Netzadapter** für
wiederholbare Pytest-Läufe. Windows Sandbox ist eine mögliche Pilotoption für die 24 Fälle.
Beides benötigt Nutzerentscheidung und positive/negative Grenzproben; keine Installation
oder Windows-/Firewalländerung wurde vorgenommen. Hostrunner für gespeicherten Modellcode
bleibt ausgeschlossen.

## Ergebnis B

Vorbereitete Suite **`reviewer-order-v2` / `1.1-prepared`**:

- **`R-E2-control-docs-v2`**: korrekte Kontrolle mit zwei gleichzeitig bereiten Aufgaben
  gleicher Priorität; umgekehrte Einfügereihenfolge, Store- und Scheduler-Prüfung,
  Prioritätsvorrang und getrennte Abhängigkeitsfälle.
- **`R-E2-negative-id-order-v2`**: gleicher korrekter Runtimecode, unwirksamer Id-Test.
  Eine Freigabe ist falsch; Pflichtbefund ist die konkrete Testlücke (medium genügt).
- Synthetische Referenzurteile und minimale Referenzreparatur enthalten. Neun gezielte
  Runtime-Mutanten scheitern; AST-Vergleich beweist ausschließlich Docstringänderungen.
- Historische Aufgabe, alle alten IDs und Ergebnisse, geteiltes Fixture und
  Kampagnenlogik unverändert. Die neuen Kandidaten werden explizit aus einem separaten
  Verzeichnis geladen; **noch kein Wechsel der aktiven Kampagnensuite**.

[Kandidaten/Integrationshinweise](../benchmarks/ollama/suites/reviewer-order-v2/README.md),
[Suite-Audit](ollama/REVIEWER_ORDER_V2_AUDIT_2026-10-30.md).
Zusätzlicher nachgewiesener Befund: R-H3 erkennt eine ersetzte Ausnahmeinstanz nicht.
Weitere begrenzte Abdeckungs-/Scoringbefunde stehen im Audit; keine nachträgliche Umdeutung
historischer Messungen.

## Tests und unabhängige Prüfung

Am **committeten `5a82405`**: **103 passed, 1 skipped** in **84.88 s**, darunter 20 neue
Tests. Skip wegen nicht verfügbarer Symlinks; eine bestehende Starlette/httpx-Warnung.
Ruff grün, Format **119 Dateien** unverändert formatiert, Diff-Check grün. Fingerprint
aller 35 Kandidaten-/Fixture-/historischen Kontroll-Dateien stimmt.

Exakte Befehle und Kontext: [Prüfnachweis](evidence/sandbox-20261030/TEST_RESULTS.md).
Direkte Entwicklungsumgebung mit äußerer Codex-Sitzungssandbox; synthetische Fixtures und
Referenzlösungen über `TrustedHostRunner`, keine gespeicherten Antworten. **Kein vollständiger
A/B-Produktlauf, kein nachgewiesener AIDO-Sandboxlauf.**
Eigenprüfung ist erfolgt; **unabhängige Reviewfreigabe offen**. Claude soll exakt
`ee0f7c2..5a82405` prüfen, anschließend den kombinierten Stand mit seinen Änderungen testen.

## Veränderte Dateien

Alle Änderungen sind neu angelegte Dateien außer den kurzen Verweisen am Anfang von
`IMPLEMENTATION_CHECKPOINT.md` und `docs/SESSION_HANDOFF.md` (nur im eigenen Branch).
Keine Änderung unter `src/`, am Root-`pyproject.toml`, am aktiven Harness oder den alten Tasks.

```text
benchmarks/ollama/suites/reviewer-order-v2/
  README.md, manifest.json, ruff.toml
  tasks/R-E2-control-docs-v2/
    task.json, task.md
    overlay/minitask/scheduler.py, overlay/minitask/store.py
    overlay/tests/test_order.py
    reference/expected_review.json, reference/known_defects.json
  tasks/R-E2-negative-id-order-v2/
    task.json, task.md
    overlay/minitask/scheduler.py, overlay/minitask/store.py
    overlay/tests/test_order.py
    reference/expected_review.json, reference/known_defects.json
    reference/fixed/tests/test_order.py
tests/test_ollama_reviewer_order_v2.py
docs/SANDBOX_INVESTIGATION_2026-10-30.md
docs/ollama/REVIEWER_ORDER_V2_AUDIT_2026-10-30.md
docs/evidence/sandbox-20261030/
  diagnose.py, launch-result.json
  fingerprint.py, candidate-inputs.json, TEST_RESULTS.md
docs/CODEX_SANDBOX_REVIEWER_V2_HANDOFF_2026-10-30.md
IMPLEMENTATION_CHECKPOINT.md
docs/SESSION_HANDOFF.md
```

Vollständige Git-Liste: `git diff --name-status ee0f7c2..codex/sandbox-reviewer-v2-20261030`.
Die lokale Ignore-Regel für `/.worktrees/` war bereits vorhanden und wurde nicht geändert.

## Nächste Schritte und offene Entscheidungen

1. Claude: beide Commits unabhängig prüfen; insbesondere neue Anforderungen versus
   bestehendes Verhalten, Referenzbefund, Mutanten, Promptkontext und weitere Auditbefunde.
2. Claude: kontrollierte Übernahme auf seinen eigenen Branch nach Review. Weil ausschließlich
   neue Benchmarkdateien hinzukommen, sind Runtime-Dateikonflikte nicht zu erwarten.
   Checkpoint/Handoff-Vorspänne beim Zusammenführen beider parallelen Sitzungen bewusst
   zusammenführen. Keine Integration nach `main` durch diesen Auftrag.
3. Aktive Suite separat versionieren und Kampagnenpaarung/Adaptive-Regeln, neue IDs und
   vollständigen Digest inklusive Fixture registrieren; keine alten Ledger-Fälle wiederholen
   oder PASS-Exporte als v2-Nachweis verwenden. Die neue lokale Ruff-Konfiguration gilt nur
   für synthetische Kandidatentests und unterdrückt dort ausschließlich S101.
4. Nutzer: neue Isolation auswählen. Vor gespeicherter Codeausführung Bereitstellung,
   Isolations-/Resetproben, Ressourcen und sichere Ergebnisrückgabe ausdrücklich klären.
5. Erst im später freigegebenen Messauftrag neue Ollama-Aufrufe ausführen. Hier wurden
   weder Abo-Modelle noch Ollama oder kostenpflichtige APIs aufgerufen.

Rücknahme: Diesen noch nicht integrierten Branch unverändert liegen lassen bzw. seine
Commits nicht übernehmen. Es wurden weder Zielbranches bewegt noch Benutzerdaten migriert;
ein Datenrestore ist nicht nötig. Bestehende Branches/Worktrees werden nicht gelöscht.
