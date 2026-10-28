# Aktueller Arbeitsstand: Update-Koordination (28.10.2026)

Neuer Branch `fix/update-write-coordination` auf verifiziertem `49af1fb`. Die beiden
Major-Risiken werden durch gemeinsame OS-Operationssperren, eine dauerhafte Datenbarriere
und Generationserkennung behoben. Technische Begründung, Testarten, Einführungsvoraussetzungen
und Reviewstatus: `docs/evidence/phase5/coordination/README.md` (ab Repositorywurzel).
Produktstand `3bef448` unabhängig freigegeben (R2: APPROVED; A/B/F1/F2 FIXED).
`e357032` ergänzt ausschließlich einen unabhängig geprüften Datumstest-Fix und Nachweise.
Abschließende vollständige Suite auf `e357032`: **674 passed, 28 skipped**, 601,24 s.
Bereit für separate Git-Konsolidierung; danach ausschließlich Dokumentationsabschluss.
Keine Änderung an main, kein Merge/Push/Release und keine Git-Bereinigung.

Die nachfolgenden Abschnitte dokumentieren den historischen Abschlussstand vor dieser Korrektur.

---

# Session handoff – expansion phase 5 close-out (2026-10-27)

Read first, then `CLAUDE.md`, `IMPLEMENTATION_CHECKPOINT.md`, `docs/evidence/phase5/README.md`,
`docs/UPDATER.md`, `docs/SELF_DEVELOPMENT.md`, `docs/ARCHITECTURE.md` (phase 5 section),
`docs/SECURITY.md` (items 17-20). Requirements:
`docs/AIDO_Ausbauphase_5_Selbstentwicklung_Modellwahl_Updater_2026-10-26.md`.

## Git state

- Close-out branch `fix/phase5-closeout` (from `feat/phase5-routing-updater` @ `10fc9e3`), pushed;
  not merged anywhere. `feat/phase5-routing-updater` unchanged at `10fc9e3`. `main` untouched.
- Self-development result: `aido/integration/20261026-183155-33b2` (`807fa8b`, German timeline
  titles for `routing_rule_changed`/`review_incomplete`), created by the stable AIDO - kept
  unchanged; the user decides about taking it over.

## Local setups outside the repository

- Stable AIDO: `C:\Users\Darts\AIDO-stable` (launcher, `versions/dev-8e9fd38017`), data
  `C:\Users\Darts\AIDO-stable-home` (port 8780, real agents allowed, test commands with
  `{aido_python}`). Started with `AIDO_HOME=<data> python launcher.py`; currently stopped. Its
  launcher predates the launch token and launcher lock (see `docs/UPDATER.md`, limits).
- Updater E2E sandbox: `C:\aidoupd` (throw-away).

## Deliberate decisions – do not redo without new evidence

- Provider per role is the user's; automatic choice only of model/effort; no AI router.
- Learning only from real runs with automatic choices; reviewers/planner are not lowered by learning.
- A review approval needs AIDO's complete coverage record and the reviewer's explicit statement.
- Updater: side-by-side versions + stdlib launcher; trust = annotated v-tag on main with a
  release-gate record; no killing by stored pid; a server runs only with the launch token
  recorded in install.json; one launcher per installation; when in doubt about install.json the
  launcher starts nothing (exit 3) rather than risking a later restore over new work.
- Shell pitfall: never put backslashes into Bash heredoc Python edits; use script files or Edit.
- Never run the suite with a long `--basetemp` (Windows path length breaks environment B).

## Open points

- Overall review not approved: two major edge cases (in-flight write request before the
  protective state; standalone `aido scheduler` ignores the update lock). Next step if wanted: a
  cross-process data-protection lock in the data folder checked by every writer (web API,
  CLI scheduler) and set/cleared with the launcher's switch - then one targeted re-review.
- See "Offen / bekannte Einschränkungen" in `docs/evidence/phase5/README.md`.
- Release tags for AIDO do not exist yet (`aido release-gates --tag` is a user decision), as is the
  merge into `main` (via a reviewed PR) and taking over the self-development integration branch.
