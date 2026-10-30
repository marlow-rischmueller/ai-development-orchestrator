# Prüfnachweis vom 30.10.2026

Geprüfter Commit: **`5a82405684206e3543850ed6428393de06ec1494`**.
Branch: `codex/sandbox-reviewer-v2-20261030`.
Basis: `ee0f7c26b25a27413a0b48a82a4e7643e27c2ad2`.
Worktree: `C:\Users\Darts\Projects\AIDO\.worktrees\codex-sbv2`.

## Kontext

- Windows 11 Pro 26200.9711, PowerShell, Python **3.13.16** aus
  `C:\Users\Darts\Projects\AIDO\.venv\Scripts\python.exe` (bestehende venv).
- pytest/ruff liefen in der direkten Codex-Entwicklungsumgebung mit deren äußerer
  Sitzungssandbox. Die synthetischen Fixture-Unterprozesse verwenden `TrustedHostRunner`
  und dessen minimale Umgebung, **nicht** AIDOs verifiziertes Sandboxbackend.
- Keine realen Modellaufrufe, keine gespeicherten Modellantworten, keine Produktdaten.
  Die Tests laden explizite Repository-Fixtures und Referenzlösungen; Kampagnentests
  verwenden Fakes und temporäre Ergebnisordner.
- Keine komplette Produkt-Suite A/B, keine Laufzeit-/Releasefreigabe. Insbesondere ist
  dies kein nachgewiesener Sandboxlauf von A und kein B-Lauf bei gestoppten AIDO-Instanzen.

## Ergebnisse am committeten Stand

Mit `$py` ist hier ausschließlich der oben genannte bestehende Python-Interpreter gemeint.

| Befehl | Ergebnis |
|---|---|
| `$py -m pytest -q -rs -p no:cacheprovider --basetemp=.pt tests/test_ollama_reviewer_order_v2.py tests/test_ollama_benchmark.py tests/test_ollama_campaign.py` | **103 passed, 1 skipped, 1 warning in 84.88s**, Exit 0 |
| `$py -m ruff check .` | **All checks passed**, Exit 0 |
| `$py -m ruff format --check src tests` | **119 files already formatted**, Exit 0 |
| `$py docs/evidence/sandbox-20261030/fingerprint.py` | **35 files**, Digest `f10033aa4758c8a2589b2ea171f0aa6940201aa49f381b029a5897190dd2f1e5`, Exit 0 |
| `git diff --check ee0f7c2..HEAD` | keine Befunde, Exit 0 |
| `git diff --quiet ee0f7c2 -- src benchmarks/ollama/tasks benchmarks/ollama/fixtures benchmarks/ollama/aidobench pyproject.toml` | unverändert, Exit 0 |

Skip: `tests/test_ollama_benchmark.py:356`, Symlinks in dieser Umgebung nicht verfügbar.
Warning: bestehende `StarletteDeprecationWarning` zur Verwendung von `httpx` mit
`starlette.testclient`; keine Abhängigkeitsänderung vorgenommen.

Die Auswahl enthält **20 neue Tests** einschließlich neun parametrisierten Mutanten und
den bestehenden kompletten Benchmark-/Kampagnenregressionen. Ein früher Entwicklungsfehler
im neuen Prompt-Render-Aufruf wurde vor diesem Commit korrigiert; der obige Lauf ist die
erneute Prüfung des committeten Endstands.

Die normale Vorlage und die Referenzreparatur sind grün; falsche Freigaben des neuen
Gegenfalls werden abgewiesen. Alle neun verhaltensändernden Mutanten werden durch normale
Testfehler erkannt. Der historische Id-Mutant und der zusätzliche R-H3-Ausnahme-Mutant
bleiben unter ihren alten Tests grün: absichtlich als Auditnachweis festgehalten.

## Sandbox-Diagnose

[Startresultate](launch-result.json) gehören zum unveränderten AIDO-Backend der Basis;
[Skript](diagnose.py). Ausführung nach genehmigter Freigabe außerhalb der äußeren
Sitzungssandbox, Payload ausschließlich `print('AIDO_SAFE_LAUNCH_ONLY')` **unter dem engen
AIDO-Profil angefordert**. Beide Auswahlen zeigen auf dieselbe Desktop-CLI 0.166.0 und
scheitern mit Exit 1 / effektivem `:root`-Lesezugriff als Voraussetzung. Kein Marker und
keine Worker-Code-Ausführung, keine bestandenen Isolationproben.

SHA-256 der diagnostizierten `codex.exe`:
`9d563ee4e0441ff9d59d612013e0460ddf8e5709735c2d9f6b98b7ef8ca4eb42`.

## Review und verbleibende Freigabe

Eigenprüfung: Scope/Historienerhalt, AST-Gleichheit, positive/negative Referenzen,
Mutationstestwirksamkeit, Promptinhalt, Fingerprint und Dateidiff.
**Keine unabhängige Reviewfreigabe** dieses neuen Codes. Claude soll vor einer Übernahme
den exakten Bereich `ee0f7c2..5a82405` sowie seinen kombinierten Integrationsstand unabhängig
prüfen. Nachfolger mit ausschließlich Abschlussdokumentation erweitern diese Codeprüfung
nicht. Neue Modellmessungen und eine neue Sandbox bleiben gesonderte Nutzerentscheidungen.
