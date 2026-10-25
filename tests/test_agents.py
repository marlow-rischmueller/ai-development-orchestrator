"""Claude/Codex adapters, process launching and limit classification (subprocesses faked)."""

from __future__ import annotations

import json
import sys
import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from aido.agents.base import AgentError, ReviewRequest, WorkerRequest
from aido.agents.claude import SHELL_TOOLS, ClaudeCodeWorker
from aido.agents.codex import CodexReviewer
from aido.agents.limits import backoff_delay, classify_failure, parse_reset_time
from aido.agents.process import (
    LaunchError,
    ProcessResult,
    api_key_violations,
    check_cmd_safe,
    minimal_env,
    npm_shim_target,
    redact,
    resolve_command,
    run_process,
    sanitized_env,
)
from aido.engine.window import next_window_start, within_window
from aido.models import ErrorCategory, Finding, Verdict

NOW = datetime(2026, 10, 25, 12, 0, tzinfo=UTC)
FEATURES = ["shell_tool", "browser_use", "computer_use", "in_app_browser", "apps", "plugins"]


class FakeRunner:
    def __init__(self, result: ProcessResult, side_effect=None) -> None:  # noqa: ANN001
        self.result = result
        self.side_effect = side_effect
        self.calls: list[dict] = []

    def __call__(self, argv, **kwargs) -> ProcessResult:  # noqa: ANN001
        live = kwargs.get("live_input")
        if live is not None:
            written: list[str] = []
            live.start(written.append)
            kwargs["stdin_text"] = "".join(written)
            kwargs["live_written"] = written
        self.calls.append({"argv": list(argv), **kwargs})
        if self.side_effect:
            self.side_effect(argv, kwargs)
        return self.result


def ok(stdout: str = "", stderr: str = "", code: int = 0) -> ProcessResult:
    return ProcessResult(code, stdout, stderr, False, False, 1.0)


def worker_request(tmp_path: Path, **kw) -> WorkerRequest:  # noqa: ANN003
    values = dict(
        task_key="T1",
        title="Add parser",
        description="desc",
        acceptance="acc",
        worktree=tmp_path,
        branch="aido/task/t1",
        attempt=1,
        kind="implement",
        test_command=("python", "-m", "pytest", "-q"),
        model="sonnet",
        effort="high",
    )
    values.update(kw)
    return WorkerRequest(**values)


def review_request(tmp_path: Path) -> ReviewRequest:
    return ReviewRequest(
        task_key="T1",
        title="Add parser",
        description="desc",
        acceptance="acc",
        checkout=tmp_path / "checkout",
        base_sha="a" * 40,
        sha="b" * 40,
        diff="+x",
        diff_truncated=False,
        attempt=1,
        test_summary="passed",
        model="gpt-6.1-sol",
        effort="high",
        work_dir=tmp_path / "io",
    )


CLAUDE_OK = "\n".join(
    json.dumps(e)
    for e in (
        {"type": "system", "subtype": "init", "model": "claude-sonnet-5-5"},
        {
            "type": "rate_limit_event",
            "rate_limit_info": {
                "status": "allowed",
                "resetsAt": 1792968000,
                "rateLimitType": "five_hour",
                "unifiedWindows": {
                    "five_hour": {"utilization": 0.16, "resetsAt": 1792968000, "status": "allowed"},
                    "seven_day": {"utilization": 0.32, "resetsAt": 1793257200, "status": "allowed"},
                },
            },
        },
        {
            "type": "assistant",
            "message": {
                "content": [{"type": "tool_use", "name": "Read", "input": {"file_path": "a.py"}}]
            },
        },
        {
            "type": "result",
            "subtype": "success",
            "is_error": False,
            "result": "Implemented.",
            "session_id": "s-1",
            "num_turns": 3,
            "usage": {"input_tokens": 10, "output_tokens": 4, "cache_read_input_tokens": 100},
            "modelUsage": {"claude-sonnet-5-5": {"outputTokens": 4}},
        },
    )
)


# --- Claude worker ------------------------------------------------------------


