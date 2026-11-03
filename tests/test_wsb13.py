# ruff: noqa: F811 - the fixtures imported from test_wsb_sandbox/test_wsb_nofollow are parameters
"""Review WSB10-EXT (WSB13-1 ... WSB13-5): regression tests.

Only fakes, local temporary folders and junctions; no sandbox is started, no worker answer
is used. Tests marked "counter-check" fail on the code before the WSB13 fixes (``3c13416``).
"""

from __future__ import annotations

import os
import threading
import time
from dataclasses import replace
from pathlib import Path

import pytest

from aido.sandbox import wsb, wsb_pilot
from aido.sandbox.wsb import WsbError, run_staged
from test_wsb_nofollow import _secret, _staged, fs  # noqa: F401 - fixture fs used by name
from test_wsb_sandbox import (  # noqa: F401 - fixtures env, root, project are used by name
    GOOD,
    SETTINGS,
    Clock,
    FakeGuestProcess,
    FakeLauncher,
    _junction,
    _result,
    env,
    project,
    root,
)

pytestmark = pytest.mark.skipif(os.name != "nt", reason="Windows Sandbox is Windows-only")

FAST = replace(SETTINGS, inspect_timeout=0.5)


def _guest_ok(out: Path) -> None:
    _result(out, GOOD)
    (out / "done").write_text("done", "utf-8")


def _bounded(staged, launcher, *, settings=FAST, clock=None, **kwargs) -> dict:
    """run_staged on a helper thread, joined with a real-time limit: a supervisor that is
    held up by a blocked output call fails the test instead of hanging it."""
    clock = clock or Clock()
    box: dict = {}

    def body() -> None:
        try:
            box["run"] = run_staged(
                staged,
                launcher=launcher,
                settings=settings,
                clock=clock,
                sleep=clock.sleep,
                free_mb=lambda: 8000,
                **kwargs,
            )
        except BaseException as exc:  # noqa: BLE001 - handed to the test
            box["error"] = exc

    thread = threading.Thread(target=body, daemon=True)
    began = time.monotonic()
    thread.start()
    thread.join(30)
    assert not thread.is_alive(), "the supervisor was held up by a blocked output call"
    box["real_s"] = time.monotonic() - began
    return box


def _blocking(monkeypatch, method: str, *, after: int = 0) -> threading.Event:
    """``OutputWatch.<method>`` blocks (really, on a thread) from call number ``after`` on,
    until the returned event is set - a stand-in for an OS call held by an oplock."""
    release = threading.Event()
    real = getattr(wsb.OutputWatch, method)
    calls = [0]

    def call(self, *args, **kwargs):
        calls[0] += 1
        if calls[0] > after:
            release.wait(60)
        return real(self, *args, **kwargs)

    monkeypatch.setattr(wsb.OutputWatch, method, call)
    return release


# --- WSB13-1: no path-based result reader ---------------------------------------------------


def test_there_is_no_path_based_result_reader_any_more() -> None:
    # counter-check: 3c13416 exported read_guest_result(output_dir, ...), which opened
    # output_dir / "result.json" by path and so followed a link in a parent component.
    assert not hasattr(wsb, "read_guest_result")
    assert not hasattr(wsb, "_read_result_fd")


def test_a_parent_junction_to_a_folder_with_a_valid_result_is_refused(tmp_path, fs) -> None:
    target = _secret(tmp_path)  # holds a valid result.json and done
    out = tmp_path / "guest-output"
    _junction(out, target)
    fs.start()
    with pytest.raises(WsbError):
        wsb.OutputWatch.open(out)
    assert fs.inside(target) == [] and fs.through(out) == []


def test_a_run_folder_swapped_for_a_junction_before_the_launch_reads_nothing(
    root, project, tmp_path, fs
) -> None:
    target = tmp_path / "elsewhere"
    (target / "out").mkdir(parents=True)
    _result(target / "out", GOOD)
    (target / "out" / "done").write_text("done", "utf-8")
    staged = _staged(root, project)
    staged.run_dir.rename(staged.run_dir.with_name("r1-moved"))
    _junction(staged.run_dir, target)  # the output's *parent* now leads elsewhere
    launcher = FakeLauncher(_guest_ok)
    fs.start()
    box = _bounded(staged, launcher)
    run = box["run"]
    assert run.status == "refused" and run.guest is None and launcher.launched == []
    assert fs.inside(target) == []


