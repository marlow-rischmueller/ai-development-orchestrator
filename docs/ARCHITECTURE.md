# Architecture (AIDO 0.2.x)

Small, deterministic and testable: Python 3.13, FastAPI, SQLite, Typer, standard library, a
plain-JavaScript dashboard. No AI acts as scheduler; agent output never decides what runs next.

## Roles and why there are not more of them

| Role | Who | Model calls |
|---|---|---|
| Orchestrator | AIDO itself (rules, state machine) | none |
| Worker | Claude Code or Codex (selectable) | one session per task; corrections continue it |
| Reviewer | Claude Code or Codex (selectable) | one fresh, read-only session per reviewed commit |
| Planner | Claude Code or Codex (selectable) | only when the user asks for a plan |

Tester, integrator and reporter are deterministic code (allowlisted test command, Git
fast-forward, report from records). An AI orchestrator or a second reviewer would add quota use on
every task without a measurable reduction of failures at this scale; dual review stays a possible
profile for later. Same-provider review is allowed and labelled (`independence: same-provider`).

## Token economy (cost per successfully completed task)

- The worker gets the task, acceptance criteria and only the tools it needs (`--tools`), which
  also shrinks the tool definitions in every turn.
- The worker may run the approved tests itself (in the sandbox when isolated) and so fixes test
  failures before the expensive review.
- Tests run before the review; failing tests go straight back to the worker (no review call).
- All findings of one review are consolidated into one correction round.
- Corrections resume the worker's session (`claude --resume`, `codex exec resume`) with a compact
  prompt that only carries the findings.
- The reviewer gets AIDO's test result and is told not to re-run tests; re-reviews get the
  incremental diff since the previously reviewed commit plus the open findings.
- Planning is one call per project goal; plans include relevant files to save exploration.
- Every call's token numbers (as reported by the CLIs) are stored; reports show tokens per role and
  per completed task. Claude Code also reports its subscription windows (5 h / 7 days), which
  AIDO shows and uses as the exact reset time when a limit is hit. Codex does not report quota in
  `exec`; it is shown as "nicht verfügbar".

## Components

| Module | Responsibility |
|---|---|
| `aido/cli.py` | `aido doctor`, `aido serve`, `aido scheduler`, `aido sandbox-test` (worker self-test) |
| `aido/web/app.py` | FastAPI app, loopback-only request guard (Host/Origin), security headers |
| `aido/web/engine_api.py` | overview, board, tasks, messages, import, plans, runs, agent sessions, Git, catalog, sandbox |
| `aido/web/static/` | dashboard: `app.js` + modules in `js/` (`textContent` only, no external resources) |
| `aido/storage/database.py` | SQLite file safety, versioned migrations (v3) with schema verification |
| `aido/storage/engine.py` | `EngineStore`: projects, tasks, runs, events, checkpoints, leases |
| `aido/storage/evidence.py`, `plans_messages.py`, `store_base.py` | agent calls, revisions, tests, reviews, observations; messages, plans, finalizations; shared errors/records |
| `aido/engine/scheduler.py` | `Orchestrator`: run lifecycle, recovery, one step per `tick`, shared helpers |
| `aido/engine/run_start.py` | start checks: allowlist, isolation, real-call permission, logins, task quality, continuation base |
| `aido/engine/worker_step.py` | task worktree, worker call, commit; `_call_agent` records every agent call's outcome |
| `aido/engine/verification.py` | tests and checks on a fresh checkout, review call, gate decision |
| `aido/engine/task_outcome.py` | corrections, integration, completion, blocking, bounded retries, usage waits |
| `aido/engine/factory.py` | wiring of real or mock agents, sandbox, catalog and quota reader |
| `aido/engine/gate.py` | SHA-bound review gate from AIDO's own records |
| `aido/engine/advisory.py`, `advisory_step.py` | advisory local review panel: separate contexts, merging, conflicts, user-controlled extra review; never part of the gate |
| `aido/engine/testrun.py` | test command on the host (`isolation: none`) or in the sandbox |
| `aido/engine/service.py` | scheduler loop, database lease, heartbeat, stop-now, keep-awake |
| `aido/engine/overview.py` | central view: agent lanes, Kanban board, attention items, quota, usage |
| `aido/engine/narrative.py` | plain German titles for events and reasons |
| `aido/engine/report.py` | run report ("Was ist passiert?", tasks, Git, problems, usage, appendix) |
| `aido/engine/backlog.py` | import formats, templates, validation, preview, duplicates |
| `aido/engine/planning.py` | plans from free text: run planner, edit, preview, apply |
| `aido/engine/finalize.py` | Git overview, fast-forward into a target branch, safe branch clean-up |
| `aido/sandbox/` | Codex-CLI sandbox wrapper, probe-based verification, provider with cache |
| `aido/agents/claude.py` | Claude Code worker (live input, resume), reviewer, planner |
| `aido/agents/codex.py` | Codex worker (resume), reviewer, planner |
| `aido/agents/capabilities.py` | per-provider facts AIDO's safety rules depend on (isolated worker, file access, own command sandbox) |
| `aido/agents/catalog.py` | models/efforts the CLIs report for this account, explicit model check |
| `aido/agents/transcript.py` | readable live transcripts, token usage, Claude rate-limit windows |
| `aido/agents/process.py` | safe subprocess start, streaming, live stdin, env sanitising, tree kill |
| `aido/git/repo.py` | additive Git operations plus CAS fast-forward / delete of AIDO branches |