def test_claude_worker_uses_safe_flags_and_stdin(tmp_path: Path) -> None:
    runner = FakeRunner(ok(CLAUDE_OK))
    worker = ClaudeCodeWorker(command=["claude.exe"], runner=runner, env={})
    result = worker.implement(worker_request(tmp_path, self_test=("python", "-m", "pytest", "-q")))
    assert result.summary == "Implemented."
    assert result.observed_model == "claude-sonnet-5-5"
    call = runner.calls[0]
    argv = call["argv"]
    assert argv[:4] == ["claude.exe", "-p", "--output-format", "stream-json"]
    for flag in (
        "--input-format",
        "--permission-mode",
        "--permission-prompts",
        "--setting-sources",
        "--strict-mcp-config",
        "--session-id",
        "--tools",
        "--allowedTools",
        "--disallowedTools",
    ):
        assert flag in argv
    assert argv[argv.index("--permission-mode") + 1] == "acceptEdits"
    assert "bypassPermissions" not in argv and "--dangerously-skip-permissions" not in argv
    shell = SHELL_TOOLS[0]
    assert f"{shell}(python -m pytest -q *)" in argv
    assert shell not in argv[argv.index("--allowedTools") :]  # never unrestricted shell
    assert result.usage["output_tokens"] == 4 and result.usage["cached_input_tokens"] == 100
    assert result.rate_limits["windows"]["five_hour"]["utilization"] == 0.16
    # The prompt never appears on the command line.
    assert "Add parser" in call["stdin_text"]
    assert not any("Add parser" in a for a in argv)
    assert call["cwd"] == tmp_path


def test_claude_worker_strips_api_keys_from_child_env(tmp_path: Path) -> None:
    runner = FakeRunner(ok(CLAUDE_OK))
    ClaudeCodeWorker(command=["claude"], runner=runner, env={"PATH": "x"}).implement(
        worker_request(tmp_path)
    )
    env = runner.calls[0]["env"]
    assert "ANTHROPIC_API_KEY" not in env and env["PATH"] == "x"


def test_claude_worker_refuses_with_api_key(tmp_path: Path) -> None:
    runner = FakeRunner(ok(CLAUDE_OK))
    worker = ClaudeCodeWorker(
        command=["claude"], runner=runner, env={"ANTHROPIC_API_KEY": "sk-ant-secret-123456789"}
    )
    with pytest.raises(AgentError) as excinfo:
        worker.implement(worker_request(tmp_path))
    assert excinfo.value.category is ErrorCategory.POLICY_BLOCK
    assert "sk-ant" not in str(excinfo.value)
    assert runner.calls == []


@pytest.mark.parametrize(
    ("payload", "category"),
    [
        (
            {
                "type": "result",
                "subtype": "success",
                "is_error": True,
                "result": "Claude AI usage limit reached|1761404400",
            },
            ErrorCategory.RATE_LIMIT,
        ),
        (
            {
                "type": "result",
                "subtype": "success",
                "is_error": True,
                "result": "You've hit your weekly limit · resets Oct 30",
            },
            ErrorCategory.WEEKLY_LIMIT,
        ),
        (
            {
                "type": "result",
                "subtype": "success",
                "is_error": True,
                "result": "Invalid API key · Please run /login",
            },
            ErrorCategory.AUTH_EXPIRED,
        ),
        (
            {
                "type": "result",
                "subtype": "error_during_execution",
                "is_error": True,
                "result": "boom",
            },
            ErrorCategory.TOOL_CRASH,
        ),
    ],
)
def test_claude_errors_are_classified(tmp_path: Path, payload: dict, category) -> None:  # noqa: ANN001
    runner = FakeRunner(ok(json.dumps(payload), code=1))
    worker = ClaudeCodeWorker(command=["claude"], runner=runner, env={})
    with pytest.raises(AgentError) as excinfo:
        worker.implement(worker_request(tmp_path))
    assert excinfo.value.category is category
    if "|1761404400" in payload["result"]:
        assert excinfo.value.reset_at == datetime.fromtimestamp(1761404400, UTC)


