"""Windows Sandbox backend (pilot): configuration, staging and untrusted results.

No sandbox is started here; a fake launcher stands in for Windows Sandbox and a fake
"guest" writes into the output folder.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

from aido.sandbox import wsb, wsb_pilot
from aido.sandbox.wsb import (
    StagedRun,
    WsbError,
    WsbSettings,
    check_pilot_root,
    run_staged,
    stage_run,
)

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows Sandbox is Windows-only")


@pytest.fixture
def env(tmp_path: Path) -> dict[str, str]:
    home = tmp_path / "home"
    return {
        "USERPROFILE": str(home),
        "APPDATA": str(home / "AppData" / "Roaming"),
        "LOCALAPPDATA": str(home / "AppData" / "Local"),
    }


@pytest.fixture
def root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, env: dict[str, str]) -> Path:
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    pilot = tmp_path / "pilot"
    (pilot / "tools").mkdir(parents=True)
    return pilot


@pytest.fixture
def project(tmp_path: Path) -> Path:
    src = tmp_path / "project"
    (src / "tests").mkdir(parents=True)
    (src / "tests" / "test_ok.py").write_text("def test_ok():\n    assert True\n", "utf-8")
    return src


SETTINGS = WsbSettings(poll_interval=0.0, stop_timeout=3.0, start_timeout=5.0, test_timeout=5.0)


@pytest.mark.parametrize(
    "where",
    ["home", "documents", "roaming", "aido_data", "repo", "unc", "drive_root", "contains_home"],
)
def test_pilot_root_refuses_protected_places(
    tmp_path: Path, env: dict[str, str], where: str
) -> None:
    home = Path(env["USERPROFILE"])
    repo = tmp_path / "repo"
    candidates = {
        "home": home,
        "documents": home / "Documents" / "pilot",
        "roaming": Path(env["APPDATA"]) / "pilot",
        "aido_data": Path(env["LOCALAPPDATA"]) / "AIDO" / "pilot",
        "repo": repo / "pilot",
        "unc": Path("\\\\192.0.2.1\\share\\pilot"),
        "drive_root": Path("C:\\"),
        "contains_home": tmp_path,
    }
    with pytest.raises(WsbError):
        check_pilot_root(candidates[where], forbidden=[repo], env=env)


def test_pilot_root_below_local_appdata_is_accepted(env: dict[str, str]) -> None:
    root = Path(env["LOCALAPPDATA"]) / "AIDO-WSB-Pilot"
    assert check_pilot_root(root, env=env) == Path(os.path.abspath(root))


# --- review WSB8-2: filesystem identity instead of spelling --------------------------------


def _short_name(path: Path) -> str:
    import ctypes

    buffer = ctypes.create_unicode_buffer(1024)
    ctypes.windll.kernel32.GetShortPathNameW(str(path), buffer, 1024)
    return buffer.value


def _protected_with_alias(tmp_path: Path, env: dict[str, str]) -> tuple[Path, str]:
    protected = Path(env["APPDATA"])  # a private root of the fixture profile
    protected.mkdir(parents=True)
    alias = _short_name(protected)
    if not alias or os.path.normcase(alias) == os.path.normcase(str(protected)):
        pytest.skip("no 8.3 alias generated on this volume")
    return protected, alias


def test_an_existing_8dot3_alias_of_a_protected_folder_is_refused(tmp_path, env) -> None:
    protected, alias = _protected_with_alias(tmp_path, env)
    assert "~" in alias  # a real, existing short name, e.g. ...\APPDAT~1\...
    with pytest.raises(WsbError, match="protected"):
        check_pilot_root(Path(alias) / "pilot", env=env)
    assert wsb.is_within(Path(alias) / "pilot", protected)
    assert wsb.same_location(alias, protected)


def test_the_real_documents_short_name_is_recognised() -> None:
    # The user's own Documents folder has the 8.3 alias DOCUME~1 (checked 01.11.2026);
    # only resolved and compared, nothing is created there.
    documents = Path(os.environ.get("USERPROFILE", str(Path.home()))) / "Documents"
    if not documents.is_dir():
        pytest.skip("no Documents folder")
    alias = _short_name(documents)
    if not alias or os.path.normcase(alias) == os.path.normcase(str(documents)):
        pytest.skip("Documents has no 8.3 alias here")
    with pytest.raises(WsbError, match="protected"):
        check_pilot_root(Path(alias) / "aido-pilot-never-created")


@pytest.mark.parametrize(
    "spelling",
    [
        lambda p: Path(str(p).upper()) / "pilot",
        lambda p: Path(str(p) + "\\") / "pilot",
        lambda p: Path(str(p).replace("\\", "/")) / "pilot",
        lambda p: p / "x" / ".." / "pilot",
        lambda p: p.parent / ".." / p.parent.name / p.name / "pilot",
    ],
)
def test_other_spellings_of_a_protected_folder_are_refused(tmp_path, env, spelling) -> None:
    protected = Path(env["APPDATA"])
    protected.mkdir(parents=True)
    with pytest.raises(WsbError):
        check_pilot_root(spelling(protected), env=env)


def test_extended_length_and_device_roots_are_refused(tmp_path, env) -> None:
    for prefix in (r"\\?" + "\\", r"\\." + "\\"):
        with pytest.raises(WsbError, match="device"):
            check_pilot_root(Path(prefix + str(tmp_path / "pilot")), env=env)


def test_a_junction_ancestor_of_the_root_is_refused(tmp_path, env) -> None:
    target = tmp_path / "elsewhere"
    target.mkdir()
    _junction(tmp_path / "hop", target)
    with pytest.raises(WsbError, match="link or junction"):
        check_pilot_root(tmp_path / "hop" / "pilot", env=env)


def test_the_tools_folder_must_be_root_tools_by_identity(root, project) -> None:
    other = root / "tools-other"
    other.mkdir()
    with pytest.raises(WsbError, match="tools"):
        stage_run(
            root=root,
            tools_dir=other,
            run_id="r1",
            project=project,
            pytest_args=["-q"],
            settings=SETTINGS,
        )
    alias = _short_name(root / "tools")
    staged = stage_run(
        root=root,
        tools_dir=Path(alias),  # same folder, other spelling: accepted, canonical form used
        run_id="r2",
        project=project,
        pytest_args=["-q"],
        settings=SETTINGS,
    )
    assert wsb.same_location(staged.tools_dir, root / "tools")
    assert f"<HostFolder>{staged.tools_dir}</HostFolder>" in staged.config_xml


def test_staging_copies_the_project_and_never_maps_it(root: Path, project: Path) -> None:
    staged = stage_run(
        root=root,
        tools_dir=root / "tools",
        run_id="r1",
        project=project,
        pytest_args=["-q", "-p", "no:cacheprovider"],
        settings=SETTINGS,
    )
    assert (staged.input_dir / "project" / "tests" / "test_ok.py").is_file()
    assert (staged.input_dir / "wsb_guest.py").is_file()
    assert str(project) not in staged.config_xml
    assert list(staged.output_dir.iterdir()) == []
    job = json.loads((staged.input_dir / "job.json").read_text("utf-8"))
    assert job["run_id"] == "r1" and job["timeout_seconds"] == SETTINGS.test_timeout
    with pytest.raises(WsbError, match="already exists"):
        stage_run(
            root=root,
            tools_dir=root / "tools",
            run_id="r1",
            project=project,
            pytest_args=["-q"],
            settings=SETTINGS,
        )


@pytest.mark.parametrize("arg", ["-q; calc", "--rootdir=C:\\x y", "$(x)", "a" * 300, "&"])
def test_staging_refuses_unsafe_pytest_arguments(root: Path, project: Path, arg: str) -> None:
    with pytest.raises(WsbError, match="argument"):
        stage_run(
            root=root,
            tools_dir=root / "tools",
            run_id="r2",
            project=project,
            pytest_args=[arg],
            settings=SETTINGS,
        )


def test_staging_refuses_links_in_the_project(root: Path, project: Path) -> None:
    try:
        os.symlink(project / "tests" / "test_ok.py", project / "link.py")
    except OSError:
        pytest.skip("creating symbolic links is not permitted here")
    with pytest.raises(WsbError, match="link"):
        stage_run(
            root=root,
            tools_dir=root / "tools",
            run_id="r3",
            project=project,
            pytest_args=["-q"],
            settings=SETTINGS,
        )


def _result(out: Path, data: object) -> None:
    (out / "result.json").write_text(data if isinstance(data, str) else json.dumps(data), "utf-8")


GOOD = {
    "schema": 1,
    "run_id": "r1",
    "pytest": {
        "status": "passed",
        "exit_code": 0,
        "timed_out": False,
        "seconds": 1.2,
        "output_tail": "1 passed",
    },
}


def read_guest_result(out: Path, run_id: str, limit: int) -> tuple[dict | None, str]:
    """The only result reader left (WSB13-1): relative to a held folder handle. Its audit
    gate is tested separately; here it is opened so the reader's own checks are exercised."""
    with wsb.OutputWatch.open(out) as watch:
        watch._audited = True  # test only: the reader's own checks, without the audit gate
        return watch.read_result(run_id, limit)


