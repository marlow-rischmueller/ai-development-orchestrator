# Session handoff – expansion phase 5 (2026-10-26 night)

Read first, then `CLAUDE.md`, `IMPLEMENTATION_CHECKPOINT.md`, `docs/evidence/phase5/README.md`,
`docs/UPDATER.md`, `docs/SELF_DEVELOPMENT.md`, `docs/ARCHITECTURE.md` (phase 5 section),
`docs/SECURITY.md` (items 17-20). Requirements:
`docs/AIDO_Ausbauphase_5_Selbstentwicklung_Modellwahl_Updater_2026-10-26.md`.

## Git state

- Work branch `feat/phase5-routing-updater`, pushed; not merged anywhere. `main` untouched.
- Self-development result: `aido/integration/20261026-183155-33b2` (`807fa8b`, German timeline
  titles for `routing_rule_changed`/`review_incomplete`), created by the stable AIDO - the user
  decides about taking it over.

## Local setups outside the repository

- Stable AIDO: `C:\Users\Darts\AIDO-stable` (launcher, `versions/dev-8e9fd38017`), data
  `C:\Users\Darts\AIDO-stable-home` (port 8780, real agents allowed, test commands with
  `{aido_python}`). Started with `AIDO_HOME=<data> python launcher.py`; currently stopped.
- Updater E2E sandbox: `C:\aidoupd` (throw-away).

## Deliberate decisions – do not redo without new evidence

- Provider per role is the user's; automatic choice only of model/effort; no AI router.
- Learning only from real runs with automatic choices; reviewers/planner are not lowered by learning.
- A review approval needs AIDO's complete coverage record and the reviewer's explicit statement.
- Updater: side-by-side versions + stdlib launcher; trust = annotated v-tag on main with a
  release-gate record; no killing by stored pid.
- Shell pitfall: never put backslashes into Bash heredoc Python edits; use script files or Edit.

## Open points

- Updater partial points (R9), the unreviewed change `2d674c0` and the findings of the final
  overall review (`docs/evidence/phase5/reviews/final-overall.md`).
- Release tags for AIDO do not exist yet (`aido release-gates --tag` is a user decision).
- Sporadic environment-B failure not reproduced (10/10 green); the watchdog and failure log now
  record test id and stacks if it happens again.
