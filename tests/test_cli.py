from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest
from typer.testing import CliRunner

import aido.cli
from aido import __version__
from aido.cli import app
from aido.doctor import CheckResult, Status

from engine_helpers import SOURCES, own_sources_env

runner = CliRunner()


def fake_results(*, git: Status = Status.OK, claude: Status = Status.OK) -> list[CheckResult]:
    return [
        CheckResult("Python", Status.OK, required=True, path=Path("/py"), version="3.13.1"),
        CheckResult("Git", git, required=True, path=Path("/usr/bin/git"), version="git 2.47"),
        CheckResult("Claude Code CLI", claude, required=False, detail="'claude' not found"),
        CheckResult("Codex CLI", Status.OK, required=False, version="codex 0.50"),
    ]


def test_help_lists_doctor() -> None:
    result = runner.invoke(app, ["--help"])
    assert result.exit_code == 0
    assert "doctor" in result.output


def test_version_option() -> None:
    result = runner.invoke(app, ["--version"])
    assert result.exit_code == 0
    assert __version__ in result.output


def test_doctor_all_ok(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(aido.cli, "run_checks", lambda: fake_results())
    result = runner.invoke(app, ["doctor"])
    assert result.exit_code == 0, result.output
    assert "[OK]" in result.output
    assert "git 2.47" in result.output
    assert "127.0.0.1:8000" in result.output
    assert "real agent calls: disabled" in result.output
    assert "all checks passed" in result.output


def test_doctor_optional_tool_missing_still_succeeds(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(aido.cli, "run_checks", lambda: fake_results(claude=Status.MISSING))
    result = runner.invoke(app, ["doctor"])
    assert result.exit_code == 0, result.output
    assert "[MISSING]" in result.output
    assert "[optional]" in result.output
    assert "warnings" in result.output


def test_doctor_required_tool_missing_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(aido.cli, "run_checks", lambda: fake_results(git=Status.MISSING))
    result = runner.invoke(app, ["doctor"])
    assert result.exit_code == 1
    assert "required checks failed" in result.output


def test_doctor_invalid_config_fails(
    monkeypatch: pytest.MonkeyPatch, isolated_aido_env: Path
) -> None:
    isolated_aido_env.mkdir(parents=True)
    (isolated_aido_env / "config.yaml").write_text("host: 0.0.0.0\n", encoding="utf-8")
    monkeypatch.setattr(aido.cli, "run_checks", lambda: fake_results())
    result = runner.invoke(app, ["doctor"])
    assert result.exit_code == 1
    assert "loopback" in result.output


def test_doctor_does_not_create_files(
    monkeypatch: pytest.MonkeyPatch, isolated_aido_env: Path
) -> None:
    monkeypatch.setattr(aido.cli, "run_checks", lambda: fake_results())
    runner.invoke(app, ["doctor"])
    assert not isolated_aido_env.exists()


def test_doctor_with_mocked_discovery_end_to_end(monkeypatch: pytest.MonkeyPatch) -> None:
    """Run the real check pipeline with discovery and subprocess fully mocked."""
    calls: list[list[str]] = []

    def fake_run(args: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        calls.append(args)
        return subprocess.CompletedProcess(args, 0, "git version 2.47.1\n", "")

    monkeypatch.setattr(
        "aido.doctor.shutil.which", lambda name: "/usr/bin/git" if name == "git" else None
    )
    monkeypatch.setattr("aido.doctor.subprocess.run", fake_run)
    result = runner.invoke(app, ["doctor"])
    assert result.exit_code == 0, result.output
    assert "git version 2.47.1" in result.output
    assert result.output.count("[MISSING]") == 2
    assert calls == [[str(Path("/usr/bin/git")), "--version"]]


def test_python_module_entry_point() -> None:
    env = own_sources_env()

    def child(*args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(  # noqa: S603 - fixed argument list, no shell
            [sys.executable, *args],
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
            env=env,
        )

    located = child("-c", "import aido; print(aido.__file__)")
    assert Path(located.stdout.strip()).resolve() == SOURCES / "aido" / "__init__.py", (
        located.stderr
    )
    completed = child("-m", "aido", "--help")
    assert completed.returncode == 0, completed.stderr
    assert "doctor" in completed.stdout


GIT_PATH = "/usr/bin/git"
AGENT_PATHS = {"claude": "/opt/bin/claude", "codex": "/opt/bin/codex"}


def patch_tools(
    monkeypatch: pytest.MonkeyPatch,
    *,
    available: dict[str, str],
    failures: dict[str, BaseException | int] | None = None,
) -> None:
    """Mock discovery and ``--version`` calls; failures map a tool to an exception or exit code."""
    failures = failures or {}
    by_path = {str(Path(path)): name for name, path in available.items()}

    def fake_run(args: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        name = by_path[args[0]]
        failure = failures.get(name)
        if isinstance(failure, BaseException):
            raise failure
        if isinstance(failure, int):
            return subprocess.CompletedProcess(args, failure, "", "fatal: broken\n")
        return subprocess.CompletedProcess(args, 0, f"{name} version 1.0\n", "")

    monkeypatch.setattr("aido.doctor.shutil.which", available.get)
    monkeypatch.setattr("aido.doctor.subprocess.run", fake_run)


TOOL_FAILURES: list[BaseException | int] = [
    PermissionError(13, "Permission denied"),
    subprocess.TimeoutExpired(cmd=["git", "--version"], timeout=10),
    128,
]


def test_doctor_exit_1_when_git_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    patch_tools(monkeypatch, available=dict(AGENT_PATHS))
    result = runner.invoke(app, ["doctor"])
    assert result.exit_code == 1, result.output
    assert "required checks failed" in result.output
    assert "optional tools" not in result.output


@pytest.mark.parametrize("failure", TOOL_FAILURES, ids=["oserror", "timeout", "nonzero-exit"])
def test_doctor_exit_1_when_git_check_fails(
    monkeypatch: pytest.MonkeyPatch, failure: BaseException | int
) -> None:
    patch_tools(monkeypatch, available={"git": GIT_PATH, **AGENT_PATHS}, failures={"git": failure})
    result = runner.invoke(app, ["doctor"])
    assert result.exit_code == 1, result.output
    assert "[WARN]" in result.output
    assert "required checks failed" in result.output
    assert "optional tools" not in result.output


@pytest.mark.parametrize("missing", ["claude", "codex"])
def test_doctor_exit_0_when_agent_cli_missing(
    monkeypatch: pytest.MonkeyPatch, missing: str
) -> None:
    available = {"git": GIT_PATH, **AGENT_PATHS}
    del available[missing]
    patch_tools(monkeypatch, available=available)
    result = runner.invoke(app, ["doctor"])
    assert result.exit_code == 0, result.output
    assert "[MISSING]" in result.output
    assert "warnings for optional tools" in result.output


@pytest.mark.parametrize("tool", ["claude", "codex"])
@pytest.mark.parametrize("failure", TOOL_FAILURES, ids=["oserror", "timeout", "nonzero-exit"])
def test_doctor_exit_0_when_agent_cli_check_fails(
    monkeypatch: pytest.MonkeyPatch, tool: str, failure: BaseException | int
) -> None:
    patch_tools(monkeypatch, available={"git": GIT_PATH, **AGENT_PATHS}, failures={tool: failure})
    result = runner.invoke(app, ["doctor"])
    assert result.exit_code == 0, result.output
    assert "[WARN]" in result.output
    assert "warnings for optional tools" in result.output


def test_doctor_exit_0_when_all_tools_work(monkeypatch: pytest.MonkeyPatch) -> None:
    patch_tools(monkeypatch, available={"git": GIT_PATH, **AGENT_PATHS})
    result = runner.invoke(app, ["doctor"])
    assert result.exit_code == 0, result.output
    assert "all checks passed" in result.output


def test_sandbox_test_runs_only_the_prepared_sandboxed_command(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    spec_dir = tmp_path / "selftest"
    spec_dir.mkdir()
    spec = spec_dir / "task-a1.json"
    # A stand-in for "codex sandbox ... -- <tests>": Python ignores the trailing arguments.
    argv = [sys.executable, "-c", "print('tests ran')", "sandbox", "--"]
    spec.write_text(
        __import__("json").dumps({"argv": argv, "cwd": str(tmp_path), "timeout": 60}),
        encoding="utf-8",
    )
    monkeypatch.setenv("AIDO_SANDBOX_SPEC", str(spec))
    result = runner.invoke(app, ["sandbox-test"])
    assert result.exit_code == 0, result.output
    assert "tests ran" in result.output
    unsandboxed = spec_dir / "plain.json"
    unsandboxed.write_text(
        __import__("json").dumps(
            {"argv": [sys.executable, "-c", "print(1)"], "cwd": str(tmp_path)}
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("AIDO_SANDBOX_SPEC", str(unsandboxed))
    assert runner.invoke(app, ["sandbox-test"]).exit_code == 2
    elsewhere = tmp_path / "evil.json"
    elsewhere.write_text(spec.read_text(encoding="utf-8"), encoding="utf-8")
    monkeypatch.setenv("AIDO_SANDBOX_SPEC", str(elsewhere))
    assert runner.invoke(app, ["sandbox-test"]).exit_code == 2
    monkeypatch.delenv("AIDO_SANDBOX_SPEC")
    assert runner.invoke(app, ["sandbox-test"]).exit_code == 2