def test_result_reader_accepts_only_bounded_well_formed_results(tmp_path: Path) -> None:
    assert read_guest_result(tmp_path, "r1", 4096)[1] == "no result file"
    _result(tmp_path, GOOD)
    data, problem = read_guest_result(tmp_path, "r1", 4096)
    assert problem == "" and data["pytest"]["status"] == "passed"
    assert read_guest_result(tmp_path, "r2", 4096)[1] == "result schema or run id mismatch"
    for broken in (
        "not json",
        {**GOOD, "schema": 2},
        {**GOOD, "pytest": {**GOOD["pytest"], "status": "approved"}},
        {**GOOD, "pytest": {**GOOD["pytest"], "exit_code": True}},
        {**GOOD, "pytest": {**GOOD["pytest"], "output_tail": "x" * 9000}},
    ):
        _result(tmp_path, broken)
        assert read_guest_result(tmp_path, "r1", 64 * 1024)[0] is None
    _result(tmp_path, {**GOOD, "pad": "x" * 5000})
    assert read_guest_result(tmp_path, "r1", 4096)[1] == "result file too large"


def test_result_reader_refuses_a_result_that_is_a_link(tmp_path: Path) -> None:
    target = tmp_path / "elsewhere.json"
    target.write_text(json.dumps(GOOD), "utf-8")
    out = tmp_path / "out"
    out.mkdir()
    try:
        os.symlink(target, out / "result.json")
    except OSError:
        pytest.skip("creating symbolic links is not permitted here")
    assert read_guest_result(out, "r1", 4096) == (None, "result is not a regular file")


class FakeGuestProcess:
    """The ``wsb exec`` client: ``code`` None = still running."""

    def __init__(self, code=None, *, kill_error=None, poll_error=None) -> None:
        self.code = code
        self.killed = False
        self.waited = False
        self.kill_error, self.poll_error = kill_error, poll_error

    def poll(self):
        if self.poll_error is not None:
            raise self.poll_error
        return self.code

    def kill(self) -> None:
        self.killed = True
        if self.kill_error is not None:
            raise self.kill_error
        self.code = 1

    def wait(self, timeout=None) -> int:
        self.waited = True
        return self.code


class FakeLauncher:
    """Simulates one sandbox; ``guest`` runs on the first poll and may write output."""

    def __init__(
        self,
        guest=None,
        *,
        available=True,
        busy=False,
        sticky=False,
        exec_code=None,
        client=None,
        launch_error=None,
    ) -> None:
        self.guest = guest
        self._available, self.busy, self.sticky = available, busy, sticky
        self.alive = False
        self.stops = 0
        self.staged: StagedRun | None = None
        self.exec_code = exec_code
        self.client, self.launch_error = client, launch_error
        self.launched: list[str] = []
        self.guest_process: FakeGuestProcess | None = None

    def available(self) -> bool:
        return self._available

    def any_running(self) -> bool:
        return self.busy

    def ids(self) -> set[str]:
        return {"fake"} if self.alive else set()

    def start(self, staged: StagedRun, owned: set[str]) -> str:
        self.alive, self.staged = True, staged
        owned.add("fake")
        return "fake"

    def launch_guest(self, handle: str) -> FakeGuestProcess:
        self.launched.append(handle)
        if self.launch_error is not None:
            raise self.launch_error
        self.guest_process = self.client or FakeGuestProcess(self.exec_code)
        return self.guest_process

    def running(self, handle: str) -> bool:
        if self.guest is not None and self.staged is not None:
            guest, self.guest = self.guest, None
            guest(self.staged.output_dir)
        return self.alive

    def stop(self, handle: str) -> None:
        self.stops += 1
        if not self.sticky:
            self.alive = False


class Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += max(seconds, 1.0)


def _staged(root: Path, project: Path, run_id: str = "r1") -> StagedRun:
    return stage_run(
        root=root,
        tools_dir=root / "tools",
        run_id=run_id,
        project=project,
        pytest_args=["-q"],
        settings=SETTINGS,
    )


def _run(staged: StagedRun, launcher: FakeLauncher, **kwargs):
    clock = Clock()
    return run_staged(
        staged,
        launcher=launcher,
        settings=SETTINGS,
        clock=clock,
        sleep=clock.sleep,
        free_mb=lambda: 8000,
        **kwargs,
    )


def _finish(data: object):
    def guest(out: Path) -> None:
        _result(out, data)
        (out / "done").write_text("done", "utf-8")

    return guest


def test_completed_run_is_read_and_the_sandbox_is_always_stopped(root, project) -> None:
    launcher = FakeLauncher(_finish(GOOD))
    run = _run(_staged(root, project), launcher)
    assert run.status == "completed" and run.guest["pytest"]["status"] == "passed"
    assert run.stopped and not launcher.alive and launcher.stops >= 1


def test_runner_is_launched_by_exec_in_our_sandbox_and_the_client_is_ended(root, project):
    launcher = FakeLauncher(_finish(GOOD))
    run = _run(_staged(root, project), launcher)
    assert launcher.launched == ["fake"] and launcher.guest_process.killed
    assert run.status == "completed" and run.stopped


def test_failed_exec_without_result_is_a_launch_error_and_stops(root, project) -> None:
    launcher = FakeLauncher(exec_code=-2147024894)
    run = _run(_staged(root, project), launcher)
    assert run.status == "launch_error" and "wsb exec failed" in run.problem
    # The client already ended: it is reaped, not killed again.
    assert run.stopped and not launcher.alive and launcher.guest_process.waited
    assert not launcher.guest_process.killed


# --- review WSB7-4: the host-side exec client ---------------------------------------------


@pytest.mark.parametrize("error", [RuntimeError("boom"), ValueError("bad"), OSError("gone")])
def test_a_failing_client_kill_is_reported_not_raised(root, project, error) -> None:
    client = FakeGuestProcess(kill_error=error)
    launcher = FakeLauncher(_finish(GOOD), client=client)
    run = _run(_staged(root, project), launcher)
    assert run.stopped and not launcher.alive and run.guest is None
    assert client.killed and f"exec client cleanup failed: {type(error).__name__}" in run.events
    # WSB7-EXT task 1(e) / WSB8: a client not confirmed as ended is never "completed".
    assert run.status == "stop_failed" and "exec client" in run.problem


def test_a_hanging_client_wait_is_stop_failed(root, project) -> None:
    import subprocess as sp

    class Hanging(FakeGuestProcess):
        def kill(self) -> None:
            self.killed = True  # the process ignores the kill

        def wait(self, timeout=None):
            self.waited = True
            raise sp.TimeoutExpired("wsb.exe", timeout)

    client = Hanging()
    launcher = FakeLauncher(_finish(GOOD), client=client)
    run = _run(_staged(root, project), launcher)
    assert run.status == "stop_failed" and run.stopped and run.guest is None
    assert client.killed and client.waited
    assert "exec client cleanup failed: TimeoutExpired" in run.events


def test_a_client_that_exits_after_the_kill_completes_normally(root, project) -> None:
    client = FakeGuestProcess()
    launcher = FakeLauncher(_finish(GOOD), client=client)
    run = _run(_staged(root, project), launcher)
    assert run.status == "completed" and client.killed and client.waited


def test_the_body_interrupt_wins_over_a_later_cleanup_interrupt(root, project) -> None:
    # WSB8-4 repro: Ctrl+C while watching, then SystemExit during the grace period.
    class Launcher(FakeLauncher):
        grace_hit = False

        def running(self, handle):
            if not self.stops and not self.grace_hit and self.guest_process is not None:
                if getattr(self, "_watched", False):
                    self.grace_hit = True
                    raise SystemExit("second-during-cleanup")
                self._watched = True
                raise KeyboardInterrupt("original-during-watch")
            return super().running(handle)

    launcher = Launcher()
    with pytest.raises(KeyboardInterrupt, match="original-during-watch"):
        _run(_staged(root, project), launcher)
    assert launcher.stops >= 1 and not launcher.alive
    assert launcher.guest_process.killed or launcher.guest_process.waited


def test_an_interrupt_inside_launch_guest_still_stops_the_sandbox(root, project) -> None:
    launcher = FakeLauncher(launch_error=KeyboardInterrupt())
    with pytest.raises(KeyboardInterrupt):
        _run(_staged(root, project), launcher)
    assert launcher.stops >= 1 and not launcher.alive and launcher.launched == ["fake"]


def test_an_interrupt_while_ending_the_client_is_raised_after_the_stop(root, project) -> None:
    client = FakeGuestProcess(kill_error=KeyboardInterrupt())
    launcher = FakeLauncher(client=client)
    with pytest.raises(KeyboardInterrupt):
        _run(_staged(root, project), launcher)
    assert launcher.stops >= 1 and not launcher.alive and client.killed


def test_a_pending_cleanup_interrupt_is_not_replaced_by_the_client(root, project) -> None:
    client = FakeGuestProcess(kill_error=KeyboardInterrupt())

    class Interrupting(FakeLauncher):
        def stop(self, handle):
            first = self.stops == 0
            super().stop(handle)
            if first:
                raise SystemExit("deferred")  # BaseException: deferred by _cleanup

    launcher = Interrupting(client=client)
    with pytest.raises(SystemExit, match="deferred"):
        _run(_staged(root, project), launcher)
    assert not launcher.alive and client.killed  # client still ended, earlier one kept


