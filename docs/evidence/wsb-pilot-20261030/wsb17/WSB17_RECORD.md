# WSB17 – Codex-Gate-Review, Korrekturen, Live-Nachweise auf `2459f5e` (03.11.2026)

Branch `feat/windows-sandbox-pilot-20261030`, lokal. `main` = `fa22d4b` unverändert.
Nutzerfreigabe dieser Sitzung (03.11.2026): RTX-PC/Ollama, Codex-Reviews, Sandbox-Nachweise
und – nur nach erfüllten Gates §4.1 – Ausführung der 24 gespeicherten Antworten.

## 1. Codex-Gate-Review WSB16-CODEX (auf `a2eecd1`, Code `8b4b5b4`)

Codex CLI 0.166.0, `codex exec -s read-only --ephemeral -C C:\Users\Darts\Projects\aw16c`
(detached, sauber vorher/nachher), 10:59–11:11 UTC, exit 0. Auftrag
[review-request-WSB16-CODEX.md](../wsb13/review-request-WSB16-CODEX.md), Bericht wörtlich
[codex-review-WSB16-CODEX-a2eecd1.md](../wsb13/codex-review-WSB16-CODEX-a2eecd1.md).

**CHANGES_REQUESTED**, `CONTEXT_COMPLETE: true`; WSB16-1, SUB-1…3 FIXED, SUB-4 PARTIALLY
(→ WSB17-3). `SUFFICIENT_FOR_REFERENCE_TRIAL: yes, conditionally`;
`SUFFICIENT_FOR_24_STORED_ANSWERS: no` (WSB17-1/2 zuerst, dann neues unabhängiges Review).

| Id | Schwere | Befund (Autor bestätigt) | Korrektur in `2459f5e` |
|---|---|---|---|
| WSB17-1 | medium | Sandbox-Exklusivität nicht atomar: zweite Sandbox nach `any_running()` möglich; `start()` akzeptierte nicht leeren Schnappschuss; parallele Treiber ohne Journal-Exklusivität | `wsb.ExclusiveLock` (systemweite OS-Bytebereichssperre auf offenem Handle, Datei wird nie gelöscht) in `wsb_pilot.pilot` und um `run_series` (Journal-Aufnahme + ganze Serie); `run_staged` verweigert nicht leeren Schnappschuss direkt vor dem Start; `WindowsSandboxLauncher.start` → `StartRefused` (nichts gestartet, nichts gestoppt, `busy`, nie settled). Grenze offengelegt: von Hand geöffnete, nicht kooperierende Sandboxen nur best effort (TOCTOU zwischen letztem `wsb list` und `wsb start`) |
| WSB17-2 | medium | Protokollfehler (kein JSON, `{}`, `edits: null`) fielen mit Referenzzahl aus dem Nenner (`unscored`) | Plausibilität nur, wo verdeckte Tests liefen, und nur für behauptete Erfolge; Protokollfehler und unplausible Fehlschläge sind gewertete Fehlschläge |
| WSB17-3 | low | CLI-Export schrieb Antwortdateien vor exklusivem Anlegen des Manifests | Manifest wird zuerst exklusiv reserviert; bei Fehlschlag nur die eigene leere Reservierung entfernt |
| WSB17-4 | low | Ausgaben ohne `accepted=false` und Fälschungshinweis | `DISCLOSURE` (`trust`, `provisional`, `accepted=false`, `limitation`) in `run`- und `summary`-Ausgabe |

Bestandstest `test_ambiguous_start_owns_only_the_new_sandbox` angepasst (prüfte genau den jetzt
verbotenen Start neben fremder Sandbox); die Zuordnungsprüfung von `_reconcile` blieb erhalten.

## 2. Tests (Windows 11, `.venv` Python 3.13.16)

- `7d579f0` (Auswertemodul): Suite A **1300 passed / 33 skipped / 214 deselected** (12:43 min,
  Worktree `aw17a`).
- `2459f5e`: Suite A **1310 passed / 33 skipped / 214 deselected** (12:11 min, Worktree
  `aw17s`); WSB-/Treiber-/Kampagnen-/Auswertedateien 530 passed / 3 skipped; Ruff, Format
  (155 Dateien), `git diff --check` sauber. Worktree-Code wird über `pythonpath` vor der
  Editable-`.pth` geladen (geprüft).
- Gegenprobe: **12/12** neue bzw. geänderte Tests scheitern an `7d579f0`.
- Suite B nicht ausgeführt (keine `loopback`/`git_transport`-Tests berührt).

## 3. Nachprüfung WSB17-CODEX – nicht zustande gekommen

Auftrag `C:\Users\Darts\Projects\AIDO-Reviews\WSB17-CODEX_20261103\review-request-WSB17-CODEX.md`;
Lauf 11:25–11:26 UTC brach mit **„You've hit your usage limit … try again at Nov 4th, 2026
5:56 PM“** ab. Kein Ergebnis, nicht wiederholt (Nutzerregel §6.1). Stattdessen externes Paket
**WSB17-EXT** (s. Handoff) und eine interne Claude-Prüfung (kein Ersatz).

## 4. Live-Nachweise auf `2459f5e` (nur vertrauenswürdiger Code)

