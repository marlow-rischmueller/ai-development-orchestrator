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
        "<VGpu>Disable</VGpu>",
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


class FakeLauncher:
    """Simulates one sandbox; ``guest`` runs on the first poll and may write output."""

    def __init__(self, guest=None, *, available=True, busy=False, sticky=False) -> None:
        self.guest = guest
        self._available, self.busy, self.sticky = available, busy, sticky
        self.alive = False
        self.stops = 0
        self.staged: StagedRun | None = None

    def available(self) -> bool:
        return self._available

    def any_running(self) -> bool:
        return self.busy

    def start(self, staged: StagedRun) -> str:
        self.alive, self.staged = True, staged
        return "fake"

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
    assert run.status == "output_limit" and run.stopped

    def many(out: Path) -> None:
        for i in range(SETTINGS.output_file_limit + 1):
            (out / f"f{i}").write_text("", "utf-8")

    assert _run(_staged(root, project, "r2"), FakeLauncher(many)).status == "output_limit"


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
    assert not run.stopped and any("did not stop" in e for e in run.events)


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