def test_a_failing_client_poll_stops_and_is_never_a_success(root, project) -> None:
    client = FakeGuestProcess(poll_error=RuntimeError("poll"))
    launcher = FakeLauncher(client=client)
    run = _run(_staged(root, project), launcher)
    # The watch loop fails (launch_error), the client state stays unknown -> stop_failed.
    assert run.status == "stop_failed" and run.stopped and not launcher.alive
    assert any(e.startswith("exec client state unknown") for e in run.events)


def test_launch_guest_failing_after_the_start_still_stops(root, project) -> None:
    launcher = FakeLauncher(launch_error=wsb.LauncherError("wsb exec failed: OSError"))
    run = _run(_staged(root, project), launcher)
    assert run.status == "launch_error" and run.stopped and not launcher.alive
    assert launcher.stops >= 1


def test_client_exit_zero_without_result_waits_for_the_host_deadline(root, project) -> None:
    launcher = FakeLauncher(exec_code=0)
    run = _run(_staged(root, project), launcher)
    assert run.status == "host_timeout" and run.stopped and launcher.guest_process.waited


def test_exec_ending_right_after_the_result_still_counts_as_completed(root, project) -> None:
    staged = _staged(root, project)

    class Finishing(FakeGuestProcess):
        def poll(self):
            _finish(GOOD)(staged.output_dir)  # VM shut down: client fails after "done"
            return 1

    class Launcher(FakeLauncher):
        def launch_guest(self, handle):
            self.guest_process = Finishing()
            return self.guest_process

    run = _run(staged, Launcher())
    assert run.status == "completed" and run.guest is not None and run.stopped


def test_launch_guest_runs_the_fixed_command_as_system_in_exactly_our_id(monkeypatch) -> None:
    calls = []

    def popen(argv, **kwargs):
        calls.append((argv, kwargs))
        return FakeGuestProcess()

    monkeypatch.setattr(wsb.subprocess, "Popen", popen)

    class Present(wsb.WindowsSandboxLauncher):
        @property
        def wsb(self) -> Path:
            return Path("C:/fake/wsb.exe")

    handle = "11111111-1111-1111-1111-111111111111"
    Present().launch_guest(handle)
    argv, kwargs = calls[0]
    assert argv[1:] == ["exec", "--id", handle, "-c", wsb.GUEST_COMMAND, "-r", "System"]
    assert (
        wsb.GUEST_COMMAND == r"C:\aido\tools\python\python.exe -I -X utf8 C:\aido\in\wsb_guest.py"
    )
    assert "shell" not in kwargs and kwargs["stdin"] == wsb.subprocess.DEVNULL

    def broken(argv, **kwargs):
        raise OSError("gone")

    monkeypatch.setattr(wsb.subprocess, "Popen", broken)
    with pytest.raises(wsb.LauncherError):
        Present().launch_guest(handle)


def test_forged_or_broken_results_are_infrastructure_errors(root, project) -> None:
    run = _run(_staged(root, project), FakeLauncher(_finish("garbage")))
    assert run.status == "invalid_result" and run.guest is None and run.stopped
    run = _run(_staged(root, project, "r2"), FakeLauncher(_finish({**GOOD, "run_id": "r1"})))
    assert run.status == "invalid_result"


def test_host_timeout_stops_a_silent_sandbox(root, project) -> None:
    launcher = FakeLauncher()
    run = _run(_staged(root, project), launcher)
    assert run.status == "host_timeout" and run.stopped and not launcher.alive


def test_output_flood_and_links_stop_the_sandbox(root, project) -> None:
    def flood(out: Path) -> None:
        (out / "big.bin").write_bytes(b"x" * (SETTINGS.output_limit_bytes + 1))

    run = _run(_staged(root, project), FakeLauncher(flood))
    assert run.status == "output_violation" and run.stopped

    def many(out: Path) -> None:
        for i in range(SETTINGS.output_file_limit + 1):
            (out / f"f{i}").write_text("", "utf-8")

    assert _run(_staged(root, project, "r2"), FakeLauncher(many)).status == "output_violation"


def test_sandbox_ending_without_result_and_cancellation(root, project) -> None:
    class Dies(FakeLauncher):
        def running(self, handle: str) -> bool:
            return False

    assert _run(_staged(root, project), Dies()).status == "invalid_result"
    run = _run(_staged(root, project, "r2"), FakeLauncher(), cancelled=lambda: True)
    assert run.status == "cancelled" and run.stopped


def test_busy_or_missing_sandbox_is_never_touched(root, project) -> None:
    busy = FakeLauncher(busy=True)
    assert _run(_staged(root, project), busy).status == "busy"
    assert busy.stops == 0 and busy.staged is None
    missing = FakeLauncher(available=False)
    assert _run(_staged(root, project, "r2"), missing).status == "unavailable"


def test_a_sandbox_that_will_not_stop_is_reported(root, project) -> None:
    run = _run(_staged(root, project), FakeLauncher(_finish(GOOD), sticky=True))
    assert not run.stopped and any("not verified as stopped" in e for e in run.events)


def test_guest_runner_is_standard_library_only() -> None:
    source = Path(wsb.__file__).with_name("wsb_guest.py").read_text("utf-8")
    assert "import aido" not in source and "from aido" not in source
    compile(source, "wsb_guest.py", "exec")


# --- guest runner functions (never main(): it shuts the machine down) ----------------------


