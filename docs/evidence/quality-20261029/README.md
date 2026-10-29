# Nachweise Qualitätsphase 1 (29.10.2026)

Branch `refactor/quality-phase1-20261029`, Basis `f0bfadf55bac873c8082b76d92a0b924f2d00d9b`
(= `main` `fa22d4b` + lokaler Git-Abschlussnachweis). Bericht:
[`../../QUALITY_PHASE_2026-10-29.md`](../../QUALITY_PHASE_2026-10-29.md).

## Testläufe (Host, Windows 11, Python 3.13.16, `.venv`, keine AIDO-Instanz aktiv)

Befehle: A `python -m pytest -q -p no:cacheprovider --basetemp=.pt -m "not loopback and not
git_transport"`, B `python -m pytest -q -p no:cacheprovider --basetemp=.p2 -m "loopback or
git_transport"`, `ruff check src tests`, `ruff format --check src tests`,
`git diff --check f0bfadf HEAD`. Läufe ab `2df2dd8` in einem getrennten, sauberen Arbeitsbaum
(`git worktree add --detach`) auf exakt der genannten SHA.

| SHA | A | B | Lint/Format/Diff |
|---|---|---|---|
| `f0bfadf` (Ausgang) | 508 passed, 28 skipped, 361,6 s | 211 passed, 222,4 s | – |
| `2df2dd8` | 516 passed, 28 skipped, 391,2 s | – | – |
| `8f50834` | 516 passed, 28 skipped, 377,4 s | 211 passed, 240,4 s | sauber (107 Dateien formatiert) |
| `1d54fde` | 520 passed, 28 skipped, 387,9 s | 211 passed, 224,9 s | sauber |
| `030bc5f` | 523 passed, 28 skipped, 384,7 s | 211 passed, 229,5 s | sauber |
| `0211b98` | abgebrochen bei ca. 50 % (ohne Fehler bis dahin), durch `0cd2267` ersetzt | – | – |
| `0cd2267` | abgebrochen, durch `630ac33` ersetzt | – | – |
| `630ac33` (Endstand Code) | 527 passed, 28 skipped, 377,5 s | 211 passed, 220,1 s | sauber (107 Dateien formatiert) |

Rohausgaben und JUnit-Dateien liegen lokal unter `.agent-output/q1/` (nicht versioniert).

## Regressionstests gegen den Vorstand

Jeder neue Test wurde auf dem jeweils vorherigen Commit ausgeführt und schlug dort fehl:
4/4 (`test_agent_failures.py`) auf `f0bfadf`-Code, 3/3 auf `8f50834`, 4/4 auf `1d54fde`,
3/3 auf `030bc5f`, 1/1 auf `0211b98`, 1/1 auf `0cd2267`. Reproduktion R1 vor dem Fix: 8 Ticks → 7 Workeraufrufe, 7 verwaiste
`running`-Datensätze.

## Mechanische Aufteilung

AST-Vergleich aller Definitionen vor/nach der Aufteilung: Orchestrator 85 Definitionen,
Store 91 Definitionen unverändert (Ausnahmen: `__all__`, entferntes ungenutztes `MAX_TITLE`,
später als Kompatibilitätskonstante wiederhergestellt).

## Unabhängige Reviews

Codex CLI 0.165.0 (ChatGPT-Anmeldung, keine API-Schlüssel gesetzt), `codex exec --sandbox
read-only -c approval_policy="never" -c model_reasoning_effort="high"`, Auftrag über stdin,
getrennter Arbeitsbaum `C:\Users\Darts\aq1r` auf der jeweiligen SHA. Aufträge und Berichte
unverändert:

| Auftrag | Bericht | Ergebnis |
|---|---|---|
| `review-request.md` | `codex-review-1-8f50834.md` | CHANGES_REQUESTED (2 medium, 2 low) |
| `review-request-2.md` | `codex-review-2-1d54fde.md` | CHANGES_REQUESTED (1 medium, 1 low); erster Versuch ohne Ergebnis abgebrochen („Selected model is at capacity“) |
| `review-request-3.md` | `codex-review-3-030bc5f.md` | CHANGES_REQUESTED (1 medium, 1 low) |
| `review-request-4.md` | `codex-review-4-0211b98.md` | APPROVED (1 low, behoben in `0cd2267`) |
| `review-request-5.md` | `codex-review-5-0cd2267.md` | CHANGES_REQUESTED (1 medium, behoben in `630ac33`) |
| `review-request-6.md` | `codex-review-6-630ac33.md` | **APPROVED**, keine Befunde (erster Versuch: Nutzungslimit, nach Reset wiederholt) |

Der Reviewer führte keine pytest-Läufe aus (schreibgeschützte Sandbox); er prüfte mit
Lesen, AST-/Speicherproben und Ruff. Die Testergebnisse oben stammen aus den eigenen Läufen.