def test_claude_timeout_and_garbage(tmp_path: Path) -> None:
    worker = ClaudeCodeWorker(
        command=["claude"], runner=FakeRunner(ProcessResult(None, "", "", True, False, 9)), env={}
    )
    with pytest.raises(AgentError) as excinfo:
        worker.implement(worker_request(tmp_path))
    assert excinfo.value.category is ErrorCategory.TIMEOUT
    worker = ClaudeCodeWorker(command=["claude"], runner=FakeRunner(ok("not json", code=2)), env={})
    with pytest.raises(AgentError) as excinfo:
        worker.implement(worker_request(tmp_path))
    assert excinfo.value.category is ErrorCategory.TOOL_CRASH


def test_claude_login_check(tmp_path: Path) -> None:
    status = {
        "loggedIn": True,
        "authMethod": "claude.ai",
        "subscriptionType": "pro",
        "email": "someone@example.invalid",
    }
    worker = ClaudeCodeWorker(command=["claude"], runner=FakeRunner(ok(json.dumps(status))), env={})
    description = worker.check_login(tmp_path)
    assert description == "claude.ai login (pro)"
    assert "@" not in description
    status["authMethod"] = "api_key"
    worker = ClaudeCodeWorker(command=["claude"], runner=FakeRunner(ok(json.dumps(status))), env={})
    with pytest.raises(AgentError) as excinfo:
        worker.check_login(tmp_path)
    assert excinfo.value.category is ErrorCategory.POLICY_BLOCK


# --- Codex reviewer ------------------------------------------------------------


def write_last_message(content: dict | None):  # noqa: ANN201
    def effect(argv, kwargs) -> None:  # noqa: ANN001
        if content is not None:
            Path(argv[argv.index("-o") + 1]).write_text(json.dumps(content), encoding="utf-8")

    return effect


def test_codex_reviewer_read_only_structured_review(tmp_path: Path) -> None:
    verdict = {
        "verdict": "changes_requested",
        "summary": "one bug",
        "findings": [
            {
                "severity": "high",
                "file": "a.py",
                "line": 3,
                "title": "off by one",
                "explanation": "loop skips last",
            }
        ],
    }
    runner = FakeRunner(
        ok('{"type":"thread.started","thread_id":"th-1"}\n'),
        side_effect=write_last_message(verdict),
    )
    reviewer = CodexReviewer(command=["node", "codex.js"], runner=runner, env={}, features=FEATURES)
    result = reviewer.review(review_request(tmp_path))
    assert result.verdict is Verdict.CHANGES_REQUESTED
    assert result.findings == (
        Finding(
            severity="high", file="a.py", line=3, title="off by one", explanation="loop skips last"
        ),
    )
    assert result.session_id == "th-1"
    argv = runner.calls[0]["argv"]
    assert argv[:3] == ["node", "codex.js", "exec"]
    assert argv[argv.index("--sandbox") + 1] == "read-only"
    assert "--ephemeral" in argv
    for tool in ("browser_use", "computer_use", "plugins"):
        assert argv[argv.index(tool) - 1] == "--disable"
    assert "shell_tool" not in argv  # a trusted project's reviewer may read and run tests
    assert "--dangerously-bypass-approvals-and-sandbox" not in argv
    assert argv[-1] == "-"
    assert "model_reasoning_effort=high" in argv
    schema = json.loads(Path(argv[argv.index("--output-schema") + 1]).read_text("utf-8"))
    assert schema["properties"]["verdict"]["enum"] == ["approved", "changes_requested"]
    assert "b" * 40 in runner.calls[0]["stdin_text"]


def test_codex_failures(tmp_path: Path) -> None:
    events = (
        '{"type":"thread.started","thread_id":"t"}\n'
        '{"type":"error","message":"You\'ve hit your usage limit. Try again in 2 hours 5 '
        'minutes."}\n'
    )
    reviewer = CodexReviewer(
        command=["codex"], runner=FakeRunner(ok(events, code=1)), env={}, features=FEATURES
    )
    with pytest.raises(AgentError) as excinfo:
        reviewer.review(review_request(tmp_path))
    assert excinfo.value.category is ErrorCategory.RATE_LIMIT
    assert excinfo.value.reset_at is not None
    bad = CodexReviewer(
        command=["codex"],
        env={},
        features=FEATURES,
        runner=FakeRunner(ok(), side_effect=write_last_message({"x": 1})),
    )
    with pytest.raises(AgentError) as excinfo:
        bad.review(review_request(tmp_path))
    assert excinfo.value.category is ErrorCategory.BAD_OUTPUT