## Task state machine

```
queued ─▶ implementing ─▶ testing ─▶ reviewing ─▶ approved ─▶ integrating ─▶ integrated ─▶ completed
              ▲               │           │
              │         tests fail   changes_requested
              │               ▼           ▼
          correcting ◀── changes_requested (consolidated findings; round ≤ max_correction_rounds)

any step ─▶ blocked   (rounds or retries exhausted, worker question, moved branch, no changes,
                       missing tests/isolation, failed gate re-check)
```

Run states: `running`, `paused`, `waiting_limit`, `waiting_window`, `stopped`, `needs_user`
(open) and `completed`, `cancelled` (finished). One open run per project.

## Invariants

- **One active task, one worker** per run; one scheduler process holds the lease; one open run
  per project. Ready tasks are pairwise independent; they run one after another on purpose (see
  below).
- **Lease fencing** (29 October 2026): every `tick` checks that its service still holds the
  unexpired scheduler lease; the heartbeat cancels the running step when another process took
  the lease over; a call still recorded as `running` when its step starts again is closed as
  `interrupted` (bounded technical retry) only while the lease is held, checked in the same
  transaction. A step already in flight when the lease is lost can finish its own writes until
  the heartbeat cancels it (documented residual risk).
- **Every agent call ends with a record**: `WorkerSteps._call_agent` finishes the call as
  `done`, `failed` or `cancelled`; an unexpected exception becomes a bounded technical retry
  instead of a silent restart.
- **Commit binding**: tests run in a fresh detached checkout of H; the reviewer gets its own
  detached checkout of H; the gate requires branch tip == H, a passed test for H and an approved
  review for H under the run's settings version. A new commit needs new tests and a new review.
- **Idempotency**: CAS status changes, dedup keys on events, a `done` agent call is never
  repeated, branches/fast-forwards are detected from Git after a crash.
- **Messages**: a user message is delivered live into a running Claude worker (stream-json
  input), otherwise with the next agent call of the task; a failed call returns its messages to
  the queue; messages of tasks that finish without another call are marked `undelivered`.
- **Questions**: a worker that needs a user decision answers `AIDO-QUESTION: …` and changes
  nothing; the task is blocked with the question; the answer is queued and the task re-queued.

## Git strategy

Compared: one PR per task, merge commits into a shared branch, rebasing task stacks, a per-run
integration branch with fast-forwards. Chosen: per-run `aido/integration/<run>` with
fast-forwards only, because every integrated state is byte-for-byte the commit that was tested and
reviewed (no unreviewed merge commits) and dependent tasks build on the last checked state. A run
continues from the previous run's integration head while that is not merged. Completion moves a
target branch only by fast-forward (`update-ref` CAS, or `merge --ff-only` where the branch is
checked out and clean), after explicit confirmation or with project permissions. Diverged targets
are refused with an explanation.

GitHub is optional (`engine/github.py`): one PR per run from the integration branch (a PR per
task would multiply remote actions without adding a check), body with tests/reviews per commit,
merge as an atomic fast-forward push of the verified commit after AIDO re-checked evidence and
GitHub's PR state. Manual GUI actions need no AI; automation (backup push per task, PR at run end,
merge) is opt-in per project. Without a remote everything works locally as before.