def test_the_result_is_read_only_after_a_passing_final_audit(tmp_path) -> None:
    out = tmp_path / "out"
    out.mkdir()
    _guest_ok(out)
    with wsb.OutputWatch.open(out) as watch:
        # counter-check: 3c13416 read_result had no audit gate.
        assert watch.read_result("r1", 4096) == (
            None,
            "output not audited after a verified stop; nothing read",
        )
        state = watch.final_audit(max_files=20, max_bytes=1 << 20)
        assert not state.violation and state.done
        data, problem = watch.read_result("r1", 4096)
        assert problem == "" and data["pytest"]["status"] == "passed"
        (out / "extra").mkdir()  # a failing audit withdraws the permission again
        assert watch.final_audit(max_files=20, max_bytes=1 << 20).violation
        assert watch.read_result("r1", 4096)[0] is None


# --- WSB13-2: a blocked output call cannot hold up the supervisor -----------------------------


def test_a_look_that_returns_late_with_done_is_a_host_timeout(root, project, monkeypatch) -> None:
    # counter-check: 3c13416 judged "done" before the deadline and returned "completed".
    clock = Clock()
    real = wsb.OutputWatch.usage

    def late(self, *args, **kwargs):
        state = real(self, *args, **kwargs)
        if state.done:
            clock.now += 1_000_000.0  # the look took "forever" and then reported done
        return state

    monkeypatch.setattr(wsb.OutputWatch, "usage", late)
    launcher = FakeLauncher(_guest_ok)
    run = _bounded(_staged(root, project), launcher, clock=clock)["run"]
    assert run.status == "host_timeout" and run.guest is None
    assert run.stopped and run.cleanup_complete is True and launcher.stops >= 1


def test_a_blocked_look_during_the_run_still_stops_the_sandbox(root, project, monkeypatch) -> None:
    # counter-check: 3c13416 waited inside the blocked call; this test's 30 s limit fails.
    release = _blocking(monkeypatch, "usage", after=1)  # the pre-launch look still works
    launcher = FakeLauncher(_guest_ok)
    try:
        box = _bounded(_staged(root, project), launcher)
    finally:
        release.set()
    run = box["run"]
    assert run.status == "io_stalled" and run.io_stalled and run.guest is None
    assert launcher.stops >= 1 and run.stopped and not launcher.alive
    assert run.stop_checks and run.stop_checks[-1]["verified"] is True
    assert box["real_s"] < 15
    assert not wsb_pilot.settled(run)  # the series ends here


@pytest.mark.parametrize("method", ["final_audit", "read_result"])
def test_a_blocked_call_after_the_stop_reads_nothing(root, project, monkeypatch, method) -> None:
    release = _blocking(monkeypatch, method)
    launcher = FakeLauncher(_guest_ok)
    try:
        box = _bounded(_staged(root, project), launcher)
    finally:
        release.set()
    run = box["run"]
    assert run.status == "io_stalled" and run.io_stalled and run.guest is None
    assert run.stopped and launcher.stops >= 1


def test_the_inspector_bounds_waits_and_stays_stalled() -> None:
    inspector = wsb.Inspector(0.3)
    assert inspector.call(lambda: 42) == 42
    with pytest.raises(ZeroDivisionError):
        inspector.call(lambda: 1 / 0)
    gate = threading.Event()
    began = time.monotonic()
    with pytest.raises(wsb.InspectionStalled):
        inspector.call(lambda: gate.wait(60))
    assert time.monotonic() - began < 5 and inspector.stalled
    with pytest.raises(wsb.InspectionStalled):  # refused at once, not queued behind it
        inspector.call(lambda: 1)

    class Watch:
        closed = threading.Event()

        def close(self) -> None:
            self.closed.set()

    watch = Watch()
    inspector.close(watch)  # never waits; runs only after the blocked call returns
    assert not watch.closed.is_set()
    gate.set()
    assert watch.closed.wait(5)


# --- WSB13-3: the host-side client is reported on every path ----------------------------------


def test_interrupt_with_an_unkillable_client_is_stop_failed_for_on_result(root, project) -> None:
    # counter-check: 3c13416 handed status "cancelled", stopped=True to on_result although
    # the wsb exec client was still alive.
    client = FakeGuestProcess(kill_error=OSError("access denied"))  # poll() stays None
    launcher = FakeLauncher(client=client)
    seen: list = []

    def interrupt() -> int:
        raise KeyboardInterrupt

    clock = Clock()
    with pytest.raises(KeyboardInterrupt):  # the original interrupt still wins
        run_staged(
            _staged(root, project),
            launcher=launcher,
            settings=FAST,
            clock=clock,
            sleep=clock.sleep,
            free_mb=interrupt,
            on_result=seen.append,
        )
    (run,) = seen
    assert run.stopped is True  # the VM itself was stopped and verified ...
    assert run.client_ended is False and run.cleanup_complete is False  # ... the client not
    assert run.status == "stop_failed" and "exec client may still run" in run.problem
    assert "cancelled" in run.problem and run.guest is None
    assert any("could not be confirmed as ended" in e for e in run.events)
    assert not wsb_pilot.settled(run)