@pytest.fixture
def guest(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    from aido.sandbox import wsb_guest

    def refuse(*args, **kwargs):
        raise AssertionError("main() must never run on the host")

    monkeypatch.setattr(wsb_guest, "main", refuse)
    monkeypatch.setattr(wsb_guest, "WORK", str(tmp_path / "work"))
    monkeypatch.setattr(wsb_guest, "OUT", str(tmp_path / "out"))
    (tmp_path / "work").mkdir()
    (tmp_path / "out").mkdir()
    return wsb_guest


def _synthetic(tmp_path: Path, body: str) -> Path:
    project = tmp_path / "synthetic"
    project.mkdir()
    (project / "test_s.py").write_text(body, "utf-8")
    return project


@pytest.mark.parametrize(
    ("body", "timeout", "status"),
    [
        ("def test_ok():\n    assert True\n", 120, "passed"),
        ("def test_bad():\n    assert False\n", 120, "failed"),
        ("import time\n\ndef test_hangs():\n    time.sleep(600)\n", 5, "timeout"),
    ],
)
def test_guest_pytest_reports_pass_fail_and_timeout(guest, tmp_path, body, timeout, status):
    project = _synthetic(tmp_path, body)
    job = {"pytest_args": ["-q", "-p", "no:cacheprovider"], "timeout_seconds": timeout}
    result = guest.run_pytest(job, str(project))
    assert result["status"] == status, result
    assert result["timed_out"] is (status == "timeout")
    assert len(result["output_tail"]) <= guest.TAIL


def test_guest_result_round_trips_through_the_host_reader(guest, tmp_path) -> None:
    guest.write_result({**GOOD, "stale_markers": []})
    out = tmp_path / "out"
    assert (out / "done").is_file()
    data, problem = read_guest_result(out, "r1", 4096)
    assert problem == "" and data["pytest"]["status"] == "passed"


def test_pilot_never_contacts_the_ollama_and_devshare_host() -> None:
    from aido.sandbox import wsb_pilot

    spec = wsb_pilot.probe_spec("t" * 32, [], None)
    hosts = {host for host, _ in spec["tcp_targets"].values()}
    assert not hosts & wsb_pilot.NEVER_CONTACT
    assert "192.168.178.41" in wsb_pilot.NEVER_CONTACT
    assert "pygments" in wsb_pilot.tool_distributions()


# --- review WSB1 regressions ---------------------------------------------------------------


def _junction(link: Path, target: Path) -> None:
    import _winapi

    _winapi.CreateJunction(str(target), str(link))


def test_junctions_on_the_way_to_a_mapping_are_refused(root, project, tmp_path) -> None:
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    _junction(root / "runs", elsewhere)
    with pytest.raises(WsbError, match="link or junction"):
        _staged(root, project)
    assert list(elsewhere.iterdir()) == []


def test_junctions_inside_the_tools_tree_are_refused(root, project, tmp_path) -> None:
    (tmp_path / "secret").mkdir()
    _junction(root / "tools" / "lib", tmp_path / "secret")
    with pytest.raises(WsbError, match="link or junction"):
        _staged(root, project)


def test_staging_is_rechecked_right_before_the_launch(root, project, tmp_path) -> None:
    staged = _staged(root, project)
    (tmp_path / "secret").mkdir()
    _junction(staged.input_dir / "project" / "sneaky", tmp_path / "secret")
    launcher = FakeLauncher(_finish(GOOD))
    run = _run(staged, launcher)
    assert run.status == "refused" and launcher.staged is None


def test_copy_counts_folders_and_refuses_junctions(root, tmp_path) -> None:
    source = tmp_path / "many"
    for i in range(3):
        (source / f"d{i}").mkdir(parents=True)
    with pytest.raises(WsbError, match="limits"):
        wsb.copy_tree_safe(source, tmp_path / "copy1", max_bytes=10_000, max_files=2)
    (tmp_path / "secret").mkdir()
    _junction(source / "d0" / "j", tmp_path / "secret")
    with pytest.raises(WsbError, match="link or junction"):
        wsb.copy_tree_safe(source, tmp_path / "copy2", max_bytes=10_000, max_files=100)
    big = tmp_path / "big"
    big.mkdir()
    (big / "f.bin").write_bytes(b"x" * 5000)
    with pytest.raises(WsbError, match="limits"):
        wsb.copy_tree_safe(big, tmp_path / "copy3", max_bytes=4000, max_files=100)


def test_folders_in_the_output_stop_the_sandbox(root, project) -> None:
    def nested(out: Path) -> None:
        (out / "sub").mkdir()

    run = _run(_staged(root, project), FakeLauncher(nested))
    assert run.status == "output_violation" and run.stopped and run.guest is None


@pytest.mark.parametrize(
    "broken",
    [
        {**GOOD, "pytest": {k: v for k, v in GOOD["pytest"].items() if k != "exit_code"}},
        {**GOOD, "pytest": {**GOOD["pytest"], "status": ["passed"]}},
        {**GOOD, "stale_markers": None},
        {**GOOD, "boundary": "x"},
        "[" * 5000 + "]" * 5000,
    ],
)
def test_malformed_results_never_raise(tmp_path: Path, broken) -> None:
    _result(tmp_path, broken)
    data, problem = read_guest_result(tmp_path, "r1", 64 * 1024)
    assert data is None and problem


def test_unknown_state_still_stops_and_unverified_stop_withholds_the_result(root, project):
    class Flaky(FakeLauncher):
        calls = 0

        def running(self, handle: str) -> bool:
            Flaky.calls += 1
            if Flaky.calls == 2:
                raise wsb.LauncherError("query failed")
            return super().running(handle)

    launcher = Flaky(_finish(GOOD))
    run = _run(_staged(root, project), launcher)
    assert run.stopped and launcher.stops >= 1
    sticky = _run(_staged(root, project, "r2"), FakeLauncher(_finish(GOOD), sticky=True))
    assert sticky.status == "stop_failed" and sticky.guest is None


def test_a_sandbox_appearing_after_the_busy_check_is_never_run_beside(root, project) -> None:
    # WSB17-1 (Codex WSB16-CODEX): any_running() passed, then a sandbox appeared before the
    # id snapshot - nothing is started and nothing is stopped.
    class Late(FakeLauncher):
        def ids(self) -> set[str]:
            return {"foreign"}

    launcher = Late()
    run = wsb.run_staged(_staged(root, project), launcher=launcher, settings=SETTINGS)
    assert run.status == "busy" and launcher.staged is None and launcher.stops == 0
    assert not wsb_pilot.settled(run)


def test_start_refused_inside_start_leaves_nothing_to_stop(root, project) -> None:
    class Refusing(FakeLauncher):
        def start(self, staged, owned):
            raise wsb.StartRefused("1 sandbox(es) already listed; nothing started")

    launcher = Refusing()
    run = wsb.run_staged(_staged(root, project), launcher=launcher, settings=SETTINGS)
    assert run.status == "busy" and launcher.stops == 0 and run.cleanup_complete is None
    assert not wsb_pilot.settled(run)


def test_exclusive_lock_is_exclusive_and_released(tmp_path) -> None:
    path = tmp_path / "lock" / "wsb.lock"
    with wsb.ExclusiveLock(path), pytest.raises(WsbError, match="holds"), wsb.ExclusiveLock(path):
        pass
    with wsb.ExclusiveLock(path):  # released by the first holder
        pass
    assert path.is_file()  # never deleted (not a stale-lock file)


def test_pilot_takes_the_lock_before_anything(root, tmp_path, monkeypatch) -> None:
    path = tmp_path / "pilot.lock"
    monkeypatch.setattr(wsb_pilot, "check_pilot_root", lambda r, forbidden: r)
    monkeypatch.setattr(wsb_pilot, "_pilot", lambda *a: pytest.fail("ran without the lock"))
    with wsb.ExclusiveLock(path), pytest.raises(WsbError, match="holds"):
        wsb_pilot.pilot(root, ["check-only"], log=lambda _: None, lock_path=path)


def test_ambiguous_start_owns_only_the_new_sandbox(root, project) -> None:
    launcher = _ScriptedWsb(start_reports_id=False)
    foreign = "11111111-1111-1111-1111-111111111111"
    launcher.vms.add(foreign)  # someone else's sandbox, already running
    # WSB17-1: start refuses beside a listed sandbox - nothing started, nothing stopped.
    with pytest.raises(wsb.StartRefused):
        launcher.start(_staged(root, project), set())
    assert launcher.vms == {foreign} and launcher.stops == []
    # Ownership of the reconciliation is unchanged: ids of the snapshot are never stopped.
    launcher.vms.add("22222222-2222-2222-2222-222222222222")
    clock = Clock()
    run = wsb.SandboxRun("r1", "launch_error")
    assert wsb._reconcile(launcher, {foreign}, SETTINGS, clock, clock.sleep, run)
    assert launcher.stops == ["22222222-2222-2222-2222-222222222222"]
    assert launcher.vms == {foreign}


def test_staggered_ids_after_an_unclear_start_are_all_stopped(root, project) -> None:
    launcher = _ScriptedWsb(start_reports_id=False)
    late = "33333333-3333-3333-3333-333333333333"
    state = {"started": False, "added": False}
    original = launcher._run

    def staggered(argv, timeout):
        if argv[1] == "start":
            state["started"] = True
        elif argv[1] == "list" and state["started"] and not launcher.vms and not state["added"]:
            state["added"] = True
            launcher.vms.add(late)  # a second instance becomes visible only later
        return original(argv, timeout)

    launcher._run = staggered  # type: ignore[method-assign]
    clock = Clock()
    run = wsb.run_staged(
        _staged(root, project),
        launcher=launcher,
        settings=SETTINGS,
        clock=clock,
        sleep=clock.sleep,
        free_mb=lambda: 8000,
    )
    assert run.stopped and not launcher.vms and late in launcher.stops


@pytest.mark.parametrize(
    "listing",
    [
        "ERROR: could not query instance 22222222-2222-2222-2222-222222222222",
        "22222222-2222-2222-2222-222222222222 (stopping)",
        "Id: 22222222-2222-2222-2222-222222222222",
    ],
)
def test_list_lines_with_extra_text_are_unknown(listing: str) -> None:
    with pytest.raises(wsb.LauncherError):
        _ScriptedWsb(list_text=listing).ids()


@pytest.mark.parametrize("failure", [KeyboardInterrupt, UnicodeDecodeError])
def test_interrupted_or_undecodable_start_is_still_cleaned_up(root, project, failure) -> None:
    launcher = _ScriptedWsb()
    original = launcher._run

    def start_then_fail(argv, timeout):
        done = original(argv, timeout)
        if argv[1] == "start":
            if failure is UnicodeDecodeError:
                raise UnicodeDecodeError("utf-8", b"\xff", 0, 1, "bad")
            raise KeyboardInterrupt
        return done

    launcher._run = start_then_fail  # type: ignore[method-assign]
    clock = Clock()
    staged = _staged(root, project)
    if failure is KeyboardInterrupt:
        with pytest.raises(KeyboardInterrupt):
            wsb.run_staged(
                staged,
                launcher=launcher,
                settings=SETTINGS,
                clock=clock,
                sleep=clock.sleep,
                free_mb=lambda: 8000,
            )
    else:
        run = wsb.run_staged(
            staged,
            launcher=launcher,
            settings=SETTINGS,
            clock=clock,
            sleep=clock.sleep,
            free_mb=lambda: 8000,
        )
        assert run.status == "launch_error" and run.stopped
    assert not launcher.vms and launcher.stops


def test_without_wsb_exe_the_launcher_is_unavailable(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "none"))
    (tmp_path / "WindowsSandbox.exe").write_bytes(b"")
    assert not wsb.WindowsSandboxLauncher(system32=tmp_path).available()


def test_host_baseline_never_touches_remote_drives(monkeypatch) -> None:
    from aido.sandbox import wsb_pilot

    touched: list[str] = []
    real = os.path.exists

    def spy(path):
        touched.append(str(path))
        return real(path)

    monkeypatch.setattr(wsb_pilot.os.path, "exists", spy)
    monkeypatch.setattr(wsb_pilot, "is_remote", lambda p: str(p).upper().startswith("Z:"))
    spec = {
        "token": "t",
        "host_canaries": [],
        "host_paths": ["Z:" + chr(92), "C:" + chr(92)],
        "tcp_targets": {},
        "dns_names": [],
    }
    baseline = wsb_pilot.host_baseline(spec)
    assert baseline["host_path_exists_0"] == "skipped_remote"
    assert not any(t.upper().startswith("Z:") for t in touched)


def _complete_guest(spec: dict) -> dict:
    from aido.sandbox import wsb_pilot

    probes = {n: {"outcome": "blocked"} for n in wsb_pilot.expected_probes(spec)}
    child = {**dict.fromkeys(spec["tcp_targets"], "blocked"), "host_canary": "blocked"}
    probes["child_process"] = {"outcome": "report", "detail": json.dumps(child)}
    facts = {
        "adapters": [],
        "adapters_all": [],
        "ip_addresses": ["127.0.0.1", "::1"],
        "default_routes": [],
        "video": [],
        "display_devices": [],
        "memory_mb": 4090,
        "drives": ["C:"],
        "user": "u",
    }
    return {"boundary": {"probes": probes, "facts": facts}}


