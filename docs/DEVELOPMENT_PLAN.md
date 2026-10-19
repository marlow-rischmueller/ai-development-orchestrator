# Incremental development plan

## TASK-001 — Foundation
Package/CLI, doctor command, configuration, unit tests and cross-platform smoke checks. No real model calls.

## TASK-002 — Local dashboard
FastAPI loopback server, basic UI, health endpoint, project registration and SQLite storage with tests.

## TASK-003 — Agent adapters
Mock agent first, then Claude and Codex CLI adapters with explicit real-run opt-in; safe subprocess management and read-only Codex review. Tests mock subprocesses.

## TASK-004 — Task engine and reports
Persistent task states, bounded retries, approved test execution, Git checkpoints, Markdown reports and browser controls. No overnight mode yet.

## Follow-on milestones
Usage adapter (best effort), robust pause/resume, nightly mode, skills, portable handoff and Windows CI validation.

## Definition of done for every task
Tests pass, lint passes, no secrets or paid APIs, docs updated, error paths covered, acceptance criteria demonstrated and known limitations listed.
