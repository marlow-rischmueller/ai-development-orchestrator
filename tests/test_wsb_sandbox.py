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

from aido.sandbox import wsb
from aido.sandbox.wsb import (
    StagedRun,
    WsbError,
    WsbSettings,
    audit_config,
    check_pilot_root,
    read_guest_result,
    render_config,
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


def test_config_disables_every_sharing_feature_and_maps_one_writable_folder(root: Path) -> None:
    xml_text = render_config(
        input_dir=root / "runs" / "r1" / "in",
        tools_dir=root / "tools",
        output_dir=root / "runs" / "r1" / "out",
        settings=WsbSettings(),
    )
    for line in (
        "<Networking>Disable</Networking>",
        "<vGPU>Disable</vGPU>",
        "<ClipboardRedirection>Disable</ClipboardRedirection>",
        "<ProtectedClient>Enable</ProtectedClient>",
        "<MemoryInMB>4096</MemoryInMB>",
    ):
        assert line in xml_text
    assert audit_config(xml_text, allowed_root=root) == []
    assert xml_text.count("<ReadOnly>true</ReadOnly>") == 2


def test_audit_catches_network_writable_mappings_and_foreign_folders(root: Path) -> None:
    good = render_config(
        input_dir=root / "in",
        tools_dir=root / "tools",
        output_dir=root / "out",
        settings=WsbSettings(),
    )
    assert audit_config(
        good.replace("<Networking>Disable", "<Networking>Default"), allowed_root=root
    )
    assert audit_config(good.replace("<ReadOnly>true", "<ReadOnly>false", 1), allowed_root=root)
    elsewhere = good.replace(str(root / "tools"), "C:\\Users")
    assert any("outside the pilot root" in p for p in audit_config(elsewhere, allowed_root=root))
    # The runner is started only by ``wsb exec``; a LogonCommand would be a second start.
    assert "LogonCommand" not in good
    logon = good.replace(
        "</Configuration>",
        "  <LogonCommand><Command>cmd.exe</Command></LogonCommand>\n</Configuration>",
    )
    assert any("LogonCommand" in p for p in audit_config(logon, allowed_root=root))


def test_audit_requires_exact_element_names(root: Path) -> None:
    # Live 31.10.2026: <VGpu> was ignored by Windows Sandbox and left the vGPU enabled.
    good = render_config(
        input_dir=root / "in",
        tools_dir=root / "tools",
        output_dir=root / "out",
        settings=WsbSettings(),
    )
    assert audit_config(good, allowed_root=root) == []
    misspelt = good.replace("<vGPU>Disable</vGPU>", "<VGpu>Disable</VGpu>")
    problems = audit_config(misspelt, allowed_root=root)
    assert any("'VGpu'" in p for p in problems) and "vGPU is not Disable" in problems
    doubled = good.replace(
        "<Networking>Disable</Networking>",
        "<Networking>Disable</Networking><Networking>Enable</Networking>",
    )
    assert any("more than once" in p for p in audit_config(doubled, allowed_root=root))
    no_memory = good.replace("<MemoryInMB>4096</MemoryInMB>", "")
    assert "MemoryInMB is missing" in audit_config(no_memory, allowed_root=root)
    renamed = good.replace("<Configuration>", "<Config>").replace("</Configuration>", "</Config>")
    assert any("root element" in p for p in audit_config(renamed, allowed_root=root))


def test_memory_is_bounded() -> None:
    with pytest.raises(WsbError):
        WsbSettings(memory_mb=16384)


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

    def __init__(self, code=None) -> None:
        self.code = code
        self.killed = False

    def poll(self):
        return self.code

    def kill(self) -> None:
        self.killed = True


class FakeLauncher:
    """Simulates one sandbox; ``guest`` runs on the first poll and may write output."""

    def __init__(
        self, guest=None, *, available=True, busy=False, sticky=False, exec_code=None
    ) -> None:
        self.guest = guest
        self._available, self.busy, self.sticky = available, busy, sticky
        self.alive = False
        self.stops = 0
        self.staged: StagedRun | None = None
        self.exec_code = exec_code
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
        self.guest_process = FakeGuestProcess(self.exec_code)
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
    assert run.stopped and not launcher.alive and launcher.guest_process.killed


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


def test_ambiguous_start_owns_only_the_new_sandbox(root, project) -> None:
    launcher = _ScriptedWsb(start_reports_id=False)
    foreign = "11111111-1111-1111-1111-111111111111"
    launcher.vms.add(foreign)  # someone else's sandbox, already running
    with pytest.raises(wsb.StartUnclear) as caught:
        launcher.start(_staged(root, project), set())
    assert caught.value.before == {foreign}
    clock = Clock()
    run = wsb.SandboxRun("r1", "launch_error")
    assert wsb._reconcile(launcher, caught.value.before, SETTINGS, clock, clock.sleep, run)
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
    facts = {"adapters": [], "memory_mb": 4090, "video": [], "drives": ["C:"], "user": "u"}
    return {"boundary": {"probes": probes, "facts": facts}}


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
    # vGPU must be off: a host GPU in the guest or a failed video query is no success.
    for video, ok in (
        (["Intel(R) UHD Graphics 630"], False),  # live 31.10.2026 with <VGpu> ignored
        (["Microsoft Basic Display Adapter"], True),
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


@pytest.mark.parametrize(
    ("stdout", "code", "names"),
    [
        ('{"ok":true,"names":[]}', 0, []),
        ('{"ok":true,"names":"Ethernet"}', 0, ["Ethernet"]),
        ('{"ok":true,"names":["A","B"]}', 0, ["A", "B"]),
        ("", 0, None),
        ('{"ok":false}', 0, None),
        ('{"ok":true,"names":[]}', 1, None),
    ],
)
def test_guest_fact_queries_need_an_explicit_success_record(stdout, code, names) -> None:
    import subprocess as sp

    from aido.sandbox import wsb_guest

    done = sp.CompletedProcess([], code, stdout, "")
    if names is None:
        with pytest.raises((RuntimeError, ValueError)):
            wsb_guest._structured(done)
    else:
        assert wsb_guest._structured(done) == names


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