def test_unkillable_client_on_the_normal_path_is_stop_failed(root, project) -> None:
    client = FakeGuestProcess(kill_error=OSError("access denied"))
    run = _bounded(_staged(root, project), FakeLauncher(_guest_ok, client=client))["run"]
    assert run.status == "stop_failed" and run.guest is None
    assert run.stopped and run.client_ended is False and run.cleanup_complete is False


def test_a_normal_run_confirms_both_and_a_refused_one_needs_no_cleanup(root, project) -> None:
    run = _bounded(_staged(root, project), FakeLauncher(_guest_ok))["run"]
    assert run.status == "completed" and run.guest is not None
    assert run.stopped and run.client_ended is True and run.cleanup_complete is True
    assert wsb_pilot.settled(run)
    busy = _bounded(_staged(root, project, "r2"), FakeLauncher(busy=True))["run"]
    assert busy.status == "busy" and busy.client_ended is None and busy.cleanup_complete is None
    assert not wsb_pilot.settled(busy)


# --- WSB13-4: hard links are not imported -----------------------------------------------------


def test_a_hard_link_in_the_project_is_refused_and_nothing_private_is_staged(
    root, project, tmp_path
) -> None:
    # counter-check: 3c13416 copied the private bytes through the hard link.
    private = tmp_path / "private-dont-copy.txt"
    private.write_bytes(b"PRIVATE-CANARY-17")
    os.link(private, project / "innocuous.txt")
    with pytest.raises(WsbError, match="hard link"):
        _staged(root, project)
    for path in (root / "runs").rglob("*"):
        if path.is_file():
            assert b"PRIVATE-CANARY-17" not in path.read_bytes()


def test_copy_tree_safe_refuses_a_hard_link_also_deep_down(tmp_path) -> None:
    source = tmp_path / "src"
    (source / "a" / "b").mkdir(parents=True)
    (source / "a" / "b" / "ok.txt").write_text("fine", "utf-8")
    outside = tmp_path / "outside.txt"
    outside.write_text("secret", "utf-8")
    os.link(outside, source / "a" / "b" / "alias.txt")
    with pytest.raises(WsbError, match="hard link"):
        wsb.copy_tree_safe(source, tmp_path / "copy", max_bytes=10_000, max_files=100)


# --- WSB13-5: the recorder notices content access before the stop (mutation controls) ---------