Parallel execution of independent tasks was evaluated: it would need merge commits (which then
need new tests and a carried-over review) and spend subscription quota faster without saving
tokens. AIDO therefore processes ready tasks sequentially and says so in the board.

## Usage limits (expansion phase 3)

`engine/quota.py`: before every agent call the scheduler asks whether the provider's 5-hour or
weekly window is at or above the project's threshold (`claude_pause_percent`,
`codex_pause_percent`, default 90 %). Claude's numbers come from the last call's
`rate_limit_event`, Codex' are read freshly through `codex app-server` (no model call). A window
counts only with utilization *and* a future reset time. If over the threshold the run goes to
`waiting_limit` until reset + 2 min (a running call is never interrupted), survives restarts,
re-checks run bounds (night window, deadline, max duration) when it wakes up and continues without
user action. Planning requests over the threshold are saved and started by the scheduler after the
reset. Real limit messages keep the earlier handling (reported reset time or backoff).

## Verification

Besides the project's test command, `extra_check_ids` (mandatory, every commit) and
`review_check_ids` (the reviewer may request them in `requested_checks`) are allowlisted commands
AIDO runs itself on a fresh checkout of exactly the reviewed SHA - local compute, no extra model
call. All failures of one commit become one consolidated correction. The gate requires each check
on that SHA; results survive interruptions. Output gets a short machine-made summary (pytest,
unittest, Jest) next to the full log.

## Task quality and efficiency

`engine/quality.py` (no model): too large, missing/vague criteria, too short, near/exact
duplicates - shown in import/plan previews; before a *real* run, tasks without criteria or clearly
too large need one confirmation. `engine/metrics.py`: completion and first-pass rates, rounds,
retries, time and calls per task, repeated reviews, tokens normalized per CLI (Codex input includes
cache reads, Claude reports them separately) - every rate with its sample size, `None` when there
is no basis.

## Checkpoints, reports, handoff

`engine/checkpoints.py`: verified checkpoints are the run base and each integrated task commit;
restoring moves the latest finished run's integration branch back loss-free (backup ref, CAS, one
DB transaction, recovery) and re-queues the undone tasks. `engine/handoff.py`: period reports
(night 18-08, today, 24 h, 7 days) and a project handoff (Markdown + JSON + importable open tasks),
scrubbed of secrets and personal paths.

## Module size and the orchestrator mixins (29 October 2026)

`Orchestrator` and `EngineStore` are each one class assembled from mixins in separate files
(see the component table). The split follows the pipeline stages and record kinds and keeps
every module below `review_context.FULL_FILE_LIMIT` (40 KB), so AIDO's own reviewer sees a
changed module completely instead of excerpts. The mixins are not layers: they share the
class's state and call each other; only `Orchestrator`/`EngineStore` are used from outside.
`updater/launcher.py` stays one file on purpose (it is copied as the stdlib launcher), and
`web/engine_api.py` (53 KB, one router closure) was not split yet.

## Provider capabilities

Rules that depend on what an agent CLI can do are derived from `aido/agents/capabilities.py`
instead of comparing harness names: whether a harness may be the worker of an isolated
project (Codex may not: `codex exec` cannot restrict reads), whether it reads files itself
when isolated (otherwise AIDO puts review material or a project overview into the prompt),
and whether it sandboxes its own commands. Unknown harnesses get the most restrictive answers;
adapters keep enforcing their own limits as a second line. A new provider (e.g. Ollama, see
[`ollama/README.md`](ollama/README.md)) is described there first.

`ollama` (29 October 2026) is AIDO's own HTTP adapter (`aido/agents/ollama/`), not a CLI: it
never reads files (`reads_files=False`: inline material/overview in every isolation level),
runs nothing, and may be the worker of an isolated project because AIDO itself validates and
writes its structured edits. Its "effort" is a generation profile (`standard`, `long`,
`reasoning`) from `config.yaml`. There is no automatic model choice for it; the routing
accepts the manual choice and the adapter checks it against the live server. Gate:
`gate.LOCAL_REVIEWER` approvals bind only for `binding_local_reviewers` (project switch +
exact model version + PASS assessment, `aido/agents/ollama/assessments.py`). An unreachable
server is `AgentError(NETWORK_ERROR, detail="ollama-unreachable")`; `TaskOutcomes` turns it
into `RunState.WAITING_PROVIDER` with `resume_at` (no technical retry consumed).

