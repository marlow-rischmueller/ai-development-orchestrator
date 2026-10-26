"""New agent roles, isolation flags, live messages, transcripts and the model catalog."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from aido.agents.base import AgentError, PlanRequest, ReviewRequest, WorkerRequest
from aido.agents.catalog import ModelCatalog
from aido.agents.claude import (
    SHELL_TOOLS,
    ClaudeCodePlanner,
    ClaudeCodeReviewer,
    ClaudeCodeWorker,
    LiveMessages,
)
from aido.agents.codex import CodexReviewer, CodexWorker
from aido.agents.process import LaunchError, ProcessResult, run_process
from aido.agents.prompts import QUESTION_MARKER, review_prompt, worker_prompt
from aido.agents.transcript import claude_entries, codex_entries, codex_usage, json_lines
from aido.models import ErrorCategory, Finding, ProjectSettings, Verdict
from aido.sandbox.backend import CodexSandbox, SandboxSpec, profile_overrides


class FakeRunner:
    def __init__(self, stdout: str, code: int = 0, side_effect=None) -> None:  # noqa: ANN001
        self.result = ProcessResult(code, stdout, "", False, False, 1.0)
        self.side_effect = side_effect
        self.calls: list[dict] = []

    def __call__(self, argv, **kwargs) -> ProcessResult:  # noqa: ANN001
        live = kwargs.get("live_input")
        if live is not None:
            written: list[str] = []
            live.start(written.append)
            kwargs["stdin_text"] = "".join(written)
        self.calls.append({"argv": list(argv), **kwargs})
        if self.side_effect:
            self.side_effect(argv, kwargs)
        return self.result


def result_line(**extra: object) -> str:
    event = {"type": "result", "subtype": "success", "is_error": False, "session_id": "s-9"}
    event.update(extra)
    return json.dumps(event)


def request(tmp_path: Path, **kw: object) -> WorkerRequest:
    values: dict = dict(
        task_key="T1",
        title="Parser",
        description="d",
        acceptance="a",
        worktree=tmp_path,
        branch="aido/task/t1",
        attempt=1,
        kind="implement",
        model="sonnet",
        effort="high",
    )
    values.update(kw)
    return WorkerRequest(**values)


def review(tmp_path: Path, **kw: object) -> ReviewRequest:
    values: dict = dict(
        task_key="T1",
        title="Parser",
        description="d",
        acceptance="a",
        checkout=tmp_path,
        base_sha="a" * 40,
        sha="b" * 40,
        diff="+x",
        diff_truncated=False,
        attempt=2,
        test_summary="python-unittest: passed",
        work_dir=tmp_path / "io",
    )
    values.update(kw)
    return ReviewRequest(**values)


# --- Claude worker: isolation, resume, questions --------------------------------------------


def test_isolated_claude_worker_is_restricted_and_may_only_run_the_wrapper(tmp_path: Path) -> None:
    runner = FakeRunner(result_line(result="ok"))
    worker = ClaudeCodeWorker(command=["claude"], runner=runner, env={})
    worker.implement(
        request(
            tmp_path,
            isolation="sandbox",
            self_test=("aido", "sandbox-test"),
            extra_env={"AIDO_SANDBOX_SPEC": "x.json"},
        )
    )
    call = runner.calls[0]
    argv = call["argv"]
    assert "--restricted" in argv and "--setting-sources" not in argv
    tools = argv[argv.index("--tools") + 1].split(",")
    assert set(tools) == {"Read", "Edit", "Write", "Glob", "Grep", *SHELL_TOOLS}
    allowed = argv[argv.index("--allowedTools") + 1 :]
    shell_rules = [a for a in allowed if "(" in a]
    assert shell_rules == [f"{t}(aido sandbox-test)" for t in SHELL_TOOLS]  # no git, no wildcard
    assert call["env"]["AIDO_SANDBOX_SPEC"] == "x.json"
    assert "sandbox" in call["stdin_text"]


def test_worker_without_self_test_gets_no_test_shell(tmp_path: Path) -> None:
    runner = FakeRunner(result_line(result="ok"))
    ClaudeCodeWorker(command=["claude"], runner=runner, env={}).implement(
        request(tmp_path, isolation="sandbox", self_test=None)
    )
    argv = runner.calls[0]["argv"]
    assert argv[argv.index("--tools") + 1] == "Read,Edit,Write,Glob,Grep"
    assert "Do not run tests" in runner.calls[0]["stdin_text"]


def test_correction_resumes_session_with_a_compact_prompt(tmp_path: Path) -> None:
    runner = FakeRunner(result_line(result="fixed"))
    finding = Finding(severity="high", file="a.py", line=2, title="bug", explanation="x")
    ClaudeCodeWorker(command=["claude"], runner=runner, env={}).implement(
        request(tmp_path, kind="correct", attempt=2, feedback=(finding,), resume_session_id="s-1")
    )
    argv = runner.calls[0]["argv"]
    assert argv[argv.index("--resume") + 1] == "s-1" and "--session-id" not in argv
    prompt = json.loads(runner.calls[0]["stdin_text"])["message"]["content"][0]["text"]
    assert "a.py:2 - bug" in prompt
    assert "## Acceptance criteria" not in prompt  # the session already knows the task


def test_worker_question_is_detected(tmp_path: Path) -> None:
    runner = FakeRunner(result_line(result=f"{QUESTION_MARKER} Welche Datenbank?"))
    result = ClaudeCodeWorker(command=["claude"], runner=runner, env={}).implement(
        request(tmp_path)
    )
    assert result.question == "Welche Datenbank?"


def test_live_messages_are_forwarded_until_the_turn_ends() -> None:
    class Channel:
        def __init__(self) -> None:
            self.queue = [("m1", "Bitte auch README anpassen")]
            self.done: list[str] = []

        def pending(self) -> list[tuple[str, str]]:
            items, self.queue = self.queue, []
            return items

        def delivered(self, message_id: str) -> None:
            self.done.append(message_id)

    channel = Channel()
    live = LiveMessages("Task prompt", channel)
    written: list[str] = []
    live.start(written.append)
    assert json.loads(written[0])["message"]["content"][0]["text"] == "Task prompt"
    assert live.tick('{"type":"assistant","message":{"content":[]}}\n', written.append) is False
    assert channel.done == ["m1"] and "README" in written[1]
    assert live.tick(result_line() + "\n", written.append) is True  # turn over, nothing pending


def test_live_input_keeps_stdin_open_until_closed(tmp_path: Path) -> None:
    script = (
        "import sys\n"
        "for line in sys.stdin:\n"
        "    print('got ' + line.strip(), flush=True)\n"
        "print('eof', flush=True)\n"
    )

    class Echo:
        def __init__(self) -> None:
            self.sent = 0

        def start(self, write) -> None:  # noqa: ANN001
            write("first\n")

        def tick(self, new_output: str, write) -> bool:  # noqa: ANN001
            if "got first" in new_output and not self.sent:
                self.sent = 1
                write("second\n")
            return "got second" in new_output

    result = run_process(
        [sys.executable, "-c", script],
        cwd=tmp_path,
        timeout=30,
        live_input=Echo(),
        stream_path=tmp_path / "s.jsonl",
        poll_interval=0.1,
    )
    assert result.stdout.split() == ["got", "first", "got", "second", "eof"]
    assert "eof" in (tmp_path / "s.jsonl").read_text(encoding="utf-8")


# --- Claude reviewer and planner --------------------------------------------------------------


def test_claude_reviewer_is_read_only_and_structured(tmp_path: Path) -> None:
    verdict = {"verdict": "approved", "summary": "gut", "findings": []}
    runner = FakeRunner(result_line(structured_output=verdict, result=json.dumps(verdict)))
    result = ClaudeCodeReviewer(command=["claude"], runner=runner, env={}).review(review(tmp_path))
    assert result.verdict is Verdict.APPROVED
    argv = runner.calls[0]["argv"]
    assert "--restricted" in argv and "--no-session-persistence" in argv
    assert argv[argv.index("--tools") + 1] == "Read,Grep,Glob"
    assert "--permission-mode" not in argv  # no edits possible at all
    schema = json.loads(argv[argv.index("--json-schema") + 1])
    assert schema["required"] == [
        "verdict",
        "summary",
        "findings",
        "requested_checks",
        "context_complete",
        "missing_context",
    ]
    assert result.requested_checks == ()  # older answers without the field still parse
    assert result.context_complete is None  # not stated: AIDO's own coverage decides
    bad = FakeRunner(result_line(structured_output={"verdict": "maybe"}))
    with pytest.raises(AgentError) as excinfo:
        ClaudeCodeReviewer(command=["claude"], runner=bad, env={}).review(review(tmp_path))
    assert excinfo.value.category is ErrorCategory.BAD_OUTPUT


def test_claude_planner_returns_the_structured_plan(tmp_path: Path) -> None:
    plan = {"summary": "s", "tasks": [], "risks": [], "questions": [], "assumptions": []}
    runner = FakeRunner(result_line(structured_output=plan))
    result = ClaudeCodePlanner(command=["claude"], runner=runner, env={}).plan(
        PlanRequest(project_name="p", repo=tmp_path, request_text="Baue X")
    )
    assert result.plan == plan
    assert "Baue X" in runner.calls[0]["stdin_text"]


# --- Codex roles and its sandbox profile -------------------------------------------------------


FEATURES = ["shell_tool", "browser_use", "computer_use", "in_app_browser", "apps", "plugins"]


def test_isolated_codex_reviewer_runs_without_any_shell(tmp_path: Path) -> None:
    verdict = {"verdict": "approved", "summary": "ok", "findings": []}

    def write(argv, _kwargs) -> None:  # noqa: ANN001
        Path(argv[argv.index("-o") + 1]).write_text(json.dumps(verdict), encoding="utf-8")

    runner = FakeRunner(
        '{"type":"turn.completed","usage":{"input_tokens":5,"output_tokens":2}}',
        side_effect=write,
    )
    result = CodexReviewer(command=["codex"], runner=runner, env={}, features=FEATURES).review(
        review(tmp_path, isolation="sandbox", file_contents=(("calc.py", "def f(): pass"),))
    )
    argv = runner.calls[0]["argv"]
    assert argv[argv.index("--sandbox") + 1] == "read-only"
    assert argv[argv.index("shell_tool") - 1] == "--disable"
    assert "def f(): pass" in runner.calls[0]["stdin_text"]  # files come with the prompt
    assert result.usage == {
        "input_tokens": 5,
        "output_tokens": 2,
        "turns": 1,
        "source": "codex-cli",
    }
    old = CodexReviewer(command=["codex"], runner=runner, env={}, features=["apps"])
    with pytest.raises(AgentError) as excinfo:
        old.review(review(tmp_path, isolation="sandbox"))
    assert excinfo.value.category is ErrorCategory.POLICY_BLOCK


def test_codex_worker_writes_only_in_its_worktree_and_resumes(tmp_path: Path) -> None:
    def write(argv, _kwargs) -> None:  # noqa: ANN001
        Path(argv[argv.index("-o") + 1]).write_text("Erledigt.", encoding="utf-8")

    stdout = '{"type":"thread.started","thread_id":"th-7"}\n{"type":"turn.completed","usage":{}}'
    runner = FakeRunner(stdout, side_effect=write)
    worker = CodexWorker(command=["codex"], runner=runner, env={}, features=FEATURES)
    result = worker.implement(request(tmp_path, log_path=tmp_path / "logs" / "w.log"))
    assert result.summary == "Erledigt." and result.session_id == "th-7"
    argv = runner.calls[0]["argv"]
    assert argv[argv.index("--sandbox") + 1] == "workspace-write"
    assert argv[argv.index("-C") + 1] == str(tmp_path) and "--ephemeral" not in argv
    worker.implement(
        request(
            tmp_path,
            kind="correct",
            resume_session_id="th-7",
            log_path=tmp_path / "logs" / "w2.log",
        )
    )
    resumed = runner.calls[1]["argv"]
    assert resumed[1:4] == ["exec", "resume", "th-7"] and "--sandbox" not in resumed
    assert "Use shell commands to read and edit files" in runner.calls[0]["stdin_text"]
    assert "exactly this command" not in runner.calls[0]["stdin_text"]
    with pytest.raises(AgentError) as excinfo:
        worker.implement(request(tmp_path, isolation="sandbox"))
    assert "nicht vollständig isolieren" in str(excinfo.value)


def test_sandbox_profile_refuses_unsafe_paths_and_wraps_commands(tmp_path: Path) -> None:
    with pytest.raises(Exception, match="cannot be used"):
        profile_overrides("p", "read", [Path("C:/it's")])
    sandbox = CodexSandbox(command=["codex"])
    argv = sandbox.wrap([sys.executable, "-m", "unittest"], SandboxSpec(workspace=tmp_path))
    assert argv[:2] == ["codex", "sandbox"]
    assert argv[argv.index("-C") + 1] == str(tmp_path)
    assert argv[argv.index("--") + 1 :] == [sys.executable, "-m", "unittest"]
    assert any(str(Path(sys.executable).parent) in a for a in argv if a.startswith("permissions."))


# --- transcripts --------------------------------------------------------------------------------


def test_transcripts_are_readable_and_redacted() -> None:
    claude = json_lines(
        "\n".join(
            [
                json.dumps({"type": "system", "subtype": "init", "model": "claude-sonnet-5-5"}),
                json.dumps(
                    {
                        "type": "assistant",
                        "message": {
                            "content": [
                                {"type": "text", "text": "Ich lese die Datei."},
                                {
                                    "type": "tool_use",
                                    "name": "Read",
                                    "input": {"file_path": "src/a.py"},
                                },
                            ]
                        },
                    }
                ),
                json.dumps(
                    {
                        "type": "user",
                        "message": {
                            "content": [
                                {
                                    "type": "tool_result",
                                    "content": "token ghp_abcdefghijklmnopqrstuvwxyz123",
                                },
                            ]
                        },
                    }
                ),
                result_line(result="Fertig."),
            ]
        )
    )
    entries = claude_entries(claude)
    assert [e.kind for e in entries] == ["info", "text", "tool", "tool_result", "result"]
    assert entries[2].text == "Read: src/a.py"
    assert "ghp_" not in entries[3].detail and "[REDACTED]" in entries[3].detail
    codex = json_lines(
        '{"type":"item.started","item":{"type":"command_execution","command":"pytest"}}\n'
        '{"type":"item.completed","item":{"type":"command_execution","exit_code":1,'
        '"aggregated_output":"1 failed"}}\n'
        '{"type":"turn.completed","usage":{"input_tokens":10,"cached_input_tokens":4,'
        '"output_tokens":3}}'
    )
    kinds = [e.kind for e in codex_entries(codex)]
    assert kinds == ["tool", "error", "result"]
    assert codex_usage(codex)["cached_input_tokens"] == 4


# --- model catalog --------------------------------------------------------------------------------


HELP = """Options:
  --model <model>                       Model for the current session. Provide
                                        an alias for the latest model (e.g.
                                        'fable', 'opus', or 'sonnet') or a
                                        model's full name.
  --no-chrome                           Disable