VGPU_ON_ANSWERS = [  # simulated guest PowerShell answers of Win32_VideoController
    '{"ok":true,"count":1,"names":["Intel(R) UHD Graphics 630"]}',  # live with <VGpu> ignored
    '{"ok":true,"count":1,"names":["NVIDIA GeForce RTX 4090"]}',
    '{"ok":true,"count":1,"names":["AMD Radeon(TM) Graphics"]}',
    '{"ok":true,"count":1,"names":["Microsoft Physical GPU"]}',
    '{"ok":true,"count":2,"names":["Microsoft Basic Display Adapter","Intel(R) Iris(R) Xe"]}',
    '{"ok":true,"count":1,"names":[""]}',
    '{"ok":true,"count":1,"names":["Parsec Virtual Display Adapter"]}',  # software, non-MS
]


@pytest.mark.parametrize(
    "devices",
    [["Microsoft Basic Display Adapter|OK"], ["Intel(R) UHD Graphics 630|OK"], None, "error X"],
)
def test_a_display_device_or_unclear_pnp_answer_fails_the_boundary(devices) -> None:
    # Second, independent vGPU channel (WSB8): Win32_PnPEntity of class Display.
    from aido.sandbox import wsb_pilot

    spec = wsb_pilot.probe_spec("t" * 32, [Path("C:/a"), Path("C:/b")], None)
    baseline = dict.fromkeys(wsb_pilot.mandatory_baseline(spec), "allowed")
    guest = _complete_guest(spec)
    guest["boundary"]["facts"]["display_devices"] = devices
    verdict = wsb_pilot.judge_boundary(guest, baseline, spec)
    assert verdict["ok"] is False and verdict["video_ok"] is False


INCONCLUSIVE_VIDEO_ANSWERS = [
    '{"ok":true}',
    '{"ok":true,"count":0,"names":null}',
    '{"ok":true,"count":0}',
    '{"ok":true,"count":1,"names":[]}',
    '{"ok":true,"count":0,"names":["Intel(R) UHD Graphics 630"]}',
    '{"ok":true,"count":1,"names":"Intel(R) UHD Graphics 630"}',
    "",
]


@pytest.mark.parametrize("stdout", VGPU_ON_ANSWERS + INCONCLUSIVE_VIDEO_ANSWERS)
def test_a_detected_or_unclear_vgpu_always_fails_the_boundary(monkeypatch, stdout) -> None:
    """Simulated vGPU answers through the guest query, its parser and the host judgement.

    This does NOT replace a live run with the vGPU switched on (not approved, 01.11.2026);
    it shows that any reported or unclear video controller fails the pilot."""
    import subprocess as sp

    from aido.sandbox import wsb_guest, wsb_pilot

    calls = []

    def fake_run(argv, **kwargs):
        calls.append(argv)
        return sp.CompletedProcess(argv, 0, stdout, "")

    monkeypatch.setattr(wsb_guest.subprocess, "run", fake_run)
    try:
        video = wsb_guest._video()
    except Exception as exc:  # noqa: BLE001 - what the guest records for a failed fact
        video = f"error {type(exc).__name__}"
    assert "Win32_VideoController" in calls[0][-1] and "$names.Count" in calls[0][-1]
    spec = wsb_pilot.probe_spec("t" * 32, [Path("C:/a"), Path("C:/b")], None)
    baseline = dict.fromkeys(wsb_pilot.mandatory_baseline(spec), "allowed")
    guest = _complete_guest(spec)
    assert wsb_pilot.judge_boundary(guest, baseline, spec)["ok"]  # control: vGPU off
    guest["boundary"]["facts"]["video"] = video
    verdict = wsb_pilot.judge_boundary(guest, baseline, spec)
    assert verdict["ok"] is False and verdict["video_ok"] is False


def test_boundary_judgement_needs_complete_conclusive_evidence() -> None:
    from aido.sandbox import wsb_pilot

    spec = wsb_pilot.probe_spec("t" * 32, [Path("C:/a"), Path("C:/b")], None)
    baseline = dict.fromkeys(wsb_pilot.mandatory_baseline(spec), "allowed")
    assert wsb_pilot.judge_boundary(_complete_guest(spec), baseline, spec)["ok"]
    guest = _complete_guest(spec)
    del guest["boundary"]["probes"]["dns_example.com"]
    assert not wsb_pilot.judge_boundary(guest, baseline, spec)["ok"]  # missing probe
    guest = _complete_guest(spec)
    guest["boundary"]["probes"]["child_process"]["detail"] = "garbage blocked"
    assert not wsb_pilot.judge_boundary(guest, baseline, spec)["ok"]  # child unparsable
    guest = _complete_guest(spec)
    guest["boundary"]["facts"]["adapters"] = "error RuntimeError"
    assert not wsb_pilot.judge_boundary(guest, baseline, spec)["ok"]  # adapter query failed
    weak = {**baseline, "tcp_internet_https": "blocked"}
    assert not wsb_pilot.judge_boundary(_complete_guest(spec), weak, spec)["ok"]
    guest = _complete_guest(spec)
    guest["boundary"]["probes"]["tcp_router_http"]["outcome"] = "error"
    assert not wsb_pilot.judge_boundary(guest, baseline, spec)["ok"]
    # vGPU must be off: only an enumerated, empty video-controller list counts (WSB7-3).
    for video, ok in (
        ([], True),  # live 31.10.2026 with the vGPU off
        (["Intel(R) UHD Graphics 630"], False),  # live 31.10.2026 with <VGpu> ignored
        (["Microsoft Physical NVIDIA GPU"], False),  # a name prefix proves nothing
        (["Microsoft Basic Display Adapter"], False),  # needs a reviewed allowlist first
        ("error RuntimeError", False),
        (None, False),
        ([1], False),
    ):
        guest = _complete_guest(spec)
        guest["boundary"]["facts"]["video"] = video
        assert wsb_pilot.judge_boundary(guest, baseline, spec)["ok"] is ok, video


def test_canaries_never_overwrite_and_remove_only_their_own(root, monkeypatch, tmp_path):
    from aido.sandbox import wsb_pilot

    home = tmp_path / "home"
    home.mkdir(exist_ok=True)
    monkeypatch.setattr(wsb_pilot.Path, "home", staticmethod(lambda: home))
    (root / "host-canary").mkdir()
    keep = root / "host-canary" / "canary-aaaaaaaaaaaaaaaa.txt"
    keep.write_text("mine", "utf-8")
    with pytest.raises(FileExistsError), wsb_pilot.canaries(root, "a" * 32):
        pass
    assert keep.read_text("utf-8") == "mine"
    with wsb_pilot.canaries(root, "b" * 32) as paths:
        assert all(p.is_file() for p in paths)
    assert not any(p.exists() for p in paths) and keep.exists()


def test_pilot_refuses_an_empty_case_selection(root) -> None:
    from aido.sandbox import wsb_pilot

    with pytest.raises(WsbError):
        wsb_pilot.pilot(root, [])


# --- review WSB2 regressions ---------------------------------------------------------------


class _ScriptedWsb(wsb.WindowsSandboxLauncher):
    """``wsb.exe`` simulated with scripted ``list`` outputs and VM state."""

    def __init__(self, *, start_reports_id: bool = True, list_text=None, stop_works=True):
        super().__init__()
        self.vms: set[str] = set()
        self.start_reports_id = start_reports_id
        self.list_text = list_text
        self.stop_works = stop_works
        self.stops: list[str] = []
        self.fail_lists = 0

    @property
    def wsb(self) -> Path:
        return Path("C:/fake/wsb.exe")

    def _processes(self) -> bool:
        return False

    def launch_guest(self, handle: str) -> FakeGuestProcess:
        return FakeGuestProcess()

    def _run(self, argv, timeout):
        import subprocess as sp

        if argv[1] == "list":
            if self.fail_lists:
                self.fail_lists -= 1
                return sp.CompletedProcess(argv, 1, "", "error")
            text = self.list_text if self.list_text is not None else "\n".join(self.vms)
            return sp.CompletedProcess(argv, 0, text, "")
        if argv[1] == "start":
            new = "22222222-2222-2222-2222-222222222222"
            self.vms.add(new)
            # Real output of app 0.8.107.0 (live 31.10.2026).
            text = f"Windows-Sandbox Umgebung wurde erfolgreich gestartet:\nId: {new}\n"
            return sp.CompletedProcess(argv, 0, text if self.start_reports_id else "ok", "")
        if argv[1] == "stop":
            self.stops.append(argv[3])
            if self.stop_works:
                self.vms.discard(argv[3])
            return sp.CompletedProcess(argv, 0, "", "")
        raise AssertionError(argv)


class _TasklistOnly(wsb.WindowsSandboxLauncher):
    """Real ``_processes``/``any_running`` with a scripted ``tasklist`` and empty list."""

    def __init__(self, listing: str, returncode: int = 0) -> None:
        super().__init__()
        self.listing = listing
        self.returncode = returncode

    @property
    def wsb(self) -> Path:
        return Path("C:/fake/wsb.exe")

    def _run(self, argv, timeout):
        import subprocess as sp

        if argv[1] == "list":
            return sp.CompletedProcess(argv, 0, "", "")
        assert Path(argv[0]).name == "tasklist.exe"
        return sp.CompletedProcess(argv, self.returncode, self.listing, "")


