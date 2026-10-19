from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

import pytest

from aido.doctor import (
    MAX_VERSION_LENGTH,
    TOOLS,
    CheckResult,
    Status,
    ToolSpec,
    check_python,
    check_tool,
    has_blocking_failure,
    run_checks,
    sanitize_version,
)

GIT = ToolSpec(name="Git", executable="git", required=True)
CLAUDE = ToolSpec(name="Claude Code CLI", executable="claude", required=False)


class FakeRun:
    """Records subprocess invocations and returns a canned result."""

    def __init__(
        self,
        stdout: str = "",
        stderr: str = "",
        returncode: int = 0,
        raises: BaseException | None = None,
    ) -> None:
        self.stdout = stdout
        self.stderr = stderr
        self.returncode = returncode
        self.raises = raises
        self.calls: list[tuple[list[str], dict[str, Any]]] = []

    def __call__(self, args: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        self.calls.append((args, kwargs))
        if self.raises is not None:
            raise self.raises
        return subprocess.CompletedProcess(args, self.returncode, self.stdout, self.stderr)


def which_from(mapping: dict[str, str]):
    return lambda name: mapping.get(name)


def test_python_ok() -> None:
    result = check_python(version_info=(3, 13, 2), executable="/usr/bin/python3.13")
    assert result.status is Status.OK
    assert result.version == "3.13.2"
    assert result.path == Path("/usr/bin/python3.13")


def test_python_too_old() -> None:
    result = check_python(version_info=(3, 12, 9), executable="/usr/bin/python3.12")
    assert result.status is Status.ERROR
    assert result.required
    assert "3.13" in (result.detail or "")


def test_python_current_interpreter_passes() -> None:
    assert check_python().status is Status.OK


def test_missing_tool_is_reported_without_running_anything() -> None:
    run = FakeRun()
    result = check_tool(CLAUDE, which=which_from({}), run=run)
    assert result.status is Status.MISSING
    assert result.path is None
    assert "claude" in (result.detail or "")
    assert run.calls == []


def test_found_tool_reports_path_and_version() -> None:
    run = FakeRun(stdout="git version 2.47.1\n")
    result = check_tool(GIT, which=which_from({"git": "/usr/bin/git"}), run=run)
    assert result.status is Status.OK
    assert result.path == Path("/usr/bin/git")
    assert result.version == "git version 2.47.1"


def test_version_query_is_safe_subprocess_call() -> None:
    run = FakeRun(stdout="1.0.0")
    check_tool(CLAUDE, which=which_from({"claude": "/opt/bin/claude"}), run=run, timeout=3)
    assert len(run.calls) == 1
    args, kwargs = run.calls[0]
    assert args == [str(Path("/opt/bin/claude")), "--version"]
    assert kwargs["timeout"] == 3
    assert kwargs["stdin"] is subprocess.DEVNULL
    assert kwargs["check"] is False
    assert kwargs["capture_output"] is True
    assert "shell" not in kwargs


def test_windows_cmd_wrapper_path_is_executed_directly() -> None:
    wrapper = "C:/Users/t/AppData/Roaming/npm/codex.cmd"
    run = FakeRun(stdout="codex-cli 0.50.0\r\n")
    spec = ToolSpec(name="Codex CLI", executable="codex", required=False)
    result = check_tool(spec, which=which_from({"codex": wrapper}), run=run)
    assert result.status is Status.OK
    assert result.version == "codex-cli 0.50.0"
    assert run.calls[0][0][0] == str(Path(wrapper))


def test_version_on_stderr_is_used() -> None:
    run = FakeRun(stdout="", stderr="tool 4.2\n")
    result = check_tool(GIT, which=which_from({"git": "/usr/bin/git"}), run=run)
    assert result.status is Status.OK
    assert result.version == "tool 4.2"


def test_timeout_is_handled() -> None:
    run = FakeRun(raises=subprocess.TimeoutExpired(cmd=["claude", "--version"], timeout=5))
    result = check_tool(CLAUDE, which=which_from({"claude": "/opt/bin/claude"}), run=run, timeout=5)
    assert result.status is Status.WARNING
    assert result.path == Path("/opt/bin/claude")
    assert "timed out" in (result.detail or "")


def test_os_error_is_handled() -> None:
    run = FakeRun(raises=PermissionError(13, "Permission denied"))
    result = check_tool(CLAUDE, which=which_from({"claude": "/opt/bin/claude"}), run=run)
    assert result.status is Status.WARNING
    assert "Permission denied" in (result.detail or "")


def test_nonzero_exit_is_warning() -> None:
    run = FakeRun(stdout="", stderr="error: unknown flag\n", returncode=2)
    result = check_tool(CLAUDE, which=which_from({"claude": "/opt/bin/claude"}), run=run)
    assert result.status is Status.WARNING
    assert "code 2" in (result.detail or "")


def test_empty_version_output_is_warning() -> None:
    run = FakeRun(stdout="  \n", stderr="")
    result = check_tool(GIT, which=which_from({"git": "/usr/bin/git"}), run=run)
    assert result.status is Status.WARNING
    assert result.version is None


def test_sanitize_version_strips_control_characters_and_limits_length() -> None:
    assert sanitize_version("\n\x1b[32m1.2.3\x1b[0m\nsecond line") == "[32m1.2.3[0m"
    assert sanitize_version(None) is None
    assert sanitize_version("\n \n") is None
    long = sanitize_version("v" * 1000)
    assert long is not None
    assert len(long) == MAX_VERSION_LENGTH
    assert long.endswith("...")


def test_run_checks_covers_all_tools_with_mocks() -> None:
    run = FakeRun(stdout="x 1.0")
    results = run_checks(which=which_from({"git": "/usr/bin/git"}), run=run)
    names = [r.name for r in results]
    assert names == ["Python", *(t.name for t in TOOLS)]
    by_name = {r.name: r for r in results}
    assert by_name["Git"].status is Status.OK
    assert by_name["Claude Code CLI"].status is Status.MISSING
    assert by_name["Codex CLI"].status is Status.MISSING
    assert [call[0][1:] for call in run.calls] == [["--version"]]


@pytest.mark.parametrize(
    ("results", "expected"),
    [
        ([CheckResult("Git", Status.OK, required=True)], False),
        ([CheckResult("Git", Status.MISSING, required=True)], True),
        ([CheckResult("Python", Status.ERROR, required=True)], True),
        ([CheckResult("Git", Status.WARNING, required=True)], True),
        ([CheckResult("Claude Code CLI", Status.MISSING, required=False)], False),
        ([CheckResult("Codex CLI", Status.WARNING, required=False)], False),
    ],
)
def test_has_blocking_failure(results: list[CheckResult], expected: bool) -> None:
    assert has_blocking_failure(results) is expected