class _Marking(FakeLauncher):
    def __init__(self, fs, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.fs = fs

    def stop(self, handle):
        self.fs.mark("STOP")
        super().stop(handle)


def _recorded_run(root, project, fs) -> list[str]:
    def guest(out: Path) -> None:
        with fs.paused():
            _guest_ok(out)

    staged = _staged(root, project)
    fs.start()
    _bounded(staged, _Marking(fs, guest))
    return fs.access_problems()


def test_recorder_baseline_has_no_problem(root, project, fs) -> None:
    assert _recorded_run(root, project, fs) == []


def test_recorder_sees_a_content_open_before_the_stop(root, project, fs, monkeypatch) -> None:
    real = wsb.OutputWatch.entry

    def entry(self, name, access, **kwargs):  # mutation: GENERIC_READ while the guest runs
        return real(self, name, access | wsb.GENERIC_READ, **kwargs)

    monkeypatch.setattr(wsb.OutputWatch, "entry", entry)
    assert any("content access before the stop" in p for p in _recorded_run(root, project, fs))


def test_recorder_sees_a_read_before_the_stop(root, project, fs, monkeypatch) -> None:
    real = wsb.OutputWatch.usage

    def usage(self, *args, **kwargs):  # mutation: peek into result.json during the run
        state = real(self, *args, **kwargs)
        with self.entry("result.json", wsb.GENERIC_READ | wsb.SYNCHRONIZE) as handle:
            if handle is not None:
                wsb._read_handle(handle, 16)
        return state

    monkeypatch.setattr(wsb.OutputWatch, "usage", usage)
    assert any("ReadFile before the stop" in p for p in _recorded_run(root, project, fs))


def test_recorder_sees_a_following_open(root, project, fs, monkeypatch) -> None:
    monkeypatch.setattr(wsb, "_FILE_OPEN_REPARSE_POINT", 0)  # mutation: follow links
    assert any("not as itself" in p for p in _recorded_run(root, project, fs))


# --- WSB14 (Codex round WSB13-CODEX on 3722f5a) ------------------------------------------------


class _InterruptingInspector(wsb.Inspector):
    """Delivers Ctrl+C inside the wait for a call that is still running (WSB14-1)."""

    armed = threading.Event()

    def _wait(self, ready, seconds):
        if self.armed.is_set() and not ready.is_set():
            self.armed.clear()
            raise KeyboardInterrupt
        return ready.wait(seconds)


def test_an_interrupted_wait_leaves_the_inspector_stalled() -> None:
    # counter-check: 3722f5a left stalled=False after an interrupted wait.
    inspector = _InterruptingInspector(5.0)
    gate = threading.Event()
    _InterruptingInspector.armed.set()
    with pytest.raises(KeyboardInterrupt):
        inspector.call(lambda: gate.wait(60))
    assert inspector.stalled
    gate.set()
    done = _InterruptingInspector(5.0)
    assert done.call(lambda: 7) == 7 and not done.stalled  # finished calls stay clean


def test_ctrl_c_during_a_blocked_look_is_never_settled(root, project, monkeypatch) -> None:
    # counter-check (WSB14-1): 3722f5a reported cancelled, io_stalled=False, settled=True.
    release = _blocking(monkeypatch, "usage", after=1)
    monkeypatch.setattr(wsb, "Inspector", _InterruptingInspector)
    seen: list = []
    real_running = FakeLauncher.running

    class Arming(FakeLauncher):
        def running(self, handle):
            _InterruptingInspector.armed.set()  # the next blocked wait gets Ctrl+C
            return real_running(self, handle)

    def arm_on_start(self, staged, owned):
        _InterruptingInspector.armed.set()
        return FakeLauncher.start(self, staged, owned)

    monkeypatch.setattr(Arming, "start", arm_on_start)
    try:
        box = _bounded(_staged(root, project), Arming(_guest_ok), on_result=seen.append)
    finally:
        release.set()
    assert isinstance(box.get("error"), KeyboardInterrupt)
    (run,) = seen
    assert run.io_stalled and run.status == "cancelled" and run.guest is None
    assert run.stopped and not wsb_pilot.settled(run)


def test_completed_is_never_reported_before_the_result_was_read(root, project) -> None:
    # counter-check (WSB14-2): an interrupt in the first stop attempt after the marker made
    # on_result see "completed" with no result.
    class InterruptedStop(FakeLauncher):
        interrupted = False

        def stop(self, handle):
            super().stop(handle)
            if not self.interrupted:
                self.interrupted = True
                raise KeyboardInterrupt

    seen: list = []
    box = _bounded(_staged(root, project), InterruptedStop(_guest_ok), on_result=seen.append)
    assert isinstance(box.get("error"), KeyboardInterrupt)
    (run,) = seen
    assert run.status != "completed" and run.guest is None
    assert run.status == "cancelled" and "completion marker" in run.problem


def test_an_error_in_the_final_audit_is_not_reported_as_completed(
    root, project, monkeypatch
) -> None:
    def broken(self, **kwargs):
        raise RuntimeError("unexpected")

    monkeypatch.setattr(wsb.OutputWatch, "final_audit", broken)
    seen: list = []
    box = _bounded(_staged(root, project), FakeLauncher(_guest_ok), on_result=seen.append)
    assert isinstance(box.get("error"), RuntimeError)
    (run,) = seen
    assert run.status == "launch_error" and run.guest is None


def test_a_normal_run_still_ends_completed_with_its_result(root, project) -> None:
    run = _bounded(_staged(root, project), FakeLauncher(_guest_ok))["run"]
    assert run.status == "completed" and run.problem == "" and run.guest is not None


def test_an_interrupt_inside_launch_guest_leaves_the_client_unknown(root, project) -> None:
    # counter-check (WSB14-3): 3722f5a reported client_ended=None, cleanup_complete=True.
    created: list = []

    class LeakyLaunch(FakeLauncher):
        def launch_guest(self, handle):
            created.append(FakeGuestProcess())  # the process exists ...
            raise KeyboardInterrupt  # ... but never reaches the supervisor

    seen: list = []
    box = _bounded(_staged(root, project), LeakyLaunch(), on_result=seen.append)
    assert isinstance(box.get("error"), KeyboardInterrupt)
    (run,) = seen
    assert run.client_state == "unknown" and run.client_ended is False
    assert run.cleanup_complete is False and run.status == "stop_failed"
    assert run.stopped and not wsb_pilot.settled(run)


def test_a_launcher_error_means_no_client_was_created(root, project) -> None:
    launcher = FakeLauncher(_guest_ok, launch_error=wsb.LauncherError("wsb exec failed: OSError"))
    run = _bounded(_staged(root, project), launcher)["run"]
    assert run.client_state == "not_created" and run.cleanup_complete is True
    assert run.status == "launch_error"


def test_recorder_controls_for_the_verified_stop_boundary(monkeypatch) -> None:
    # WSB14-5: synthetic event streams; the recorder must flag each of these.
    from test_wsb_nofollow import FsRecorder

    metadata = wsb.FILE_READ_ATTRIBUTES | wsb.SYNCHRONIZE
    reparse = 0x00200000

    def problems(*events) -> list[str]:
        fs = FsRecorder(monkeypatch)
        for kind, facts in events:
            fs.event(kind, **facts)
        return fs.access_problems(output=Path("C:/out"))

    native = {"name": "result.json", "root": 4, "options": reparse, "handle": 8}
    read = ("native", {**native, "access": wsb.GENERIC_READ})
    assert problems(("STOP", {}), read, ("VERIFIED", {}))  # between attempt and verification
    assert problems(("STOP", {}), ("read", {"handle": 8, "name": "result.json"}), ("VERIFIED", {}))
    assert problems(read, ("STOP", {}), ("VERIFIED", {}))  # begun before the stop
    out = os.path.normcase(str(Path("C:/out/result.json")))
    following = ("create", {"path": out, "access": metadata, "flags": 0})
    assert problems(("VERIFIED", {}), following)  # following CreateFileW, at any time
    content = ("create", {"path": out, "access": wsb.GENERIC_READ, "flags": 0x00200000})
    assert problems(content, ("VERIFIED", {}))
    assert problems(("VERIFIED", {}), content) == []  # after the verified stop: allowed
    assert problems(("native", {**native, "access": metadata}), ("VERIFIED", {})) == []


def test_the_prepared_oplock_probe_is_opt_in_and_judged_safely() -> None:
    compile(wsb_pilot.OPLOCK_PROBE, "oplock-probe", "exec")
    assert "oplock-probe" in wsb_pilot.CASES and "oplock-probe" not in wsb_pilot.DEFAULT_CASES
    for forbidden in ("192.168.", "Users", "Z:", "DevShare"):
        assert forbidden not in wsb_pilot.OPLOCK_PROBE

    def outcome(**kw):
        return wsb_pilot.oplock_probe_outcome(wsb.SandboxRun("r", **kw))

    safe = {"stopped": True, "cleanup_complete": True}
    assert outcome(status="io_stalled", io_stalled=True, **safe) == "oplock_probe_safe"
    passed = {"pytest": {"status": "passed"}}
    failed = {"pytest": {"status": "failed"}}  # e.g. no oplock granted (WSB16-1)
    assert outcome(status="completed", guest=passed, **safe) == "oplock_probe_safe"
    assert outcome(status="completed", guest=failed, **safe) == "oplock_probe_inconclusive"
    assert outcome(status="completed", **safe) == "oplock_probe_inconclusive"
    assert "assert state['granted']" in wsb_pilot.OPLOCK_PROBE
    assert outcome(status="io_stalled", stopped=True, cleanup_complete=False) == "io_stalled"
    assert outcome(status="host_timeout", **safe) == "host_timeout"


def test_an_interrupt_before_the_wait_still_marks_the_inspector(monkeypatch) -> None:
    # counter-check (WSB15-1): 0b4ced5 left a window between queueing and the try block.
    inspector = wsb.Inspector(5.0)
    gate = threading.Event()
    real_monotonic = time.monotonic
    calls = [0]

    def interrupting():
        calls[0] += 1
        if calls[0] == 1:  # the deadline computed right after the job was queued
            raise KeyboardInterrupt
        return real_monotonic()

    monkeypatch.setattr(wsb.time, "monotonic", interrupting)
    with pytest.raises(KeyboardInterrupt):
        inspector.call(lambda: gate.wait(60))
    monkeypatch.setattr(wsb.time, "monotonic", real_monotonic)
    assert inspector.stalled
    gate.set()