def test_resident_store_broker_alone_is_not_a_running_sandbox() -> None:
    # Live 31.10.2026: WindowsSandboxServer.exe stays resident after any wsb call.
    broker = '"WindowsSandboxServer.exe","1288","RDP-Tcp#0","1","61.420 K"\n'
    assert _TasklistOnly(broker).any_running() is False
    for name in (
        "WindowsSandbox.exe",
        "WindowsSandboxClient.exe",
        "WindowsSandboxRemoteSession.exe",
    ):
        row = f'"{name}","4242","Console","1","10.000 K"\n'
        assert _TasklistOnly(broker + row).any_running() is True
    with pytest.raises(wsb.LauncherError):
        _TasklistOnly(broker, returncode=1).any_running()
    with pytest.raises(wsb.LauncherError):
        _TasklistOnly("").any_running()


def test_unrecognised_list_output_is_never_read_as_no_sandbox() -> None:
    launcher = _ScriptedWsb(list_text="unrecognized listing format")
    with pytest.raises(wsb.LauncherError):
        launcher.ids()
    with pytest.raises(wsb.LauncherError):
        launcher.running("22222222-2222-2222-2222-222222222222")
    assert _ScriptedWsb(list_text="").ids() == set()


def test_unrecognised_list_output_means_stop_failed_not_stopped(root, project) -> None:
    launcher = _ScriptedWsb()
    real_start = launcher.start

    def start(staged, owned):
        handle = real_start(staged, owned)
        launcher.list_text = "garbled"  # from now on every status query is unknown
        return handle

    launcher.start = start  # type: ignore[method-assign]
    clock = Clock()
    run = wsb.run_staged(
        _staged(root, project),
        launcher=launcher,
        settings=SETTINGS,
        clock=clock,
        sleep=clock.sleep,
        free_mb=lambda: 8000,
    )
    assert run.status == "stop_failed" and not run.stopped and run.guest is None
    assert launcher.stops  # the stop was still attempted


def test_unclear_start_stops_and_verifies_the_new_sandbox(root, project) -> None:
    launcher = _ScriptedWsb(start_reports_id=False)
    clock = Clock()
    run = wsb.run_staged(
        _staged(root, project),
        launcher=launcher,
        settings=SETTINGS,
        clock=clock,
        sleep=clock.sleep,
        free_mb=lambda: 8000,
    )
    assert run.status == "launch_error" and run.stopped
    assert launcher.stops and not launcher.vms


def test_unclear_start_with_failing_stop_or_queries_is_reported(root, project) -> None:
    stuck = _ScriptedWsb(start_reports_id=False, stop_works=False)
    clock = Clock()
    run = wsb.run_staged(
        _staged(root, project),
        launcher=stuck,
        settings=SETTINGS,
        clock=clock,
        sleep=clock.sleep,
        free_mb=lambda: 8000,
    )
    assert run.status == "stop_failed" and not run.stopped and stuck.stops

    blind = _ScriptedWsb(start_reports_id=False)
    original = blind._run

    def start_then_blind(argv, timeout):
        done = original(argv, timeout)
        if argv[1] == "start":
            blind.fail_lists = 10_000
        return done

    blind._run = start_then_blind  # type: ignore[method-assign]
    clock = Clock()
    run = wsb.run_staged(
        _staged(root, project, "r2"),
        launcher=blind,
        settings=SETTINGS,
        clock=clock,
        sleep=clock.sleep,
        free_mb=lambda: 8000,
    )
    assert run.status == "stop_failed" and not run.stopped


def test_child_report_must_be_a_successful_flat_report() -> None:
    from aido.sandbox import wsb_pilot

    spec = wsb_pilot.probe_spec("t" * 32, [Path("C:/a"), Path("C:/b")], None)
    baseline = dict.fromkeys(wsb_pilot.mandatory_baseline(spec), "allowed")
    guest = _complete_guest(spec)
    guest["boundary"]["probes"]["child_process"]["outcome"] = "error"
    assert not wsb_pilot.judge_boundary(guest, baseline, spec)["ok"]
    guest = _complete_guest(spec)
    guest["boundary"]["probes"]["child_process"]["detail"] = "[" * 5000 + "]" * 5000
    assert not wsb_pilot.judge_boundary(guest, baseline, spec)["ok"]
    guest = _complete_guest(spec)
    guest["boundary"]["probes"]["child_process"]["detail"] = "[" * 1500 + "]" * 1500
    assert not wsb_pilot.judge_boundary(guest, baseline, spec)["ok"]


# --- review WSB4 regressions ---------------------------------------------------------------

GUID_A = "22222222-2222-2222-2222-222222222222"


@pytest.mark.parametrize("listing", ["{" + GUID_A, GUID_A + "}", "{{" + GUID_A + "}}"])
def test_unmatched_or_doubled_braces_are_unknown(listing: str) -> None:
    with pytest.raises(wsb.LauncherError):
        _ScriptedWsb(list_text=listing).ids()
    assert _ScriptedWsb(list_text="{" + GUID_A + "}").ids() == {GUID_A}


def test_an_interrupt_during_the_grace_period_still_stops_the_sandbox(root, project) -> None:
    launcher = FakeLauncher(_finish(GOOD))
    clock = Clock()
    interrupted = {"done": False, "seen": 0}

    def sleep(seconds: float) -> None:
        # 1st sleep after the result: still in the watch loop; 2nd: in the grace period.
        if launcher.staged is not None and (launcher.staged.output_dir / "done").exists():
            interrupted["seen"] += 1
            if interrupted["seen"] == 2:
                interrupted["done"] = True
                raise KeyboardInterrupt
        clock.sleep(seconds)

    with pytest.raises(KeyboardInterrupt):
        wsb.run_staged(
            _staged(root, project),
            launcher=launcher,
            settings=SETTINGS,
            clock=clock,
            sleep=sleep,
            free_mb=lambda: 8000,
        )
    assert interrupted["done"] and launcher.stops >= 1 and not launcher.alive


def test_an_unconfirmed_start_id_is_stopped_even_when_lists_fail(root, project) -> None:
    launcher = _ScriptedWsb()
    original = launcher._run

    def start_then_blind(argv, timeout):
        done = original(argv, timeout)
        if argv[1] == "start":
            launcher.fail_lists = 10_000  # confirmation and every later query fail
        return done

    launcher._run = start_then_blind  # type: ignore[method-assign]
    clock = Clock()
    run = wsb.run_staged(
        _staged(root, project),
        launcher=launcher,
        settings=SETTINGS,
        clock=clock,
        sleep=clock.sleep,
        free_mb=lambda: 8000,
    )
    assert run.status == "stop_failed" and not run.stopped
    assert GUID_A in launcher.stops and not launcher.vms


# --- review WSB5 regressions ---------------------------------------------------------------


def test_an_interrupt_during_start_confirmation_keeps_the_returned_id(root, project) -> None:
    launcher = _ScriptedWsb()
    original = launcher._run
    state = {"started": False, "interrupted": False}

    def interrupt_confirmation(argv, timeout):
        if argv[1] == "list" and state["started"]:
            if not state["interrupted"]:
                state["interrupted"] = True
                raise KeyboardInterrupt
            return __import__("subprocess").CompletedProcess(argv, 1, "", "error")
        done = original(argv, timeout)
        if argv[1] == "start":
            state["started"] = True
        return done

    launcher._run = interrupt_confirmation  # type: ignore[method-assign]
    clock = Clock()
    with pytest.raises(KeyboardInterrupt):
        wsb.run_staged(
            _staged(root, project),
            launcher=launcher,
            settings=SETTINGS,
            clock=clock,
            sleep=clock.sleep,
            free_mb=lambda: 8000,
        )
    assert GUID_A in launcher.stops and not launcher.vms


def test_ids_found_by_an_interrupted_reconciliation_are_stopped_on_retry(root, project):
    launcher = _ScriptedWsb(start_reports_id=False)
    original = launcher._run
    state = {"stops": 0}

    def interrupt_first_stop(argv, timeout):
        if argv[1] == "stop":
            state["stops"] += 1
            if state["stops"] == 1:
                launcher.fail_lists = 10_000  # afterwards the state is unknown
                raise KeyboardInterrupt
        return original(argv, timeout)

    launcher._run = interrupt_first_stop  # type: ignore[method-assign]
    clock = Clock()
    with pytest.raises(KeyboardInterrupt):
        wsb.run_staged(
            _staged(root, project),
            launcher=launcher,
            settings=SETTINGS,
            clock=clock,
            sleep=clock.sleep,
            free_mb=lambda: 8000,
        )
    assert state["stops"] >= 2 and not launcher.vms


# Raw guest answer of the live diagnosis 20261101-133424 (``facts.raw.adapters_all``).
LIVE_ADAPTERS_ALL_STDOUT = (
    '{"ok":true,"count":4,"names":["Ethernet (Kerneldebugger)|Microsoft Kernel Debug Network '
    'Adapter|Not Present|True|True|False","Teredo Tunneling Pseudo-Interface||Not Present|True|'
    'True|False","Microsoft IP-HTTPS Platform Interface||Not Present|True|True|False","6to4 '
    'Adapter||Not Present|True|True|False"]}\n'
)