def test_codex_login_check(tmp_path: Path) -> None:
    good = CodexReviewer(
        command=["codex"], runner=FakeRunner(ok("Logged in using ChatGPT\n")), env={}
    )
    assert good.check_login(tmp_path) == "ChatGPT login"
    key = CodexReviewer(
        command=["codex"], runner=FakeRunner(ok("Logged in using an API key")), env={}
    )
    with pytest.raises(AgentError) as excinfo:
        key.check_login(tmp_path)
    assert excinfo.value.category is ErrorCategory.POLICY_BLOCK
    with pytest.raises(AgentError):
        CodexReviewer(
            command=["codex"], runner=FakeRunner(ok()), env={"OPENAI_API_KEY": "sk-x"}
        ).check_login(tmp_path)


# --- process launching ----------------------------------------------------------


def test_npm_shim_is_resolved_to_node_script(tmp_path: Path) -> None:
    shim_dir = tmp_path / "npm"
    script = shim_dir / "node_modules" / "@openai" / "codex" / "bin" / "codex.js"
    script.parent.mkdir(parents=True)
    script.write_text("// js", encoding="utf-8")
    shim = shim_dir / "codex.cmd"
    shim.write_text(
        '@ECHO off\r\nendLocal & goto #_undefined_# 2>NUL || title %COMSPEC% & "%_prog%"  '
        '"%dp0%\\node_modules\\@openai\\codex\\bin\\codex.js" %*\r\n',
        encoding="utf-8",
    )
    assert npm_shim_target(shim) == script.resolve()
    lookup = {"codex": str(shim), "node": "C:/nodejs/node.exe"}
    assert resolve_command("codex", which=lookup.get) == [
        "C:/nodejs/node.exe",
        str(script.resolve()),
    ]


def test_powershell_scripts_and_unsafe_cmd_args_are_refused(tmp_path: Path) -> None:
    with pytest.raises(LaunchError):
        resolve_command("tool", which=lambda _n: str(tmp_path / "tool.ps1"))
    with pytest.raises(LaunchError):
        check_cmd_safe(["C:/x/npm.cmd", "test", "&", "calc"])
    check_cmd_safe(["C:/x/npm.cmd", "test"])
    check_cmd_safe(["/usr/bin/env", "a&b"])  # no shell involved for real executables


def test_api_key_detection_and_sanitizing() -> None:
    env = {"ANTHROPIC_API_KEY": "v", "OPENAI_API_KEY": "", "PATH": "p", "CODEX_API_KEY": "c"}
    assert api_key_violations(env) == ["ANTHROPIC_API_KEY", "CODEX_API_KEY"]
    assert sanitized_env(env) == {"PATH": "p"}
    others = {
        "GH_TOKEN": "g",
        "GITHUB_TOKEN": "g",
        "AWS_SECRET_ACCESS_KEY": "a",
        "DB_PASSWORD": "p",
        "CLAUDE_CODE_OAUTH_TOKEN": "keep",
        "PATH": "p",
        "HOME": "h",
    }
    assert sanitized_env(others) == {"CLAUDE_CODE_OAUTH_TOKEN": "keep", "PATH": "p", "HOME": "h"}
    assert minimal_env({"PATH": "p", "GH_TOKEN": "g", "SystemRoot": "C:/W", "FOO": "x"}) == {
        "SYSTEMROOT": "C:/W",
        "PATH": "p",
    }


def test_redaction() -> None:
    text = (
        "key sk-ant-api03-abcdefghijklmnop and ghp_abcdefghijklmnopqrstuvwxyz12 "
        "Bearer abcdefghijklmnopqrstuvwxyz"
    )
    cleaned = redact(text)
    assert "abcdefghijklmnop" not in cleaned
    assert cleaned.count("[REDACTED]") == 3


