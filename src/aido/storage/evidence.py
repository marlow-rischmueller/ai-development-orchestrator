"""Evidence of the task engine: agent calls, revisions, test executions, reviews, sandbox
checks, model checks and usage snapshots.

Part of :class:`aido.storage.engine.EngineStore` (a mixin using its transactions). Every
record is bound to the full commit SHA it describes; the gate reads only these records.
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from collections.abc import Mapping, Sequence
from datetime import datetime
from typing import Any

from aido.models import Finding, ReviewRecord, TestRecord, Verdict
from aido.storage.store_base import (
    MAX_TEXT,
    AgentCallRecord,
    NotFoundError,
    _dt,
    _filters,
    _ts,
    utcnow,
)


class EvidenceRecords:
    """Agent calls, revisions, tests, reviews and observations (mixin of ``EngineStore``)."""

    def start_agent_call(
        self,
        *,
        run_id: str,
        task_id: str,
        idempotency_key: str,
        role: str,
        harness: str,
        requested_model: str | None,
        effort: str | None,
        session_id: str | None = None,
        log_path: str | None = None,
        kind: str | None = None,
        stream_path: str | None = None,
        routing: Mapping[str, Any] | None = None,
        now: datetime | None = None,
    ) -> tuple[AgentCallRecord, bool]:
        """Insert a ``running`` call unless the key exists; return (record, created)."""
        now = now or utcnow()
        with self._tx() as conn:
            existing = conn.execute(
                "SELECT * FROM agent_calls WHERE idempotency_key = ?", (idempotency_key,)
            ).fetchone()
            if existing is not None:
                return _call_from_row(existing), False
            call_id = uuid.uuid4().hex
            conn.execute(
                "INSERT INTO agent_calls (id, run_id, task_id, idempotency_key, role, harness, "
                "requested_model, effort, session_id, status, log_path, started_at, kind, "
                "stream_path, routing_json) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'running', ?, ?, ?, "
                "?, ?)",
                (
                    call_id,
                    run_id,
                    task_id,
                    idempotency_key,
                    role,
                    harness,
                    requested_model,
                    effort,
                    session_id,
                    log_path,
                    _ts(now),
                    kind,
                    stream_path,
                    json.dumps(dict(routing), ensure_ascii=False) if routing else None,
                ),
            )
            row = conn.execute("SELECT * FROM agent_calls WHERE id = ?", (call_id,)).fetchone()
        return _call_from_row(row), True

    def finish_agent_call(
        self,
        call_id: str,
        *,
        status: str,
        observed_model: str | None = None,
        session_id: str | None = None,
        error_category: str | None = None,
        error_detail: str | None = None,
        exit_code: int | None = None,
        usage: Mapping[str, Any] | None = None,
        duration_seconds: float | None = None,
        now: datetime | None = None,
    ) -> None:
        now = now or utcnow()
        with self._tx() as conn:
            conn.execute(
                "UPDATE agent_calls SET status = ?, observed_model = COALESCE(?, observed_model), "
                "session_id = COALESCE(?, session_id), error_category = ?, error_detail = ?, "
                "exit_code = ?, finished_at = ?, usage_json = COALESCE(?, usage_json), "
                "duration_seconds = COALESCE(?, duration_seconds) WHERE id = ?",
                (
                    status,
                    observed_model,
                    session_id,
                    error_category,
                    (error_detail or "")[:2000] or None,
                    exit_code,
                    _ts(now),
                    json.dumps(dict(usage)) if usage else None,
                    duration_seconds,
                    call_id,
                ),
            )

    def get_agent_call(self, call_id: str) -> AgentCallRecord:
        with self._read() as conn:
            row = conn.execute("SELECT * FROM agent_calls WHERE id = ?", (call_id,)).fetchone()
        if row is None:
            raise NotFoundError("agent call not found")
        return _call_from_row(row)

    def running_agent_call(self, task_id: str) -> AgentCallRecord | None:
        with self._read() as conn:
            row = conn.execute(
                "SELECT * FROM agent_calls WHERE task_id = ? AND status = 'running' "
                "ORDER BY started_at DESC, rowid DESC LIMIT 1",
                (task_id,),
            ).fetchone()
        return None if row is None else _call_from_row(row)

    def interrupt_call(
        self,
        call_id: str,
        detail: str,
        *,
        lease: tuple[str, str] | None = None,
        now: datetime | None = None,
    ) -> bool:
        """Mark one call ``interrupted`` only if it is still ``running``; True if it was.

        With ``lease`` = (scope, owner) this happens only while that owner still holds the
        unexpired lease - checked in the same transaction, so a scheduler process that lost
        the lease cannot touch its successor's calls.
        """
        now = now or utcnow()
        with self._tx() as conn:
            if lease is not None:
                row = conn.execute(
                    "SELECT owner_id, expires_at FROM leases WHERE scope = ?", (lease[0],)
                ).fetchone()
                if (
                    row is None
                    or row["owner_id"] != lease[1]
                    or datetime.fromisoformat(row["expires_at"]) <= now
                ):
                    return False
            changed = conn.execute(
                "UPDATE agent_calls SET status = 'interrupted', error_category = 'tool_crash', "
                "error_detail = ?, finished_at = ? WHERE id = ? AND status = 'running'",
                (detail[:2000], _ts(now), call_id),
            ).rowcount
        return changed == 1

    def interrupt_running_calls(self, now: datetime | None = None) -> list[AgentCallRecord]:
        """Mark calls left ``running`` by a dead scheduler as ``interrupted``."""
        now = now or utcnow()
        with self._tx() as conn:
            rows = conn.execute("SELECT * FROM agent_calls WHERE status = 'running'").fetchall()
            conn.execute(
                "UPDATE agent_calls SET status = 'interrupted', error_category = 'tool_crash', "
                "error_detail = 'scheduler stopped while the call was running', finished_at = ? "
                "WHERE status = 'running'",
                (_ts(now),),
            )
        return [_call_from_row(row) for row in rows]

    def list_agent_calls(
        self, run_id: str | None = None, task_id: str | None = None
    ) -> list[AgentCallRecord]:
        clauses, params = _filters(run_id=run_id, task_id=task_id)
        with self._read() as conn:
            rows = conn.execute(
                f"SELECT * FROM agent_calls{clauses} ORDER BY started_at, rowid",  # noqa: S608
                params,
            ).fetchall()
        return [_call_from_row(row) for row in rows]

    def add_revision(
        self,
        *,
        task_id: str,
        run_id: str,
        attempt: int,
        kind: str,
        base_sha: str,
        head_sha: str,
        branch: str,
        now: datetime | None = None,
    ) -> None:
        now = now or utcnow()
        with self._tx() as conn:
            conn.execute(
                "INSERT OR IGNORE INTO revisions (id, task_id, run_id, attempt, kind, base_sha, "
                "head_sha, branch, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    uuid.uuid4().hex,
                    task_id,
                    run_id,
                    attempt,
                    kind,
                    base_sha,
                    head_sha,
                    branch,
                    _ts(now),
                ),
            )

    def list_revisions(self, task_id: str) -> list[dict[str, Any]]:
        with self._read() as conn:
            rows = conn.execute(
                "SELECT * FROM revisions WHERE task_id = ? ORDER BY attempt", (task_id,)
            ).fetchall()
        return [dict(row) for row in rows]

    def add_test_execution(
        self,
        *,
        task_id: str,
        run_id: str,
        sha: str,
        command_id: str,
        argv: Sequence[str],
        status: str,
        exit_code: int | None,
        log_path: str | None,
        started_at: datetime,
        finished_at: datetime,
        origin: str = "tests",
        summary: str = "",
    ) -> TestRecord:
        record_id = uuid.uuid4().hex
        with self._tx() as conn:
            conn.execute(
                "INSERT INTO test_executions (id, task_id, run_id, sha, command_id, argv_json, "
                "status, exit_code, log_path, started_at, finished_at, origin, summary) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    record_id,
                    task_id,
                    run_id,
                    sha,
                    command_id,
                    json.dumps(list(argv)),
                    status,
                    exit_code,
                    log_path,
                    _ts(started_at),
                    _ts(finished_at),
                    origin,
                    summary[:2000],
                ),
            )
        return self.test_executions(task_id=task_id, record_id=record_id)[0]

    def test_executions(
        self,
        *,
        task_id: str | None = None,
        run_id: str | None = None,
        sha: str | None = None,
        record_id: str | None = None,
    ) -> list[TestRecord]:
        clauses, params = _filters(task_id=task_id, run_id=run_id, sha=sha, id=record_id)
        with self._read() as conn:
            rows = conn.execute(
                f"SELECT * FROM test_executions{clauses} ORDER BY finished_at, rowid",  # noqa: S608
                params,
            ).fetchall()
        return [_test_from_row(row) for row in rows]

    def add_review(
        self,
        *,
        task_id: str,
        run_id: str,
        attempt: int,
        reviewer_role: str,
        harness: str,
        requested_model: str | None,
        observed_model: str | None,
        effort: str | None,
        session_id: str | None,
        reviewed_sha: str,
        verdict: Verdict,
        summary: str,
        findings: Sequence[Finding],
        profile: str,
        settings_version: int,
        independence: str = "separate-provider",
        requested_checks: Sequence[str] = (),
        context_complete: bool | None = None,
        missing_context: Sequence[str] = (),
        coverage: Mapping[str, Any] | None = None,
        now: datetime | None = None,
    ) -> ReviewRecord:
        now = now or utcnow()
        record_id = uuid.uuid4().hex
        with self._tx() as conn:
            conn.execute(
                "INSERT INTO reviews (id, task_id, run_id, attempt, reviewer_role, harness, "
                "requested_model, observed_model, effort, session_id, reviewed_sha, verdict, "
                "summary, findings_json, profile, settings_version, created_at, independence, "
                "requested_checks_json, context_complete, missing_context_json, coverage_json) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    record_id,
                    task_id,
                    run_id,
                    attempt,
                    reviewer_role,
                    harness,
                    requested_model,
                    observed_model,
                    effort,
                    session_id,
                    reviewed_sha,
                    verdict.value,
                    summary[:MAX_TEXT],
                    json.dumps([f.model_dump() for f in findings], ensure_ascii=False),
                    profile,
                    settings_version,
                    _ts(now),
                    independence,
                    json.dumps(list(requested_checks)),
                    None if context_complete is None else int(context_complete),
                    json.dumps(list(missing_context)[:20], ensure_ascii=False),
                    json.dumps(dict(coverage), ensure_ascii=False) if coverage else None,
                ),
            )
        return self.reviews(record_id=record_id)[0]

    def reviews(
        self,
        *,
        task_id: str | None = None,
        run_id: str | None = None,
        sha: str | None = None,
        record_id: str | None = None,
    ) -> list[ReviewRecord]:
        clauses, params = _filters(task_id=task_id, run_id=run_id, reviewed_sha=sha, id=record_id)
        with self._read() as conn:
            rows = conn.execute(
                f"SELECT * FROM reviews{clauses} ORDER BY created_at, rowid",  # noqa: S608
                params,
            ).fetchall()
        return [_review_from_row(row) for row in rows]

    def add_sandbox_check(
        self, backend: str, ok: bool, summary: str, details: Mapping[str, Any], checked_at: datetime
    ) -> None:
        with self._tx() as conn:
            conn.execute(
                "INSERT INTO sandbox_checks (backend, ok, summary, details_json, checked_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (
                    backend,
                    int(ok),
                    summary,
                    json.dumps(dict(details), default=str),
                    _ts(checked_at),
                ),
            )

    def latest_sandbox_check(self, backend: str) -> dict[str, Any] | None:
        with self._read() as conn:
            row = conn.execute(
                "SELECT * FROM sandbox_checks WHERE backend = ? ORDER BY id DESC LIMIT 1",
                (backend,),
            ).fetchone()
        if row is None:
            return None
        return {
            "backend": row["backend"],
            "ok": bool(row["ok"]),
            "summary": row["summary"],
            "details": json.loads(row["details_json"]),
            "checked_at": datetime.fromisoformat(row["checked_at"]),
        }

    def add_model_check(
        self,
        harness: str,
        model: str,
        effort: str | None,
        ok: bool,
        observed: str | None,
        detail: str,
        now: datetime | None = None,
    ) -> None:
        with self._tx() as conn:
            conn.execute(
                "INSERT INTO model_checks (harness, model, effort, ok, observed_model, detail, "
                "checked_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (harness, model, effort, int(ok), observed, detail[:500], _ts(now or utcnow())),
            )

    def model_evidence(self) -> dict[tuple[str, str], dict[str, Any]]:
        """Per (harness, model): last successful use/check, last failed check."""
        evidence: dict[tuple[str, str], dict[str, Any]] = {}
        with self._read() as conn:
            for row in conn.execute(
                "SELECT harness, requested_model, MAX(finished_at) AS at, "
                "MAX(observed_model) AS observed FROM agent_calls "
                "WHERE status = 'done' AND requested_model IS NOT NULL "
                "AND harness IN ('claude-code', 'codex-cli') GROUP BY harness, requested_model"
            ):
                evidence[(row["harness"], row["requested_model"])] = {
                    "last_ok_at": row["at"],
                    "observed": row["observed"],
                }
            for row in conn.execute("SELECT * FROM model_checks ORDER BY id"):
                entry = evidence.setdefault((row["harness"], row["model"]), {})
                if row["ok"]:
                    if (entry.get("last_ok_at") or "") < row["checked_at"]:
                        entry["last_ok_at"] = row["checked_at"]
                    entry["observed"] = row["observed_model"] or entry.get("observed")
                else:
                    entry["last_failed_at"] = row["checked_at"]
                    entry["detail"] = row["detail"]
        return evidence

    def add_quota_snapshot(
        self, harness: str, data: Mapping[str, Any], now: datetime | None = None
    ) -> None:
        with self._tx() as conn:
            conn.execute(
                "INSERT INTO quota_snapshots (harness, data_json, observed_at) VALUES (?, ?, ?)",
                (harness, json.dumps(dict(data), default=str), _ts(now or utcnow())),
            )
            conn.execute(
                "DELETE FROM quota_snapshots WHERE harness = ? AND id NOT IN (SELECT id FROM "
                "quota_snapshots WHERE harness = ? ORDER BY id DESC LIMIT 50)",
                (harness, harness),
            )

    def latest_quota(self, harness: str) -> dict[str, Any] | None:
        with self._read() as conn:
            row = conn.execute(
                "SELECT data_json, observed_at FROM quota_snapshots WHERE harness = ? "
                "ORDER BY id DESC LIMIT 1",
                (harness,),
            ).fetchone()
        if row is None:
            return None
        return {"observed_at": row["observed_at"], **json.loads(row["data_json"])}


def _call_from_row(row: sqlite3.Row) -> AgentCallRecord:
    return AgentCallRecord(
        id=row["id"],
        run_id=row["run_id"],
        task_id=row["task_id"],
        idempotency_key=row["idempotency_key"],
        role=row["role"],
        harness=row["harness"],
        requested_model=row["requested_model"],
        observed_model=row["observed_model"],
        effort=row["effort"],
        session_id=row["session_id"],
        status=row["status"],
        error_category=row["error_category"],
        error_detail=row["error_detail"],
        exit_code=row["exit_code"],
        log_path=row["log_path"],
        started_at=datetime.fromisoformat(row["started_at"]),
        finished_at=_dt(row["finished_at"]),
        kind=row["kind"],
        stream_path=row["stream_path"],
        usage=json.loads(row["usage_json"]) if row["usage_json"] else None,
        duration_seconds=row["duration_seconds"],
        routing=json.loads(row["routing_json"]) if row["routing_json"] else None,
    )


def _test_from_row(row: sqlite3.Row) -> TestRecord:
    return TestRecord(
        id=row["id"],
        task_id=row["task_id"],
        run_id=row["run_id"],
        sha=row["sha"],
        command_id=row["command_id"],
        argv=json.loads(row["argv_json"]),
        status=row["status"],
        exit_code=row["exit_code"],
        log_path=row["log_path"],
        started_at=datetime.fromisoformat(row["started_at"]),
        finished_at=datetime.fromisoformat(row["finished_at"]),
        origin=row["origin"],
        summary=row["summary"],
    )


def _review_from_row(row: sqlite3.Row) -> ReviewRecord:
    return ReviewRecord(
        id=row["id"],
        task_id=row["task_id"],
        run_id=row["run_id"],
        attempt=int(row["attempt"]),
        reviewer_role=row["reviewer_role"],
        harness=row["harness"],
        requested_model=row["requested_model"],
        observed_model=row["observed_model"],
        effort=row["effort"],
        session_id=row["session_id"],
        reviewed_sha=row["reviewed_sha"],
        verdict=Verdict(row["verdict"]),
        summary=row["summary"],
        findings=[Finding.model_validate(f) for f in json.loads(row["findings_json"])],
        profile=row["profile"],
        settings_version=int(row["settings_version"]),
        created_at=datetime.fromisoformat(row["created_at"]),
        independence=row["independence"],
        requested_checks=tuple(json.loads(row["requested_checks_json"])),
        context_complete=None if row["context_complete"] is None else bool(row["context_complete"]),
        missing_context=tuple(json.loads(row["missing_context_json"])),
        coverage=json.loads(row["coverage_json"]) if row["coverage_json"] else None,
    )
