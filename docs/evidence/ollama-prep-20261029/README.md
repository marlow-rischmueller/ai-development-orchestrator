# Nachweise Ollama-Vorbereitung (Phase 2, 29.10.2026)

Branch `prep/ollama-phase2-20261029`: `4c5b44b` (Vorbereitung) auf Phase 1 `0211b98`,
Merge des Phase-1-Endstands `df3e12f` (`3a45100`), danach nur Korrekturen am Benchmark-Werkzeug
und an `docs/ollama/`. **Kein Produktcode für Ollama, keine Modellaufrufe, keine
Messergebnisse.** Inhalt: [`../../ollama/README.md`](../../ollama/README.md).

## Unabhängige Reviews (Codex CLI 0.165, `codex exec --sandbox read-only`, getrennter Arbeitsbaum)

| Auftrag | Bericht | Ergebnis | Behandlung |
|---|---|---|---|
| `review-request-1.md` | `codex-review-1-4c5b44b.md` | CHANGES_REQUESTED: 1 high, 10 medium, 1 low | alle behoben in `5384df9` |
| `review-request-2.md` | `codex-review-2-5384df9.md` | CHANGES_REQUESTED: 1 high, 3 medium, 1 low | behoben in `4859fa7` |
| `review-request-3.md` | `codex-review-3-4859fa7.md` | CHANGES_REQUESTED: 1 high, 3 medium | behoben in `9e63f9c` |
| `review-request-4.md` | `codex-review-4-9e63f9c.md` | CHANGES_REQUESTED: 1 medium (alle früheren bestätigt behoben) | behoben in `06b5947` |
| `review-request-5.md` | `codex-review-5-06b5947.md` | **APPROVED** (1 low: Formatierung), kein früherer Befund offen | low behoben in `25fafcf` (nur eine Leerzeile) |

Die „high“-Befunde betrafen ausschließlich das Benchmark-Werkzeug (Ausführung und Auswertung
modellgeschriebenen Codes), nicht das AIDO-Produkt: Modellcode läuft jetzt nur in AIDOs
nachgewiesener Sandbox, beide Test-Arbeitsbereiche werden vor jeder Ausführung vollständig
vorbereitet, und der Host liest danach keine Datei mehr aus dem Arbeitsbereich.

## Tests (Host, Windows 11, Python 3.13.16, getrennter Arbeitsbaum, keine AIDO-Instanz)

| SHA | A | B | Ruff / Format / diff-check |
|---|---|---|---|
| `71e4898` (vor den Korrekturen) | 557 passed, 28 skipped | 211 passed | sauber |
| `9e63f9c` | 576 passed, 29 skipped | 211 passed | sauber |
| `06b5947` | 577 passed, 29 skipped | 211 passed | Ruff/diff-check sauber; Format: 1 Datei (Leerzeile) |
| `25fafcf` (**Endstand**, nur diese Leerzeile entfernt) | wie `06b5947` | wie `06b5947` | Format 119 Dateien sauber, Ruff sauber |

Der zusätzliche Übersprungene ist der Symlink-Test des Edit-Protokolls (auf diesem Rechner
ohne Symlink-Recht nicht ausführbar). Benchmark-Selbsttests: 50 passed, 1 skipped.

## Sandbox-Befund (offen, nicht behoben)

Ein Prüflauf von `aidobench`s Sandbox-Pfad zeigte: **AIDOs eigene Sandbox-Verifikation
schlägt auf diesem Rechner mit der installierten Codex CLI 0.165.0 fehl** (`windows sandbox
failed: elevated Windows sandbox requires effective ':root' read access`), mit und ohne die
konfigurierte Git-Lesewurzel. AIDO verhält sich dabei sicher (isolierte Runs und die
Benchmark-Bewertung werden verweigert). Ob die Ursache die neue Codex-Version oder die
Umgebung dieser Sitzung ist, wurde nicht geklärt; eine Anpassung des Sandbox-Profils ist
sicherheitsrelevant und braucht eine eigene Freigabe. Vor dem Messtag zu klären.