def test_run_process_captures_output_and_honours_timeout_and_cancel(tmp_path: Path) -> None:
    result = run_process(
        [sys.executable, "-c", "import sys; print(sys.stdin.read().upper())"],
        cwd=tmp_path,
        timeout=30,
        stdin_text="hello",
        log_path=tmp_path / "log.txt",
    )
    assert result.exit_code == 0 and result.stdout.strip() == "HELLO"
    assert "HELLO" in (tmp_path / "log.txt").read_text(encoding="utf-8")
    slow = [sys.executable, "-c", "import time; time.sleep(60)"]
    timed = run_process(slow, cwd=tmp_path, timeout=1, poll_interval=0.1)
    assert timed.timed_out and timed.exit_code is None
    cancel = threading.Event()
    threading.Timer(0.5, cancel.set).start()
    cancelled = run_process(slow, cwd=tmp_path, timeout=30, cancel=cancel, poll_interval=0.1)
    assert cancelled.cancelled and cancelled.duration_seconds < 20


# --- limits and windows ------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "category"),
    [
        ("Claude AI usage limit reached|1761404400", ErrorCategory.RATE_LIMIT),
        ("5-hour limit reached ∙ resets 3pm", ErrorCategory.RATE_LIMIT),
        ("You have reached your weekly usage limit", ErrorCategory.WEEKLY_LIMIT),
        ("error: 429 Too Many Requests", ErrorCategory.RATE_LIMIT),
        ("401 Unauthorized", ErrorCategory.AUTH_EXPIRED),
        ("getaddrinfo ENOTFOUND api.anthropic.com", ErrorCategory.NETWORK_ERROR),
        ("something odd", ErrorCategory.UNKNOWN),
    ],
)
def test_failure_classification(text: str, category: ErrorCategory) -> None:
    assert classify_failure(text) is category


def test_reset_time_parsing() -> None:
    assert parse_reset_time("usage limit reached|1761404400", NOW) == datetime.fromtimestamp(
        1761404400, UTC
    )
    assert parse_reset_time("Try again in 2 hours 13 minutes", NOW) == NOW + timedelta(
        hours=2, minutes=13
    )
    # 3pm Berlin on 2026-10-25 (CET, UTC+1) = 14:00 UTC
    assert parse_reset_time("limit reached · resets 3pm (Europe/Berlin)", NOW) == datetime(
        2026, 10, 25, 14, 0, tzinfo=UTC
    )
    assert parse_reset_time("rate limited", NOW) is None


def test_backoff_is_conservative() -> None:
    assert backoff_delay(ErrorCategory.RATE_LIMIT, 0) == timedelta(minutes=30)
    assert backoff_delay(ErrorCategory.RATE_LIMIT, 5) == timedelta(hours=2)
    assert backoff_delay(ErrorCategory.WEEKLY_LIMIT, 0) == timedelta(hours=6)


def test_time_window_across_midnight_and_dst() -> None:
    tz = "Europe/Berlin"
    # 2026-03-29: clocks jump 02:00 -> 03:00 in Berlin.
    before_spring = datetime(2026, 3, 28, 22, 0, tzinfo=UTC)  # 23:00 CET
    assert within_window(before_spring, "22:00", "06:00", tz)
    assert next_window_start(before_spring, "22:00", tz) == datetime(2026, 3, 29, 20, 0, tzinfo=UTC)
    # 2026-10-25: clocks fall back 03:00 -> 02:00; 22:00 CET = 21:00 UTC.
    autumn = datetime(2026, 10, 25, 12, 0, tzinfo=UTC)
    assert not within_window(autumn, "22:00", "06:00", tz)
    assert next_window_start(autumn, "22:00", tz) == datetime(2026, 10, 25, 21, 0, tzinfo=UTC)
    assert within_window(datetime(2026, 10, 26, 4, 30, tzinfo=UTC), "22:00", "06:00", tz)
    assert not within_window(datetime(2026, 10, 26, 5, 0, tzinfo=UTC), "22:00", "06:00", tz)
    assert within_window(autumn, None, None, tz)