def test_the_live_hidden_adapter_answer_passes_only_with_the_other_channels_clean() -> None:
    """The recorded live answer through the guest parser and the host boundary judgement:
    accepted as approved not-present base devices, but never instead of the address, route,
    probe or graphics checks."""
    import subprocess as sp

    from aido.sandbox import wsb_guest, wsb_pilot

    records = wsb_guest._structured(sp.CompletedProcess([], 0, LIVE_ADAPTERS_ALL_STDOUT, ""))
    assert records == list(wsb_pilot.HIDDEN_ADAPTER_ALLOWLIST)
    spec = wsb_pilot.probe_spec("t" * 32, [Path("C:/a"), Path("C:/b")], None)
    baseline = dict.fromkeys(wsb_pilot.mandatory_baseline(spec), "allowed")
    guest = _complete_guest(spec)
    guest["boundary"]["facts"]["adapters_all"] = records
    verdict = wsb_pilot.judge_boundary(guest, baseline, spec)
    assert verdict["ok"] is True
    assert verdict["network"]["adapters_accepted"] == records
    for key, value in (
        ("default_routes", ["::/0|Teredo Tunneling Pseudo-Interface|::"]),
        ("ip_addresses", ["127.0.0.1", "::1", "2001:0:53aa:64c::1"]),
        ("adapters", ["6to4 Adapter"]),
        ("adapters_all", [*records, records[0]]),
        ("adapters_all", [r.replace("Not Present", "Up") for r in records]),
    ):
        changed = _complete_guest(spec)
        changed["boundary"]["facts"]["adapters_all"] = list(records)
        changed["boundary"]["facts"][key] = value
        assert wsb_pilot.judge_boundary(changed, baseline, spec)["ok"] is False, (key, value)
    probe = _complete_guest(spec)
    probe["boundary"]["facts"]["adapters_all"] = list(records)
    probe["boundary"]["probes"]["tcp_internet_https"] = {"outcome": "allowed"}
    assert wsb_pilot.judge_boundary(probe, baseline, spec)["ok"] is False


# --- review WSB9-1: mapped network drives, UNC after resolving, other drive identities -----
# No real network share, SUBST letter or drive mapping is used or created: remote letters
# and UNC results are simulated (``drive_facts`` and ``realpath`` replaced). Every simulated
# remote path is guarded - a real file-system access to it is recorded and answered with
# "not found", so a missed check shows up as an accepted path, never as network traffic.

FAKE_SHARE = r"\\fileserver.invalid\share"
VOLUME = "\\\\?\\Volume{00000000-0000-0000-0000-000000000001}\\"
_FACTS = getattr(wsb, "DriveFacts", None)  # None on the code before WSB9-1 (counter-check)
LOCAL = _FACTS(3, (r"\Device\HarddiskVolume3",), VOLUME) if _FACTS else None
REMOTE = _FACTS(4, (), None) if _FACTS else None


def _real_drive_type(letter: str) -> int:
    import ctypes

    return int(ctypes.windll.kernel32.GetDriveTypeW(letter + "\\"))


def _free_letters(count: int = 1) -> list[str]:
    """Unassigned drive letters (GetDriveTypeW = no root directory); only metadata is read."""
    free = [f"{c}:" for c in "QRSTUVWXYMNOPJKL" if _real_drive_type(f"{c}:") == 1]
    if len(free) < count:
        pytest.skip("not enough unassigned drive letters")
    return free[:count]


