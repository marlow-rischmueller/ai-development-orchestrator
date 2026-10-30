VERDICT: CHANGES_REQUESTED
REVIEWED_SHA: 915f7f66d3df69c32fe03363055820348095aeb7
CONTEXT_COMPLETE: true

Reviewed the requested `473a5d9..HEAD` diff, W1–W5 reports, W2-M5 statements, hidden tests, reference implementation, fixture and supporting tooling.

| Previous finding | Status | Evidence |
|---|---|---|
| W5 — SQL recognition rejects correct alternatives | FIXED | SQL-text matching is removed. Independent in-memory SQLite probes accepted comment, parenthesised and bracketed table sources. Bounded cursor iteration, `fetchmany` and limit-plus-one lookahead also passed the revised predicates. |

New findings:

1. **Medium — Replacing the row factory conceals unbounded loading.**

   Location: [test_hidden_event_feed.py:94](/C:/Users/Darts/aq1t/benchmarks/ollama/suites/worker-v2/tasks/W2-M5-event-feed/hidden_tests/test_hidden_event_feed.py:94).

   Scenario: obtain a cursor through `Store._connect()`, set `cursor.row_factory = sqlite3.Row`, load every event, then filter and slice in Python. The authorizer still records an `events` read, but the counting factory never runs. An independent probe materialized **305 rows**, returned the correct event and recorded **zero** counted rows, satisfying the revised check.

   Fix: instrument cursor retrieval independently of the chosen row factory, covering fetch methods and iteration. Add a regression that replaces the cursor factory before loading and filtering all events.

2. **Medium — The fixture accepts filtering entirely in Python during cursor iteration.**

   Location: [test_hidden_event_feed.py:98](/C:/Users/Darts/aq1t/benchmarks/ollama/suites/worker-v2/tasks/W2-M5-event-feed/hidden_tests/test_hidden_event_feed.py:98).

   Scenario: execute `SELECT * FROM events ORDER BY id`, apply `since` and `kind` filters in Python, and stop after collecting `limit` matches. The first qualifying event remains id 3; appending 300 events does not move it. An independent probe returned the expected event after **three** counted rows, passing the check despite performing selection in Python.

   Fix: add instrumented cases with long stretches of nonmatching events before the first match, late `since` values and absent kinds. Add this streaming Python-filter implementation as a negative regression.

3. **Medium — The aggregate five-row budget rejects valid bounded implementations.**

   Location: [test_hidden_event_feed.py:90](/C:/Users/Darts/aq1t/benchmarks/ollama/suites/worker-v2/tasks/W2-M5-event-feed/hidden_tests/test_hidden_event_feed.py:90).

   Scenario: a generic dictionary-mapping helper reads the four columns using `PRAGMA table_info(events)`, then performs fully filtered SQL with `LIMIT limit + 1` for lookahead. With `limit=1`, it returns one correct event but counts **six rows**: four metadata rows and two event rows. An independent probe confirmed rejection.

   Fix: distinguish event-result rows from metadata and allow documented bounded lookahead. Add a positive regression for this combination.

The goal covers the functional assertions and requires database-side selection through `Store._connect()`. It does **not** specify a five-row budget across every query, so finding 3 introduces an undeclared restriction. Worker stage 2 (`ac497a7` plus fixes) remains **not approved**, with three open medium findings.

Read-only verification: Python 3.13.16 parsed **72 Python files and two embedded child scripts** without executing project code. Ruff passed; format check reported **125 files already formatted**; scoped diff checks passed. HEAD remained unchanged and the checkout clean.

No reference/hidden-test code, pytest, self-check, model, server or AIDO instance was executed. No network access or file modifications occurred. Runtime suite results remain unverified; documented symlink skips and later empirical difficulty measurement remain accepted limitations.