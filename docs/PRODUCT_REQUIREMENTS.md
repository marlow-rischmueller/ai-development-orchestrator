# Product requirements — AIDO

## Goal
A locally installed tool that registers multiple independent Git projects and orchestrates Claude Code as developer and Codex CLI as reviewer, with a local web UI. Support macOS and Windows 11 with the same codebase. No new subscriptions or API billing.

## Users and boundaries
Single trusted local user for v0.x. AIDO is installed separately on each computer; repositories are synchronized through normal Git operations. Only one active runner per project, and cross-machine handoff is explicit.

## Must-have MVP
1. `aido doctor` checks Python, git, Claude and Codex CLI availability, without making model calls.
2. `aido serve` starts a local FastAPI dashboard at 127.0.0.1.
3. Register projects by existing absolute local Git working-tree path; validate existence and `.git` association.
4. Create/edit/import tasks with description, acceptance criteria, priority and status.
5. Mock agents to exercise orchestration without consuming subscriptions.
6. Explicitly start one real Claude task, collect structured result/logs, run approved tests, then Codex read-only review.
7. Save checkpoints and generate a Markdown summary with results, tests, git changes and blockers.
8. Stop/pause/resume with clear semantics; never claim a paused process is safely resumable without a persisted checkpoint.

## Later
Usage-limit adapters (best-effort, clearly label unknown); overnight scheduling; ECC-inspired skills; Gemini adapter; network access with authentication; distributed project locks.

## Non-goals
Direct automation of the ChatGPT web chat; guaranteed quota information; bypassing provider limits; parallel modifications to a single worktree; automatic deployment.

## UX
Dashboard pages: Overview, Projects, Tasks, Runs/Live logs, Reports, Settings/Doctor. Show real state; unknown quota must be shown as unknown, never a fabricated percentage.