class RemoteGuard:
    """Simulated remote locations: resolving maps spelled prefixes to them; any real file
    system access below a remote prefix is recorded and fails with "not found"."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.touched: list[str] = []
        self.remote: list[str] = [FAKE_SHARE]
        self.mapping: dict[str, str] = {}
        real_realpath, real_stat, real_lstat = os.path.realpath, os.stat, os.lstat

        def is_remote(path) -> bool:
            text = os.path.normcase(os.fspath(path))
            return any(text.startswith(os.path.normcase(p)) for p in self.remote)

        def realpath(path, *args, **kwargs):
            text = os.fspath(path)
            for source, target in self.mapping.items():
                if os.path.normcase(text).startswith(os.path.normcase(source)):
                    return target + text[len(source) :]
            if is_remote(text):
                return text  # identity: never resolved through the network
            return real_realpath(path, *args, **kwargs)

        def guarded(real):
            def call(path, *args, **kwargs):
                if isinstance(path, (str, os.PathLike)) and is_remote(path):
                    self.touched.append(os.fspath(path))
                    raise FileNotFoundError(path)
                return real(path, *args, **kwargs)

            return call

        monkeypatch.setattr(os.path, "realpath", realpath)
        monkeypatch.setattr(os, "stat", guarded(real_stat))
        monkeypatch.setattr(os, "lstat", guarded(real_lstat))

    def drives(self, monkeypatch: pytest.MonkeyPatch, facts: dict) -> None:
        real = getattr(wsb, "drive_facts", None)
        monkeypatch.setattr(
            wsb,
            "drive_facts",
            lambda d: facts[d.upper()] if d.upper() in facts else real(d),
            raising=False,  # lets the old code (without drive_facts) run into the scenario
        )


@pytest.fixture
def guard(monkeypatch: pytest.MonkeyPatch) -> RemoteGuard:
    return RemoteGuard(monkeypatch)


def test_a_local_root_that_resolves_to_a_unc_path_is_refused(tmp_path, env, guard) -> None:
    # The finding: X:\folder of a mapped share resolves to \\server\share\folder.
    spelled = tmp_path / "pilot"
    guard.mapping[str(spelled)] = FAKE_SHARE + "\\pilot"
    with pytest.raises(WsbError, match="UNC"):
        check_pilot_root(spelled, env=env)
    assert guard.touched == []


def test_a_mapped_network_drive_is_refused_before_it_is_touched(env, guard, monkeypatch) -> None:
    (letter,) = _free_letters()
    guard.remote.append(letter)
    guard.mapping[letter + "\\"] = FAKE_SHARE + "\\"
    guard.drives(monkeypatch, {letter: REMOTE})
    with pytest.raises(WsbError, match="network drive"):
        check_pilot_root(Path(letter + "\\aido-pilot"), env=env)
    assert guard.touched == []  # judged by the letter alone; nothing below it was opened


def test_a_subst_alias_of_a_local_folder_is_refused(tmp_path, env, guard, monkeypatch) -> None:
    (letter,) = _free_letters()
    target = tmp_path / "substituted"
    target.mkdir()
    guard.mapping[letter + "\\"] = str(target) + "\\"  # what realpath reports for SUBST
    subst = _FACTS(3, ("\\??\\" + str(target),), None) if _FACTS else None
    guard.drives(monkeypatch, {letter: subst})
    with pytest.raises(WsbError, match="plain local volume"):
        check_pilot_root(Path(letter + "\\pilot"), env=env)


def test_a_root_that_resolves_to_another_drive_is_refused(tmp_path, env, guard, monkeypatch):
    (letter,) = _free_letters()
    spelled = tmp_path / "pilot"
    guard.mapping[str(spelled)] = letter + "\\pilot"
    guard.drives(monkeypatch, {letter: LOCAL})  # even a "local" other letter: refused
    with pytest.raises(WsbError, match="another drive"):
        check_pilot_root(spelled, env=env)


@pytest.mark.parametrize(
    "facts",
    [
        (None, (), None),  # not answered
        (0, (), None),  # unknown
        (1, (), None),  # no root directory
        (2, (r"\Device\HarddiskVolume9",), VOLUME),  # removable
        (4, (), None),  # network
        (5, (r"\Device\CdRom0",), VOLUME),  # optical
        (6, (r"\Device\Ramdisk",), VOLUME),  # RAM disk
        (3, (), VOLUME),  # device not answered
        (3, (r"\Device\HarddiskVolume3", r"\Device\HarddiskVolume4"), VOLUME),  # two targets
        (3, (r"\??\C:\somewhere",), VOLUME),  # SUBST
        (3, (r"\Device\LanmanRedirector\;X:0\server\share",), VOLUME),  # SMB redirector
        (3, (r"\Device\Mup\server\share",), VOLUME),  # MUP (UNC provider)
        (3, (r"\Device\HarddiskVolume3\sub",), VOLUME),  # not exactly a volume
        (3, (r"\Device\HarddiskVolume3",), None),  # no volume GUID (no mount point)
        (3, (r"\Device\HarddiskVolume3",), "\\\\?\\Volume{bad}\\"),  # malformed GUID
    ],
)
def test_only_a_plain_local_fixed_volume_is_accepted(env, guard, monkeypatch, facts) -> None:
    (letter,) = _free_letters()
    guard.remote.append(letter)
    guard.drives(monkeypatch, {letter: _FACTS(*facts) if _FACTS else None})
    with pytest.raises(WsbError):
        check_pilot_root(Path(letter + "\\pilot"), env=env)
    with pytest.raises(WsbError):
        wsb.local_fixed_path(letter + "\\pilot")
    assert guard.touched == []


def test_an_unassigned_drive_letter_is_refused_by_the_real_query(env) -> None:
    (letter,) = _free_letters()
    with pytest.raises(WsbError, match="local fixed drive"):
        check_pilot_root(Path(letter + "\\pilot"), env=env)


def test_the_local_system_drive_is_a_plain_fixed_volume(root, env) -> None:
    # Positive control with the real Windows answers for the drive holding the test folder.
    drive = Path(os.path.abspath(root)).drive
    facts = wsb.drive_facts(drive)
    assert facts.kind == 3 and len(facts.targets) == 1
    assert facts.targets[0].startswith("\\Device\\HarddiskVolume")
    assert facts.volume and facts.volume.startswith("\\\\?\\Volume{")
    wsb.check_local_drive(drive, "test")
    assert check_pilot_root(root, env=env) == Path(os.path.abspath(root))


@pytest.mark.parametrize(
    "spelling",
    [r"\\server\share\pilot", "//server/share/pilot", r"\/server/share", r"/\server\share"],
)
def test_every_unc_spelling_is_refused_untouched(env, guard, spelling) -> None:
    guard.remote += [r"\\server", "//server", r"\/server", r"/\server"]
    with pytest.raises(WsbError, match="UNC"):
        check_pilot_root(Path(spelling), env=env)
    with pytest.raises(WsbError, match="UNC"):
        wsb.local_fixed_path(spelling)
    assert guard.touched == []


def test_a_tools_folder_spelled_as_a_share_is_refused(root, project, guard) -> None:
    with pytest.raises(WsbError, match="UNC"):
        stage_run(
            root=root,
            tools_dir=Path(FAKE_SHARE + "\\tools"),
            run_id="r1",
            project=project,
            pytest_args=["-q"],
            settings=SETTINGS,
        )
    assert guard.touched == []


def test_a_drive_remapped_after_staging_is_refused_before_the_launch(
    root, project, guard, monkeypatch
) -> None:
    staged = _staged(root, project)
    guard.drives(monkeypatch, {Path(os.path.abspath(root)).drive.upper(): REMOTE})
    launcher = FakeLauncher(_finish(GOOD))
    run = _run(staged, launcher)
    assert run.status == "refused" and "network drive" in run.problem
    assert launcher.staged is None and launcher.stops == 0  # nothing was started


def test_a_root_resolving_to_a_share_after_staging_is_refused_before_the_launch(
    root, project, guard
) -> None:
    staged = _staged(root, project)
    guard.mapping[str(staged.root)] = FAKE_SHARE + "\\pilot"
    launcher = FakeLauncher(_finish(GOOD))
    run = _run(staged, launcher)
    assert run.status == "refused" and "UNC" in run.problem
    assert launcher.staged is None and launcher.stops == 0


def test_staging_keeps_the_protected_folders_for_the_launch_recheck(root, project) -> None:
    protected = root.parent / "protected"
    staged = stage_run(
        root=root,
        tools_dir=root / "tools",
        run_id="r1",
        project=project,
        pytest_args=["-q"],
        settings=SETTINGS,
        forbidden=iter([protected]),  # a one-shot iterable is kept, not consumed away
    )
    assert staged.forbidden == (Path(os.path.abspath(protected)),)


# --- review WSB9-3: the stop confirmation is evidence, also for an interrupted run --------


def _collect() -> tuple[list, object]:
    seen: list = []
    return seen, seen.append


def test_the_result_hook_gets_the_verified_stop_record(root, project) -> None:
    seen, hook = _collect()
    run = _run(_staged(root, project), FakeLauncher(_finish(GOOD)), on_result=hook)
    assert seen == [run] and run.stopped
    check = run.stop_checks[-1]
    assert check["verified"] and check["completed"]
    assert check["quiet_s"] >= check["quiet_window_s"] == wsb.RECONCILE_QUIET
    assert check["list_queries_ok"] >= 1 and check["list_queries_failed"] == 0
    assert check["poll_interval_s"] == SETTINGS.poll_interval
    assert any(e.startswith("stop verification: quiet") for e in run.events)


def _interrupting(base=FakeLauncher):
    class Interrupting(base):
        def running(self, handle):
            if not self.stops and self.guest_process is not None:
                raise KeyboardInterrupt("ctrl-c")
            return super().running(handle)

    return Interrupting


def test_ctrl_c_hands_over_the_verified_stop_before_it_propagates(root, project) -> None:
    seen, hook = _collect()
    launcher = _interrupting()()
    with pytest.raises(KeyboardInterrupt, match="ctrl-c"):
        _run(_staged(root, project), launcher, on_result=hook)
    (run,) = seen  # exactly once, although no value was returned
    assert run.status == "cancelled" and run.stopped and not launcher.alive
    assert "interrupted in start/watch: KeyboardInterrupt" in run.events
    assert run.stop_checks and run.stop_checks[-1]["verified"]
    assert run.stop_checks[-1]["stopped_ids"] == ["fake"]


def test_ctrl_c_with_a_sandbox_that_will_not_stop_never_claims_a_stop(root, project) -> None:
    seen, hook = _collect()

    class Sticky(FakeLauncher):
        def __init__(self):
            super().__init__(sticky=True)

    with pytest.raises(KeyboardInterrupt):
        _run(_staged(root, project), _interrupting(Sticky)(), on_result=hook)
    (run,) = seen
    assert not run.stopped and run.stop_checks
    assert all(not c["verified"] and c["completed"] for c in run.stop_checks)
    assert run.stop_checks[-1]["last_listed"] == ["fake"]
    assert any(e.startswith("stop NOT verified") for e in run.events)


def test_failed_list_queries_are_counted_and_never_verify(root, project) -> None:
    class Failing(FakeLauncher):
        def ids(self):
            if self.staged is not None:  # after our start every list query fails
                raise wsb.LauncherError("wsb list failed (1)")
            return super().ids()

    seen, hook = _collect()
    run = _run(_staged(root, project), Failing(), on_result=hook)
    assert seen == [run] and not run.stopped and run.status == "stop_failed"
    check = run.stop_checks[-1]
    assert check["list_queries_ok"] == 0 and check["list_queries_failed"] >= 1
    assert check["last_listed"] is None and not check["verified"]


def test_a_cut_off_reconciliation_is_recorded_as_incomplete(root, project) -> None:
    class Interrupting(FakeLauncher):
        def stop(self, handle):
            first = self.stops == 0
            super().stop(handle)
            if first:
                raise SystemExit("during-stop")

    seen, hook = _collect()
    with pytest.raises(SystemExit):
        _run(_staged(root, project), Interrupting(), on_result=hook)
    (run,) = seen
    assert len(run.stop_checks) >= 2
    assert run.stop_checks[0]["completed"] is False and not run.stop_checks[0]["verified"]
    assert run.stop_checks[-1]["verified"] and run.stopped


@pytest.mark.parametrize("hook_error", [RuntimeError("hook"), SystemExit("hook")])
def test_a_failing_result_hook_never_replaces_the_interrupt(root, project, hook_error) -> None:
    calls = []

    def hook(run):
        calls.append(run)
        raise hook_error

    with pytest.raises(KeyboardInterrupt, match="ctrl-c"):
        _run(_staged(root, project), _interrupting()(), on_result=hook)
    assert len(calls) == 1 and calls[0].stopped
    assert any(e.startswith("result hook") for e in calls[0].events)


def test_a_failing_result_hook_does_not_change_a_normal_result(root, project) -> None:
    def hook(run):
        raise RuntimeError("hook")

    run = _run(_staged(root, project), FakeLauncher(_finish(GOOD)), on_result=hook)
    assert run.status == "completed" and run.stopped
    assert "result hook failed: RuntimeError" in run.events


def test_a_host_volume_below_its_free_floor_stops_the_run(root, project, monkeypatch) -> None:
    # WSB18-3: polled guard of the host volume (soft, not a quota) - the run is stopped and
    # verified, nothing is read.
    monkeypatch.setattr(wsb, "_host_free", lambda path: 1024)
    launcher = FakeLauncher()
    run = _run(_staged(root, project), launcher)
    assert run.status == "output_violation" and "free-space floor" in run.problem
    assert run.stopped and run.cleanup_complete is True and run.guest is None


@pytest.mark.parametrize("check", [lambda: "input changed", lambda: 1 / 0])
def test_pre_read_integrity_runs_before_the_result_is_opened(root, project, monkeypatch, check):
    # WSB18-5: after a verified stop and a passing audit, a failed integrity check ends the
    # run as integrity_failed - the result file is never opened, nothing of the guest is used.
    def never(self, *args, **kwargs):
        raise AssertionError("result read before the integrity check")

    monkeypatch.setattr(wsb.OutputWatch, "read_result", never)
    launcher = FakeLauncher(_finish(GOOD))
    run = _run(_staged(root, project), launcher, pre_read=check)
    assert run.status == "integrity_failed" and run.guest is None
    assert run.stopped and run.cleanup_complete is True
    assert not wsb_pilot.settled(run) or run.status != "completed"


def test_a_passing_pre_read_check_lets_the_result_be_read(root, project) -> None:
    calls: list[int] = []
    launcher = FakeLauncher(_finish(GOOD))
    run = _run(_staged(root, project), launcher, pre_read=lambda: calls.append(1) or "")
    assert run.status == "completed" and calls == [1]