"""


def catalog(tmp_path: Path, evidence: dict | None = None) -> ModelCatalog:
    home = tmp_path / "codex"
    home.mkdir()
    (home / "models_cache.json").write_text(
        json.dumps(
            {
                "fetched_at": "2026-10-25T10:00:00Z",
                "identity": "do-not-read",
                "models": [
                    {
                        "slug": "gpt-6.1-sol",
                        "display_name": "GPT-6.1-Sol",
                        "visibility": "list",
                        "supported_reasoning_levels": [{"effort": "low"}, {"effort": "high"}],
                        "default_reasoning_level": "low",
                    },
                    {"slug": "secret-internal", "visibility": "hide"},
                ],
            }
        ),
        encoding="utf-8",
    )

    def runner(argv, **_kw) -> ProcessResult:  # noqa: ANN001
        return ProcessResult(0, HELP, "", False, False, 0.1)

    def which(name: str) -> list[str]:
        if name not in ("claude", "codex"):
            raise LaunchError("missing")
        return [name]

    return ModelCatalog(
        evidence=lambda: evidence or {},
        runner=runner,
        codex_home=home,
        which=which,
        extra_models={"codex-cli": ["gpt-next"]},
    )


def test_catalog_lists_only_what_the_cli_reports(tmp_path: Path) -> None:
    cat = catalog(tmp_path)
    claude, codex = cat.harnesses()
    by_id = {m.id: m for m in claude.models}
    assert [by_id[a].status for a in ("fable", "opus", "sonnet")] == ["listed"] * 3
    assert by_id["haiku"].status == "unverified" and not by_id["haiku"].runnable
    ids = {m.id: m for m in codex.models}
    assert "secret-internal" not in ids
    assert ids["gpt-6.1-sol"].efforts == ("low", "high") and ids["gpt-6.1-sol"].runnable
    assert ids["gpt-next"].status == "configured" and not ids["gpt-next"].runnable
    assert cat.check_selection("codex-cli", "gpt-6.1-sol", "high") is None
    assert "nicht unterstützt" in cat.check_selection("codex-cli", "gpt-6.1-sol", "xhigh")
    assert "nicht bekannt" in cat.check_selection("codex-cli", "gpt-4", "high")
    assert "testen" in cat.check_selection("claude-code", "haiku", "low")


def test_catalog_marks_checked_and_failed_models(tmp_path: Path) -> None:
    cat = catalog(
        tmp_path,
        {
            ("claude-code", "haiku"): {"last_ok_at": "2026-10-25T10:00:00+00:00"},
            ("codex-cli", "gpt-next"): {
                "last_failed_at": "2026-10-25T11:00:00+00:00",
                "detail": "model not found",
            },
        },
    )
    assert cat.find("claude-code", "haiku").status == "verified"
    assert cat.find("codex-cli", "gpt-next").status == "failed"


def test_effort_must_match_the_chosen_cli() -> None:
    ProjectSettings(worker_harness="codex-cli", worker_effort="minimal")
    with pytest.raises(ValueError, match="not supported by Claude Code"):
        ProjectSettings(worker_harness="claude-code", worker_effort="minimal")
    with pytest.raises(ValueError, match="not supported by Claude Code"):
        ProjectSettings(worker_harness="claude-code", worker_effort="ultra")
    with pytest.raises(ValueError, match="not supported by Codex CLI"):
        ProjectSettings(reviewer_harness="codex-cli", reviewer_effort="extreme")
    # codex-cli 0.164 reports max/ultra for its current models; "auto" lets AIDO choose.
    ProjectSettings(reviewer_harness="codex-cli", reviewer_effort="max")
    ProjectSettings(worker_model="auto", worker_effort="auto")
    with pytest.raises(ValueError, match="highest automatic effort"):
        ProjectSettings(worker_harness="claude-code", worker_auto_max_effort="ultra")


def test_prompts_ask_reviewer_not_to_rerun_tests_and_show_increment(tmp_path: Path) -> None:
    text = review_prompt(
        review(tmp_path, previous_sha="c" * 40, incremental_diff="+fix", test_output="OK")
    )
    assert "Do not run the test suite" in text
    assert "+fix" in text and "c" * 40 in text
    assert "German" in text
    assert QUESTION_MARKER in worker_prompt(request(tmp_path))