## Isolation

See `docs/SECURITY.md` item 12. In short: project code (tests, worker self-tests) runs in the Codex
CLI sandbox with an AIDO permission profile, proven by probes before use; Claude agents run with
restricted tools; Codex agents never execute code for isolated projects.

## Trust boundary

The gate trusts AIDO's database and Git, not agent prose. A process running as the same OS user
could modify both; this is documented, not prevented. The agent CLIs themselves run with the
user's rights.

## Expansion phase 5: rules, review coverage, routing, updater

| Module | Responsibility |
|---|---|
| `aido/agents/rules.py` | user-approved project rules per role, conflict hints, repository files for analysis only |
| `aido/engine/review_context.py` | review material: every diff mandatory, enclosing functions + referenced helpers of large files (Python `ast`), outline, coverage record, reload of requested context |
| `aido/engine/routing.py` | model/effort choice inside the user's provider: task profile, strength ladder, floors, bounds, quota |
| `aido/engine/learning.py` | outcomes per task episode, Wilson-bound rules (raise/lower/take back), `RoutingService` for scheduler and planner |
| `aido/storage/routing.py` | `routing_outcomes`, `routing_rules`, per-task exceptions (schema version 5) |
| `aido/updater/` | stable installation: launcher (stdlib), release trust rules, version preparation, update/rollback service, release gates |
| `aido/web/agents_api.py`, `update_api.py` | rules, routing and update endpoints |

**Review gate (extended):** an approval of commit H counts only if the review carries AIDO's
coverage record with `complete = true` and the reviewer stated `context_complete = true` without
naming missing parts. Older reviews without a record are repeated.

**Strength ladder:** one scale for both CLIs - (light/standard/frontier model) x effort, levels
0-6. Tiers come from the CLI's own model description (Codex) or the model family (Claude,
adjustable via `model_tiers`). Workers start at "standard, high" for normal tasks, one level
lower/higher for small/large ones; reviews of risky work never go below level 3. Learned offsets
(+-2) apply per role/provider/task class to automatic choices only.

**Why rules and not an AI router:** the choice is made before every call; an extra model call
would cost more than most misroutings, and deterministic rules are explainable and testable.

**Updater:** versions side by side (`<root>/versions/<tag>` with own venv); the running server
prepares the next version, then exits with code 75; the stdlib launcher snapshots the data,
switches, health-checks and rolls back. See `docs/UPDATER.md`.

**Cross-process update coordination (27 October 2026):** `DataGate` in the stdlib-only
launcher is shared by the application and the copied launcher. Its OS shared leases cover
complete ASGI writes, engine steps and background planning, not just individual SQL writes.
Exclusive leases reserve maintenance and protect migration, snapshot and replacement. A
durable barrier outside the database remains closed across crashes until the launcher has
recorded a safe outcome; a generation fences old processes after a switch or recovery.
SQLite connections hold a shared lease through close and become query-only during maintenance.
Run recovery runs only after data admission and scheduler-lease acquisition. Plan recovery
instead requires exclusive data access at web/CLI startup: HTTP planners do not hold the
scheduler lease. Startup refuses recovery while any live operation remains; unconfirmed
targets skip plan recovery. Update reservation never waits for active work; normal API
concurrency is preserved. Old processes
must restart after a generation change. No TTL or PID observation releases the data barrier.
Protocol-incompatible update targets are refused. See
[`coordination/README.md`](evidence/phase5/coordination/README.md) for reasoning, tests and
the offline introduction requirement for installations with older processes.

## Future work (not implemented)

A future Ollama server on the home network may supply planner, worker and reviewer models.
Reproducible quality/speed comparisons should inform visible recommendations while preserving
manual model choice and the existing trust boundaries. No adapter or network permission has
been added. Prepared architecture, implementation plan and benchmark:
[`ollama/README.md`](ollama/README.md); earlier scope notes:
[`FUTURE_DEVELOPMENT.md`](FUTURE_DEVELOPMENT.md).
