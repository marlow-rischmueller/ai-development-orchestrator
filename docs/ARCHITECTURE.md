# Architecture (AIDO 0.2)

Small, deterministic and testable: Python 3.13, FastAPI, SQLite, Typer, standard library.
No AI acts as scheduler; agent output never decides what runs next.

## Components

| Module | Responsibility |
|---|---|
| `aido/cli.py` | `aido doctor`, `aido serve` (dashboard + scheduler thread), `aido scheduler` (headless) |
| `aido/web/app.py` | FastAPI app, loopback-only request guard (Host/Origin), security headers |
| `aido/web/engine_api.py` | task / settings / run / review / report endpoints (allowlisted controls only) |
| `aido/web/static/` | dashboard (plain JS, `textContent` only, no external resources) |
| `aido/storage/database.py` | SQLite file safety, versioned migrations with schema verification |
| `aido/storage/engine.py` | tasks, dependencies, runs, agent calls, revisions, tests, reviews, events, leases, checkpoints |
| `aido/engine/scheduler.py` | `Orchestrator`: state machine, one step per `tick`, CAS transitions |
| `aido/engine/gate.py` | SHA-bound review gate from AIDO's own records |
| `aido/engine/testrun.py` | allowlisted test command in a frozen detached checkout of the commit |
| `aido/engine/service.py` | scheduler loop, database lease (90 s), heartbeat, stop-now cancellation |
| `aido/engine/report.py` | run report (Markdown/JSON) from stored records, no model calls |
| `aido/engine/window.py` | night window in `Europe/Berlin`, DST-aware, evaluated in UTC |
| `aido/agents/claude.py` | Claude Code worker (`claude -p`, claude.ai login) |
| `aido/agents/codex.py` | Codex reviewer (`codex exec --sandbox read-only --output-schema`, ChatGPT login) |
| `aido/agents/mock.py` | deterministic mock worker/reviewer |
| `aido/agents/process.py` | safe subprocess start, npm shim bypass, env sanitising, tree kill, redaction |
| `aido/agents/limits.py` | classification of limit/auth/network errors, reset parsing, backoff |
| `aido/git/repo.py` | additive Git operations only (branch, worktree, commit, CAS fast-forward) |

## Task state machine

```
queued ─▶ implementing ─▶ testing ─▶ reviewing ─▶ approved ─▶ integrating ─▶ integrated ─▶ completed
              ▲               │           │
              │         tests fail   changes_requested
              │               ▼           ▼
          correcting ◀── changes_requested (consolidated findings; round ≤ max_correction_rounds)

any step ─▶ blocked   (limit of correction rounds or technical retries, moved branch, no changes,
                       missing tests/trust, failed gate re-check)
```

Run states: `running`, `paused`, `waiting_limit`, `waiting_window`, `stopped`, `needs_user`
(open) and `completed`, `cancelled` (finished). One open run per project (partial unique index).

## Invariants and how they are enforced

- **One active task, one worker**: a run has at most one `active_task_id`; one scheduler process
  holds the `scheduler` lease; one open run per project.
- **Commit binding**: tests run in a fresh detached checkout of H; the reviewer gets its own
  detached checkout of H; the gate requires branch tip == H, a passed test record for H with the
  configured command id, and an approved review for H under the run's settings version. Any new
  commit H2 needs new tests and a new review.
- **Idempotency**: status changes are compare-and-set; events carry unique dedup keys
  (`task:attempt/sha:type`); a `done` agent call is never repeated; `start_task` reuses a branch
  created before a crash; integration checks the actual ref before and uses `update-ref <new>
  <old>` (compare-and-set) for the fast-forward.
- **Recovery**: on lease takeover, calls left `running` are marked `interrupted` and count as a
  technical retry; the step is repeated from the persisted Git state (worktree content kept).
- **Correction vs. technical retry**: review/test findings consume correction rounds; tool
  crashes, timeouts and bad output consume technical retries (with backoff); limits consume
  neither (run waits); auth/policy problems pause the run as `needs_user`.

## Integration strategy

Each run creates `aido/integration/<run-id>` from the base branch (or from the previous run's
integration head if that is not merged yet). Each task branches from the current integration SHA.
Since only one task runs at a time, an approved task head is always a descendant of the
integration head, so integration is a fast-forward: the integrated commit is exactly the tested and
reviewed commit (no unreviewed merge commit). A non-fast-forward situation blocks the task.
The base branch (`main`) is never written.

## Agent contract

Prompts are passed via stdin. The worker may edit files in its worktree, run only the approved
test command and read-only git commands; web tools are denied; repository settings and hooks are
not loaded (`--setting-sources user`, `--strict-mcp-config`). AIDO commits the result itself
with repository hooks disabled. The reviewer runs read-only, gets task text, acceptance criteria,
AIDO's test result, previous findings and the task diff, and must answer in the JSON schema
(`verdict`, `summary`, `findings[severity, file, line, title, explanation]`).
Mock reviews are never accepted for real runs; reviewer and worker harness must differ.

## Trust boundary

The gate trusts AIDO's database and Git, not agent prose. A process running as the same OS user
could modify both; this is documented, not prevented. Test commands execute agent-written code
without isolation and are therefore only allowed for projects explicitly marked as trusted.
