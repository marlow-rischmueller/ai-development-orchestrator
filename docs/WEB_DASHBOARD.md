# Dashboard design brief

Minimal responsive local UI; prioritize clarity and safety over visual complexity.

Pages: Overview (project/run summaries), Projects (register Git paths), Tasks (backlog and acceptance criteria), Runs (live events, stop control), Reports (Markdown previews), Settings (CLI doctor, paths and quotas with unknown fallback).

Use polling or server-sent events for run logs. All mutating routes validate input and reject unknown paths/commands. In v0.1 display mock run events before wiring real agents.
