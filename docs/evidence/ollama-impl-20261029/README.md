# Nachweise Ollama-Integration (29.10.2026)

Branch `feat/ollama-integration-20261029`, Basis `8b1fdf5`. Status und Testläufe:
[`../../ollama/IMPLEMENTATION_STATUS.md`](../../ollama/IMPLEMENTATION_STATUS.md).

## Unabhängige Reviews (Codex CLI 0.165, `codex exec --sandbox read-only`, getrennter Worktree)

| Auftrag | Bericht | Ergebnis | Behandlung |
|---|---|---|---|
| `review-request-1.md` | `codex-review-1-29d4ada.md` | CHANGES_REQUESTED: 5 high, 9 medium | alle bearbeitet in `72b0c03` |
| `review-request-2.md` | `codex-review-2-72b0c03.md` | CHANGES_REQUESTED: 7/14 behoben, 7 teilweise; neu: 1 high, 7 medium (R2-1…R2-8) | bearbeitet im Folgecommit (siehe Statusdatei) |
| `review-request-3.md` | `codex-review-3-7500706.md` | CHANGES_REQUESTED: R2-1 high (teilweise), R2-5, R2-6, R3-1 medium | `606ab85` |
| `review-request-4.md` | `codex-review-4-606ab85.md` | CHANGES_REQUESTED: R2-1 high (teilweise), R4-1 medium | `f9284ec` |
| `review-request-5.md` | `codex-review-5-f9284ec.md` | CHANGES_REQUESTED: R2-1 high (teilweise), R4-1, R5-1 medium | `de7056d` |
| `review-request-6.md` | `codex-review-6-de7056d.md` | CHANGES_REQUESTED: R4-1, R5-1 behoben; R2-1 (`@set`), R6-1 (Kleinbuchstaben/Gruppierung) | Folgecommit: Werte werden vor dem Senden entfernt statt Aufruf verweigert |
| `review-request-7.md` | `codex-review-7-fb5c35f.md` | CHANGES_REQUESTED: R6-1 behoben; R2-1 (Punkte, YAML-Blöcke), R7-1 (escapte Anführungszeichen) | Folgecommit: Rest der Zeile wird entfernt (erster Lauf brach mit „model at capacity“ ab und wurde wiederholt) |
| `review-request-8.md` | `codex-review-8-96c081c.md` | CHANGES_REQUESTED: R7-1 behoben; R8-1 (PWD/Suffixe), R8-2 (Wert in Folgezeile), R8-3 (Diff-Präfixe), R8-4 (offene Anführungszeichen/Klammern) | Folgecommit: Fortsetzungs-Parser (Anführungszeichen, Klammertiefe, YAML/Einrückung mit Diff-Markern) |
| `review-request-9.md` | `codex-review-9-4c91fad.md` | CHANGES_REQUESTED: R8-1, R8-3 behoben; R9-1 (ID/RESET-Ausnahmen), R9-2 (r/f-Präfixe, PowerShell-Here-Strings), R9-3 (YAML-Kommentar); sonst kein Blocker | Folgecommit: Ausnahmen nur als Suffix, Präfixe/Here-Strings/C#, JWT, ENV/CLI/.netrc-Formen |
| `review-request-10.md` | `codex-review-10-8d7ce13.md` | CHANGES_REQUESTED: R8-2, R9-3 behoben; R10-1 (Plural-Namen), R10-2 (C#-Verbatim), R10-3 (indizierte Zuweisung), R10-4 (.netrc default); sonst kein Blocker | Folgecommit |
| `review-request-11.md` | `codex-review-11-2da2b3f.md` | CHANGES_REQUESTED: R8-4, R9-2, R10-2 behoben; R11-1 (Token-Sammlungen), R11-2 (Leerzeichen in Index-Klammern), R11-3 (.netrc account); sonst kein Blocker (erster Start scheiterte am Codex-Abo-Limit, nach Reset wiederholt) | Folgecommit |
| `review-request-12.md` | `codex-review-12-5ebe7b7.md` | CHANGES_REQUESTED: R10-1, R10-3, R10-4, R11-1…R11-3 behoben; R12-1 (Token-Ausnahme), R12-2 (YAML-Anker/-Tags), R12-3 (XML-Felder); sonst kein Blocker | Folgecommit |
| `review-request-13.md` | `codex-review-13-5e11314.md` | CHANGES_REQUESTED: R9-1, R12-1 behoben; R13-1 (YAML-Eigenschaften vor Anführungszeichen), R13-2 (XML-Attributreihenfolge/mehrzeilige Tags); sonst kein Blocker | Folgecommit: XML-Durchgang über den ganzen Text |
| `review-request-14.md` | `codex-review-14-03c0700.md` | CHANGES_REQUESTED: R12-2, R13-1 behoben; R14-1 (XML-Tag-Grenzen), R14-2 (Kindwerte/unvollständige Ausschnitte), R14-3 (YAML ''); sonst kein Blocker | Folgecommit |
| `review-request-15.md` | – | auf Nutzerentscheidung abgebrochen (Option b: Zugangsdatenschutz als dokumentierte Best-Effort-Sicherung) | keine formale Freigabe |

In beiden Berichten wurden nachträglich nur Leerzeichen am Zeilenende entfernt
(`git diff --check`); der Inhalt ist unverändert.

Hinweis: Der vollständige B-Lauf auf `72b0c03` (2 Fehlschläge beim Start echter Server) lief
teilweise während Quelländerungen im selben Arbeitsbaum und ist deshalb **kein gültiger
Nachweis**; er wird auf dem Folgestand wiederholt.