Worktree `C:\Users\Darts\Projects\aw17c` (detached `2459f5e`, sauber), `PYTHONPATH` auf dessen
`src` (Modulpfad geprüft). Pilot-Wurzel `%LOCALAPPDATA%\AIDO-WSB-Pilot`, Werkzeug-Digest
`02561fb3…` = Manifest (vorher ausdrücklich geprüft). Keine AIDO-Instanz, keine andere Sandbox.
Berichte (nicht in Git): `C:\Users\Darts\Projects\AIDO-Pilot\live-2459f5e\`.

| # | Schritt | Starts | Ergebnis |
|---|---|---|---|
| 0 | `check` | 0 | bestanden, `running_sandbox: false` |
| 1 | 8 Standardfälle (11:38–11:47) | 8 | **8/8 wie erwartet**; jeder Lauf `stopped`, `client_ended`, `cleanup_complete` = true, `io_stalled` = false; Canaries unverändert, keine Listener-Verbindung; `forged-valid` = bekannte Grenze; Bericht `20261103-113825` |
| 2 | Abbruch + Strg+C (`wsb9-live-plan/wsb_cancel_live.py`, 11:47–11:52) | 2 | beide `cancelled`, gestoppt, Client beendet, unabhängiges Ruhefenster je 21,5 s verifiziert, `all_as_expected: true` |
| 3 | Oplock-Probe WSB13-2 (11:52–11:53) | 1 | **`oplock_probe_inconclusive`**: Gast erhält auf der Ausgabefreigabe **kein** Batch-Oplock (`FSCTL_REQUEST_BATCH_OPLOCK` → Fehler 1); Lauf `completed`, gestoppt, settled. Dieser Blockadeweg ist im Gast nicht verfügbar; WSB13-2 bleibt als offengelegte Restgrenze (kein harter Timeout nativer Aufrufe behauptet) |
| 4 | Referenz-Probelauf über den Treiber (11:54–11:58) | 6 | 3 Suite-Referenzen (`W-E1-slugify`, `W-E2-duration-bug`, `W2-E1-config-env`) **alle `passed`, plausibel** (11/11, 14/14, 18/18), 6 `sandbox_end` settled, `halted=false`, Journal vollständig, `git_head` `2459f5e`, Code-Digest `62d2550c…` |

`wsb list` nach jedem Schritt leer. Insgesamt 17 Sandbox-Starts, alle mit verifiziertem Stopp.

## 5. Interne Claude-Prüfung von `2459f5e` und Korrektur `c8190be`

Claude-Subagent (Sonnet, mittlerer Aufwand, read-only, Worktree `aw17c`): **APPROVE** ohne
kritische/hohe Befunde; Tests dort 224 passed / 2 skipped. Kein Ersatz für ein unabhängiges
externes Review. Befunde:

| Id | Schwere | Befund | Stand |
|---|---|---|---|
| SUB-M1 | medium | `expected_hidden_total` optional: ohne Referenzzahl würde ein gefälschter Erfolg ganz ohne Zählprüfung gezählt | **behoben `c8190be`**: `run_series` verweigert die Ausführung ohne Referenzzahl für jede Aufgabe |
| SUB-L1 | low | CLI-Export ließ bei anderen Ausnahmen/Unterbrechung eine leere Manifest-Reservierung zurück | **behoben `c8190be`** (`finally`) |
| SUB-L2 | low | Text-Screening trivial umgehbar; nur Hinweis | dokumentiert (so ausgewiesen) |
| SUB-L3 | low | fremde Sandbox zwischen letzter Prüfung und `wsb start` würde als „neu“ gestoppt (vorbestehend) | dokumentierte Grenze (nicht kooperierende Sandboxen) |

Gegenprobe: beide neuen Tests scheitern an `2459f5e`. `c8190be`: WSB-/Treiber-/Kampagnen-/
Auswertedateien **532 passed / 3 skipped**; Suite A **1312 passed / 33 skipped / 214 deselected** (12:06 min, Worktree `aw18`). Referenz-Probelauf auf
`c8190be` wiederholt (12:03–12:07 UTC, Worktree `aw18`): 3/3 `passed`, plausibel, 6/6
`sandbox_end` settled, `git_head` `c8190be`, Code-Digest `46e8b2c5…`, Werkzeuge `02561fb3…`.
Die Schritte 1–3 liefen auf `2459f5e`; `c8190be` ändert keinen Lebenszyklus-Code (nur eine
Vorbedingung in `run_series` und den CLI-Export).

## 6. Gate-Stand für die 24 (+23) gespeicherten Antworten

| Bedingung (Nutzer §4.1) | Stand |
|---|---|
| keine offenen kritischen/hohen/mittleren Befunde | WSB17-1/2 und SUB-M1 behoben, **unabhängig nicht bestätigt** |
| unabhängige Prüfung der aktuellen Implementierung | **offen** – Codex-Limit; Paket WSB17-EXT vorbereitet |
| Windows-Tests + Live-Nachweise | erfüllt (Abschnitte 2 und 4) |
| geprüfter Treiber, SHA-Bindung, Stoppnachweis | Code/Tests/Referenzlauf an `c8190be` gebunden (Schritte 1–3 an `2459f5e`); Review fehlt |

**Ergebnis: keine Modellantwort ausgeführt.** Ausführung erst nach freigebendem Ergebnis
(`REVIEW_RESULT_WSB17-EXT.md` ohne offene kritische/hohe/mittlere Befunde) bzw. nach einer
erneuten Codex-Runde ab 04.11.2026 17:56.

## 7. Externes Paket WSB17-EXT

`C:\Users\Darts\Projects\AIDO-Reviews\WSB17-EXT_20261103\AIDO_review_WSB17-EXT_49d399f.zip`, sha256 `ae6dda108b775ef4f28214a18426358485883af4dea8d71920a5b9b949c6f207`, REVIEWED_SHA `49d399f` (Code `c8190be`), 413 Dateien, Manifest geprüft, Datenschutz-Scan ohne echten Treffer (einziger Treffer: Redaktions-Regex in `agents/process.py`). Auftrag `REVIEW_TASK_WSB17-EXT.md` daneben; Ergebnis als `REVIEW_RESULT_WSB17-EXT.md` dorthin. Ein vorbereitetes Paket ist keine bestandene Prüfung.
