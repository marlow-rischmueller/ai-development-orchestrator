# ruff: noqa: F811 - the fixtures imported from test_wsb_sandbox are used as parameters
"""Review WSB10: the host never follows a link, junction or other reparse point.

Every test records *every* file-system call the sandbox code can make (``os.stat``/``lstat``/
``open``/``scandir``/``listdir``/``readlink``, ``realpath``, ``exists``/``isdir``/``isfile``,
``open`` and the ``FindFirstFileExW``/``CreateFileW`` calls of ``wsb``) and then asserts that
nothing went *through* a forbidden link and nothing touched its target - not merely that a
check failed later. Only local temporary folders and junctions (no privilege needed) are
used; remote targets are simulated by the link target that ``readlink`` reports, so no share
is ever contacted. Tests marked "counter-check" fail on the code before WSB10 (``b84926a``).
"""

from __future__ import annotations

import builtins
import contextlib
import io
import json
import os
import sys
import threading
import time
from pathlib import Path

import pytest

from aido.sandbox import wsb, wsb_pilot
from aido.sandbox.wsb import WsbError, check_pilot_root, run_staged, stage_run
from test_wsb_sandbox import (  # noqa: F401 - fixtures env, root, project are used by name
    GOOD,
    SETTINGS,
    Clock,
    FakeLauncher,
    _free_letters,
    _junction,
    _result,
    env,
    project,
    read_guest_result,
    root,
)

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows Sandbox is Windows-only")

# "create" = CreateFileW without FILE_FLAG_OPEN_REPARSE_POINT (WSB11-5).
FOLLOWING = (
    "stat",
    "open",
    "scandir",
    "listdir",
    "realpath",
    "exists",
    "isdir",
    "isfile",
    "create",
)


def _norm(path: object) -> str:
    text = os.fspath(path)  # type: ignore[arg-type]
    if text.lower().startswith("\\\\?\\volume{"):
        return text.lower()
    if text.startswith("\\\\?\\"):
        text = text[4:]
    return os.path.normcase(os.path.abspath(text))


class FsRecorder:
    """All file-system calls as (api, normalised path, follows the final component)."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.calls: list[tuple[str, str, bool]] = []
        # NtCreateFile opens (WSB12-3): (name, root handle, follows, access, options)
        self.native: list[tuple[str, int, bool, int, int]] = []
        # WSB13-5: one ordered, time-stamped log of native opens (access mask, options, root,
        # resulting handle), ReadFile calls (with the name the handle was opened as) and
        # marks such as "STOP" - from every thread, in the order they happened.
        self.events: list[dict] = []
        self._handles: dict[int, str] = {}
        self._lock = threading.Lock()
        self.readlink_override: dict[str, str] = {}
        self._paused = False
        self._mp = monkeypatch

    def _add(self, api: str, path: object, follows: bool) -> None:
        if self._paused or path is None or isinstance(path, int):
            return
        with contextlib.suppress(TypeError, ValueError):
            self.calls.append((api, _norm(path), follows))

    @contextlib.contextmanager
    def paused(self):
        self._paused = True
        try:
            yield
        finally:
            self._paused = False

    def mark(self, label: str) -> None:
        self.calls.append((label, "", False))
        self.event(label)

    def event(self, kind: str, **facts) -> dict:
        with self._lock:
            record = {"seq": len(self.events), "t": time.perf_counter(), "kind": kind, **facts}
            self.events.append(record)
            return record

    def start(self) -> FsRecorder:
        mp, add = self._mp, self._add
        real = {
            "stat": os.stat,
            "lstat": os.lstat,
            "open": os.open,
            "scandir": os.scandir,
            "listdir": os.listdir,
            "readlink": os.readlink,
            "realpath": os.path.realpath,
            "exists": os.path.exists,
            "lexists": os.path.lexists,
            "isdir": os.path.isdir,
            "isfile": os.path.isfile,
            "bopen": builtins.open,
        }

        def stat_(path, *args, follow_symlinks=True, **kwargs):
            add("stat", path, follow_symlinks)
            return real["stat"](path, *args, follow_symlinks=follow_symlinks, **kwargs)

        def simple(name, follows):
            def call(path=None, *args, **kwargs):
                add(name, path, follows)
                if path is None:
                    return real[name](*args, **kwargs)
                return real[name](path, *args, **kwargs)

            return call

        def readlink_(path, *args, **kwargs):
            add("readlink", path, False)
            override = self.readlink_override.get(_norm(path))
            return override if override is not None else real["readlink"](path, *args, **kwargs)

        def open_(file, *args, **kwargs):
            add("open", file, True)
            return real["bopen"](file, *args, **kwargs)

        mp.setattr(os, "stat", stat_)
        mp.setattr(os, "lstat", simple("lstat", False))
        mp.setattr(os, "open", simple("open", True))
        mp.setattr(os, "scandir", simple("scandir", True))
        mp.setattr(os, "listdir", simple("listdir", True))
        mp.setattr(os, "readlink", readlink_)
        mp.setattr(os.path, "realpath", simple("realpath", True))
        mp.setattr(os.path, "exists", simple("exists", True))
        mp.setattr(os.path, "lexists", simple("lexists", False))
        mp.setattr(os.path, "isdir", simple("isdir", True))
        mp.setattr(os.path, "isfile", simple("isfile", True))
        mp.setattr(builtins, "open", open_)
        mp.setattr(io, "open", open_)
        real_k32 = getattr(wsb, "_k32", None)
        if real_k32 is not None:
            kernel = real_k32()

            class Proxy:
                def __getattr__(self, name):
                    return getattr(kernel, name)

                def FindFirstFileExW(self, path, *args):  # noqa: N802 - Windows API name
                    add("find", path, False)
                    return kernel.FindFirstFileExW(path, *args)

                def CreateFileW(self, path, access, share, sa, disposition, flags, template):  # noqa: N802
                    add("create", path, not flags & wsb.FILE_FLAG_OPEN_REPARSE_POINT)
                    record = None
                    if not self_._paused:
                        record = self_.event("create", path=_norm(path), access=access, flags=flags)
                    handle = kernel.CreateFileW(
                        path, access, share, sa, disposition, flags, template
                    )
                    if record is not None:
                        self_._handles[int(handle or 0)] = _norm(path)
                    return handle

                def ReadFile(self, handle, *args):  # noqa: N802 - Windows API name
                    if not self_._paused:
                        name = self_._handles.get(int(handle or 0), "?")
                        self_.event("read", handle=int(handle or 0), name=name)
                    return kernel.ReadFile(handle, *args)

            self_ = self
            proxy = Proxy()
            mp.setattr(wsb, "_k32", lambda: proxy)
        real_reconcile = wsb._reconcile

        def reconcile(*args, **kwargs):  # WSB14-5: the verified stop, as its own mark
            verified = real_reconcile(*args, **kwargs)
            if verified:
                self.mark("VERIFIED")
            return verified

        mp.setattr(wsb, "_reconcile", reconcile)
        real_nt = getattr(wsb, "_ntdll", None)
        if real_nt is not None:
            ntdll = real_nt()
            native = self.native

            class NtProxy:
                def __getattr__(self, name):
                    return getattr(ntdll, name)

                def NtCreateFile(self, box, access, attributes, *rest):  # noqa: N802
                    attrs = attributes._obj
                    text = attrs.ObjectName.contents
                    name = text.Buffer[: text.Length // 2] if text.Buffer else ""
                    options = rest[5]
                    follows = not options & 0x00200000  # FILE_OPEN_REPARSE_POINT
                    record = None
                    if not self_._paused:
                        native.append((name, attrs.RootDirectory or 0, follows, access, options))
                        # Logged when the call *begins* (WSB14-5): an open that starts before
                        # the verified stop counts as before it, however long it takes.
                        record = self_.event(
                            "native",
                            name=name,
                            root=attrs.RootDirectory or 0,
                            access=access,
                            options=options,
                            handle=0,
                        )
                    status = ntdll.NtCreateFile(box, access, attributes, *rest)
                    if record is not None:
                        record["handle"] = int(box._obj.value or 0)
                        self_._handles[record["handle"]] = name
                    return status

            nt_proxy = NtProxy()
            mp.setattr(wsb, "_ntdll", lambda: nt_proxy)
        return self

    def through(self, link: Path) -> list[tuple[str, str, bool]]:
        """Calls that went through ``link`` (a descendant) or followed it."""
        name = _norm(link)
        return [
            c
            for c in self.calls
            if c[1].startswith(name + "\\") or (c[1] == name and c[2] and c[0] in FOLLOWING)
        ]

    def inside(self, target: Path) -> list[tuple[str, str, bool]]:
        name = _norm(target)
        return [c for c in self.calls if c[1] == name or c[1].startswith(name + "\\")]

    def after(self, label: str) -> list[tuple[str, str, bool]]:
        labels = [i for i, c in enumerate(self.calls) if c[0] == label]
        return self.calls[labels[0] + 1 :] if labels else []

    def before(self, label: str) -> list[tuple[str, str, bool]]:
        labels = [i for i, c in enumerate(self.calls) if c[0] == label]
        return self.calls[: labels[0]] if labels else list(self.calls)

    def access_problems(self, stop: str = "VERIFIED", output: Path | None = None) -> list[str]:
        """WSB13-5/WSB14-5: what the host did to guest-writable entries, judged against the
        first *verified* stop (not a stop attempt; opens by the time they began). Before it:
        native opens only for metadata (FILE_READ_ATTRIBUTES | SYNCHRONIZE), relative to a
        held folder, never following, no ReadFile; CreateFileW on ``output`` or below only
        for listing/metadata. At any time: nothing that follows a link."""
        metadata = wsb.FILE_READ_ATTRIBUTES | wsb.SYNCHRONIZE
        listing = metadata | wsb.FILE_LIST_DIRECTORY
        out = _norm(output) if output is not None else None
        marks = [e["seq"] for e in self.events if e["kind"] == stop]
        cut = marks[0] if marks else len(self.events)
        problems = []
        for e in self.events:
            early = e["seq"] < cut
            if e["kind"] == "create":
                if not e["flags"] & wsb.FILE_FLAG_OPEN_REPARSE_POINT:
                    problems.append(f"CreateFileW follows links: {e['path']}")
                inside = out is not None and (
                    e["path"] == out or e["path"].startswith(out + chr(92))
                )
                if early and inside and e["access"] & ~listing:
                    problems.append(f"content open before the stop: {e['path']}")
            elif e["kind"] == "native":
                if e["root"] == 0 or not e["options"] & 0x00200000:
                    problems.append(f"native open not as itself: {e['name']}")
                if early and e["access"] & ~metadata:
                    problems.append(f"content access before the stop: {e['name']} {e['access']:#x}")
            elif e["kind"] == "read" and early:
                problems.append(f"ReadFile before the stop: {e['name']}")
        return problems


@pytest.fixture
def fs(monkeypatch: pytest.MonkeyPatch) -> FsRecorder:
    return FsRecorder(monkeypatch)


def _secret(tmp_path: Path) -> Path:
    """Stand-in for a prohibited location (a share, private data): a local folder whose
    every access is recorded."""
    target = tmp_path / "prohibited"
    (target / "child" / "deeper").mkdir(parents=True)
    (target / "result.json").write_text(json.dumps(GOOD), "utf-8")
    (target / "done").write_text("done", "utf-8")
    return target


def _run(staged, launcher, **kwargs):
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


def _staged(root: Path, project: Path, run_id: str = "r1"):
    return stage_run(
        root=root,
        tools_dir=root / "tools",
        run_id=run_id,
        project=project,
        pytest_args=["-q"],
        settings=SETTINGS,
    )


# --- WSB10-1: the chain is checked from the root down, before anything resolves it ---------


def test_check_chain_stops_at_a_junction_before_any_descendant(tmp_path, fs) -> None:
    # counter-check: the old bottom-up walk looked at ...\link\child\deeper first.
    target = _secret(tmp_path)
    (tmp_path / "a").mkdir()
    link = tmp_path / "a" / "link"
    _junction(link, target)
    fs.start()
    with pytest.raises(WsbError, match="link or junction"):
        wsb.check_chain(link / "child" / "deeper")
    assert fs.through(link) == [] and fs.inside(target) == []


def test_a_tools_junction_is_refused_before_it_is_resolved(root, project, tmp_path, fs) -> None:
    # counter-check: b84926a resolved the tools folder (realpath) before checking its chain.
    target = _secret(tmp_path)
    (root / "tools").rmdir()
    _junction(root / "tools", target)
    fs.start()
    with pytest.raises(WsbError, match="link or junction"):
        _staged(root, project)
    assert fs.through(root / "tools") == [] and fs.inside(target) == []
    assert not any(c[0] == "realpath" and c[1] == _norm(root / "tools") for c in fs.calls)


def test_a_tools_junction_swapped_in_after_staging_is_refused_unfollowed(
    root, project, tmp_path, fs
) -> None:
    staged = _staged(root, project)
    target = _secret(tmp_path)
    (root / "tools").rename(root / "tools-moved")
    _junction(root / "tools", target)
    launcher = FakeLauncher()
    fs.start()
    run = _run(staged, launcher)
    assert run.status == "refused" and "link or junction" in run.problem
    assert launcher.staged is None and launcher.stops == 0  # nothing was started
    assert fs.through(root / "tools") == [] and fs.inside(target) == []


def test_a_protected_folder_linked_to_a_share_is_never_resolved(tmp_path, env, fs) -> None:
    # counter-check: the old canonical() resolved protected folders with realpath.
    stand_in = _secret(tmp_path)
    link = tmp_path / "roaming-link"
    _junction(link, stand_in)
    pilot = tmp_path / "pilot"
    pilot.mkdir()
    env = {**env, "APPDATA": str(link)}
    fs.readlink_override[_norm(link)] = "\\\\?\\UNC\\fileserver.invalid\\share\\Roaming"
    fs.start()
    with pytest.raises(WsbError, match="network"):
        check_pilot_root(pilot, env=env)
    assert fs.through(link) == [] and fs.inside(stand_in) == []


@pytest.mark.parametrize(
    "reported",
    [
        "\\\\fileserver.invalid\\share",
        "//fileserver.invalid/share",
        "\\\\?\\UNC\\fileserver.invalid\\share",
        "\\\\.\\pipe\\x",
        "\\??\\UNC\\fileserver.invalid\\share",
        "C:relative",
        # WSB11-1: native NT names read like root-relative paths - never guessed
        "\\Device\\Mup\\fileserver.invalid\\share",
        "\\Device\\LanmanRedirector\\;Z:0\\fileserver.invalid\\share",
        "\\GLOBAL??\\UNC\\fileserver.invalid\\share",
        "\\root-relative",
        "/root-relative",
    ],
)
def test_no_network_device_or_unclear_link_target_is_followed(tmp_path, fs, reported) -> None:
    stand_in = _secret(tmp_path)
    link = tmp_path / "link"
    _junction(link, stand_in)
    fs.readlink_override[_norm(link)] = reported
    fs.start()
    with pytest.raises(WsbError):
        wsb.canonical(link / "child")
    assert fs.through(link) == [] and fs.inside(stand_in) == []


def test_a_link_to_a_non_local_drive_is_never_followed(tmp_path, fs, monkeypatch) -> None:
    (letter,) = _free_letters()
    stand_in = _secret(tmp_path)
    link = tmp_path / "link"
    _junction(link, stand_in)
    fs.readlink_override[_norm(link)] = letter + "\\share-like"
    monkeypatch.setattr(wsb, "drive_facts", lambda d: wsb.DriveFacts(4, (), None))
    fs.start()
    with pytest.raises(WsbError, match="network drive"):
        wsb.canonical(link / "child")
    assert fs.through(link) == [] and fs.inside(stand_in) == []
    assert not any(c[1].startswith(os.path.normcase(letter)) for c in fs.calls)


def test_an_unknown_reparse_point_is_never_followed(tmp_path, fs, monkeypatch) -> None:
    stand_in = _secret(tmp_path)
    link = tmp_path / "cloud"
    _junction(link, stand_in)
    real = wsb.entry_facts

    def facts(path):
        found = real(path)
        if _norm(path) == _norm(link):
            return wsb.EntryFacts(found.attributes, 0x9000001A)  # e.g. a cloud placeholder
        return found

    monkeypatch.setattr(wsb, "entry_facts", facts)
    fs.start()
    with pytest.raises(WsbError, match="another kind"):
        wsb.canonical(link / "child")
    assert fs.through(link) == [] and fs.inside(stand_in) == []


def test_local_links_of_protected_folders_are_still_resolved(tmp_path, env) -> None:
    # Positive control: vetting keeps local links working - a protected folder that is a
    # junction into the pilot root is still found by identity and refused.
    pilot = tmp_path / "pilot"
    (pilot / "inner").mkdir(parents=True)
    link = tmp_path / "roaming-link"
    _junction(link, pilot / "inner")
    with pytest.raises(WsbError, match="protected folder"):
        check_pilot_root(pilot, env={**env, "APPDATA": str(link)})
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    link.rmdir()
    _junction(link, elsewhere)
    assert check_pilot_root(pilot, env={**env, "APPDATA": str(link)}) == Path(
        os.path.abspath(pilot)
    )
    assert wsb.canonical(link / "x") == Path(os.path.realpath(elsewhere / "x"))


def test_a_volume_mount_point_target_is_vetted_on_its_volume(tmp_path, fs) -> None:
    target = tmp_path / "on-volume"
    (target / "x").mkdir(parents=True)
    link = tmp_path / "mount"
    _junction(link, target)
    volume = wsb.drive_facts(Path(os.path.abspath(target)).drive).volume
    assert volume
    rest = os.path.abspath(target)[3:]
    fs.readlink_override[_norm(link)] = volume + rest
    fs.start()
    assert wsb.canonical(link / "x") == Path(os.path.realpath(target / "x"))
    assert any(c[0] == "find" and c[1].startswith(volume.lower()) for c in fs.calls)


def test_the_audit_never_resolves_a_mapping_on_a_network_drive(root, project, fs, monkeypatch):
    # counter-check: the old audit resolved a drive-letter host path it did not expect.
    staged = _staged(root, project)
    (letter,) = _free_letters()
    real = wsb.drive_facts
    monkeypatch.setattr(
        wsb,
        "drive_facts",
        lambda d: wsb.DriveFacts(4, (), None) if d.upper() == letter else real(d),
        raising=False,
    )
    xml = staged.config_xml.replace(str(staged.input_dir), letter + "\\pilot\\runs\\r1\\in")
    fs.start()
    problems = wsb.audit_config(
        xml,
        allowed_root=staged.root,
        input_dir=staged.input_dir,
        tools_dir=staged.tools_dir,
        output_dir=staged.output_dir,
    )
    assert problems
    assert not any(c[1].startswith(os.path.normcase(letter)) for c in fs.calls)


# --- WSB10-2: guest-controlled output is listed, never followed -----------------------------


def test_a_completion_marker_that_is_a_junction_is_never_followed(
    root, project, tmp_path, fs
) -> None:
    target = _secret(tmp_path)

    def guest(out: Path) -> None:
        with fs.paused():
            _result(out, GOOD)
            _junction(out / "done", target)

    staged = _staged(root, project)
    fs.start()
    run = _run(staged, FakeLauncher(guest))
    assert run.status == "output_violation" and run.guest is None
    assert fs.through(staged.output_dir / "done") == [] and fs.inside(target) == []


def test_a_marker_swapped_for_a_junction_right_after_the_scan_is_never_followed(
    root, project, tmp_path, fs, monkeypatch
) -> None:
    # counter-check: b84926a called done.exists() after the scan (follows the new link).
    target = _secret(tmp_path)
    staged = _staged(root, project)
    done = staged.output_dir / "done"
    swapped: list[bool] = []

    def swap_after(real):
        def call(*args, **kwargs):
            state = real(*args, **kwargs)
            with fs.paused():
                if not swapped and done.is_file():
                    done.unlink()
                    _junction(done, target)  # the guest's move, right after the look
                    swapped.append(True)
            return state

        return call

    watch_class = getattr(wsb, "OutputWatch", None)
    if watch_class is not None:
        monkeypatch.setattr(watch_class, "usage", swap_after(watch_class.usage))
    monkeypatch.setattr(wsb, "output_usage", swap_after(wsb.output_usage))

    def guest(out: Path) -> None:
        with fs.paused():
            _result(out, GOOD)
            (out / "done").write_text("done", "utf-8")

    fs.start()
    run = _run(staged, FakeLauncher(guest))
    assert swapped
    assert fs.through(done) == [] and fs.inside(target) == []
    assert run.status == "output_violation" and run.guest is None  # nothing read


def test_output_entries_are_opened_for_metadata_only_while_the_guest_may_run(
    root, project, fs
) -> None:
    # counter-check: the old marker check stat()ed out\done during the run. Renamed (WSB13-5):
    # entries *are* opened while the guest runs - natively, as themselves, for metadata.
    class Marking(FakeLauncher):
        def stop(self, handle):
            fs.mark("STOP")
            super().stop(handle)

    def guest(out: Path) -> None:
        with fs.paused():
            _result(out, GOOD)
            (out / "done").write_text("done", "utf-8")

    staged = _staged(root, project)
    fs.start()
    run = _run(staged, Marking(guest))
    assert run.status == "completed" and run.guest is not None
    out = _norm(staged.output_dir)
    during = [c for c in fs.before("STOP") if c[1].startswith(out + "\\")]
    assert during == []  # no path below the output folder was used at all
    opened_out = [c for c in fs.before("STOP") if c[1] == out and c[0] == "create"]
    assert opened_out and all(not c[2] for c in opened_out)  # the folder handle, not following
    # Entries were opened only natively, relative to one held folder handle, as themselves,
    # for metadata only (WSB12-3).
    assert fs.native and len({root for _, root, _, _, _ in fs.native}) == 1
    assert all(root != 0 and not follows for _, root, follows, _, _ in fs.native)
    assert {name for name, *_ in fs.native} == {"result.json", "done"}
    # WSB13-5/WSB14-5: access masks and order against the *verified* stop - metadata only
    # before it, the one content open and read of result.json after it.
    assert fs.access_problems(output=staged.output_dir) == []
    stop = next(e["seq"] for e in fs.events if e["kind"] == "VERIFIED")
    assert stop > next(e["seq"] for e in fs.events if e["kind"] == "STOP")
    early = [e for e in fs.events if e["kind"] == "native" and e["seq"] < stop]
    assert early and all(e["access"] == wsb.FILE_READ_ATTRIBUTES | wsb.SYNCHRONIZE for e in early)
    late_read = [e for e in fs.events if e["kind"] == "read" and e["seq"] > stop]
    assert [e["name"] for e in late_read] and {e["name"] for e in late_read} == {"result.json"}
    content = [e for e in fs.events if e["kind"] == "native" and e["access"] & wsb.GENERIC_READ]
    assert content and all(e["seq"] > stop and e["name"] == "result.json" for e in content)


def test_the_recorder_sees_a_following_native_open(root, project, fs, monkeypatch) -> None:
    # Mutation control (WSB12-3): without FILE_OPEN_REPARSE_POINT the recorder must notice.
    monkeypatch.setattr(wsb, "_FILE_OPEN_REPARSE_POINT", 0)

    def guest(out: Path) -> None:
        with fs.paused():
            _result(out, GOOD)
            (out / "done").write_text("done", "utf-8")

    staged = _staged(root, project)
    fs.start()
    _run(staged, FakeLauncher(guest))
    assert any(follows for _, _, follows, _, _ in fs.native)


def test_an_output_folder_replaced_after_the_stop_is_never_read(
    root, project, tmp_path, fs
) -> None:
    # counter-check: the old reader opened out\result.json by path through the new junction.
    target = _secret(tmp_path)
    staged = _staged(root, project)
    out = staged.output_dir

    class Swapping(FakeLauncher):
        def stop(self, handle):
            super().stop(handle)
            with fs.paused():
                if not (out.parent / "out-moved").exists():
                    out.rename(out.parent / "out-moved")
                    _junction(out, target)
                    fs.mark("SWAPPED")

    def guest(o: Path) -> None:
        with fs.paused():
            _result(o, GOOD)
            (o / "done").write_text("done", "utf-8")

    fs.start()
    run = _run(staged, Swapping(guest))
    assert run.guest is None and run.status == "output_violation"
    name = _norm(out)
    later = fs.after("SWAPPED")
    assert [c for c in later if c[1].startswith(name + "\\") or (c[1] == name and c[2])] == []
    assert fs.inside(target) == []


def test_a_result_that_is_a_junction_is_refused_unfollowed(tmp_path, fs) -> None:
    target = _secret(tmp_path)
    out = tmp_path / "out"
    out.mkdir()
    _junction(out / "result.json", target)
    fs.start()
    data, problem = read_guest_result(out, "r1", 4096)  # a folder: NtCreateFile refuses it
    assert data is None and problem in (
        "result is not a regular file",
        "result not readable: OSError",
    )
    assert fs.through(out / "result.json") == [] and fs.inside(target) == []


@pytest.mark.parametrize("kind", ["stream", "hardlink", "reserved", "trailing-dot"])
def test_hidden_output_after_the_stop_is_a_violation(root, project, kind) -> None:
    # counter-check: before WSB10 streams, hard links and odd names went unnoticed.
    def guest(out: Path) -> None:
        _result(out, GOOD)
        if kind == "stream":
            with open(str(out / "result.json") + ":hidden", "wb") as handle:
                handle.write(b"x" * 1000)
        elif kind == "hardlink":
            os.link(out / "result.json", out / "copy.json")
        elif kind == "reserved":
            with open("\\\\?\\" + str(out / "CON"), "w") as handle:
                handle.write("x")
        else:
            with open("\\\\?\\" + str(out / "x."), "w") as handle:
                handle.write("x")
        (out / "done").write_text("done", "utf-8")

    staged = _staged(root, project)
    try:
        run = _run(staged, FakeLauncher(guest))
    finally:  # names ordinary deletion cannot remove are removed through \\?\
        for odd in ("CON", "x."):
            with contextlib.suppress(FileNotFoundError):
                os.unlink("\\\\?\\" + str(staged.output_dir / odd))
    assert run.status == "output_violation" and run.guest is None, run.problem
    assert run.stopped


def test_the_final_audit_enforces_the_byte_limit(root, project) -> None:
    staged = _staged(root, project)
    out = staged.output_dir
    _result(out, GOOD)
    (out / "done").write_text("done", "utf-8")
    with wsb.OutputWatch.open(out) as watch:
        clean = watch.final_audit(max_files=20, max_bytes=10_000)
        assert clean.violation == "" and clean.done and clean.bytes > 0
        too_small = watch.final_audit(max_files=20, max_bytes=10)
        assert too_small.violation.endswith("bytes")


@pytest.mark.parametrize("where", ["file", "folder"])
def test_alternate_streams_are_seen_while_the_guest_runs(root, project, where) -> None:
    # WSB11-3 counter-check: without a marker the run used to end as host_timeout, 0 bytes.
    def guest(out: Path) -> None:
        (out / "payload.bin").write_bytes(b"p")
        target = str(out / "payload.bin") if where == "file" else str(out)
        with open(target + ":hidden", "wb") as handle:
            handle.write(b"x" * (SETTINGS.output_limit_bytes + 1))

    run = _run(_staged(root, project), FakeLauncher(guest))
    assert run.status == "output_violation" and run.problem == "alternate data stream in the output"
    assert run.guest is None and run.stopped


def test_watched_bytes_count_every_stream_of_a_file(tmp_path) -> None:
    out = tmp_path / "out"
    out.mkdir()
    (out / "a.bin").write_bytes(b"a" * 100)
    with wsb.OutputWatch.open(out) as watch:
        assert watch.usage(max_files=20).bytes == 100
        with watch.entry("a.bin", wsb.FILE_READ_ATTRIBUTES) as handle:
            assert handle is not None
            assert watch._streams(handle, directory=False) == (100, False)
        with watch.entry("missing", wsb.FILE_READ_ATTRIBUTES) as handle:
            assert handle is None
        with pytest.raises(OSError), watch.entry("..\\escape", wsb.FILE_READ_ATTRIBUTES):
            pass


SUPPLEMENTARY = "\U0001f600"  # one Python character, two UTF-16 code units


@pytest.mark.parametrize("kind", ["oversize", "stream"])
def test_names_with_supplementary_characters_are_still_measured(root, project, kind) -> None:
    # WSB12-1 counter-check: len(name) * 2 opened a shorter name; the file "vanished" and
    # its bytes were dropped, so an oversize output ran into host_timeout.
    def guest(out: Path) -> None:
        name = out / f"{SUPPLEMENTARY}.bin"
        if kind == "oversize":
            name.write_bytes(b"x" * (SETTINGS.output_limit_bytes + 1))
        else:
            name.write_bytes(b"p")
            with open(str(name) + ":hidden", "wb") as handle:
                handle.write(b"x")

    run = _run(_staged(root, project), FakeLauncher(guest))
    expected = (
        f"{SETTINGS.output_limit_bytes + 1} bytes"
        if kind == "oversize"
        else "alternate data stream in the output"
    )
    assert (run.status, run.problem) == ("output_violation", expected)


def test_supplementary_names_are_opened_exactly(tmp_path) -> None:
    out = tmp_path / "out"
    out.mkdir()
    (out / f"{SUPPLEMENTARY}.bin").write_bytes(b"a" * 7)
    (out / f"{SUPPLEMENTARY}.bi").write_bytes(b"b")  # the old, too short name
    with wsb.OutputWatch.open(out) as watch:
        with watch.entry(f"{SUPPLEMENTARY}.bin", wsb.FILE_READ_ATTRIBUTES) as handle:
            assert watch._streams(handle, directory=False) == (7, False)
        assert watch.usage(max_files=20).bytes == 8


def test_an_unpaired_surrogate_name_is_a_violation(tmp_path) -> None:
    out = tmp_path / "out"
    out.mkdir()
    try:
        with open("\\\\?\\" + str(out / "x\ud800y"), "w") as handle:
            handle.write("x")
    except (OSError, UnicodeError):
        pytest.skip("this file system API refuses unpaired surrogates")
    with wsb.OutputWatch.open(out) as watch:
        assert watch.usage(max_files=20).violation == "unusual file name in the output"


def test_entry_handles_are_closed_on_an_interrupt(tmp_path, monkeypatch) -> None:
    # WSB12-2: the handle written into the caller's box is closed on every path.
    out = tmp_path / "out"
    out.mkdir()
    (out / "a.bin").write_bytes(b"a")
    closed: list[int] = []
    real_close = wsb._close_handle
    monkeypatch.setattr(wsb, "_close_handle", lambda h: (closed.append(h), real_close(h)))
    with wsb.OutputWatch.open(out) as watch:
        with pytest.raises(KeyboardInterrupt), watch.entry("a.bin", wsb.FILE_READ_ATTRIBUTES):
            raise KeyboardInterrupt
        assert len(closed) == 1
        real_info = wsb._attribute_tag

        def interrupted(handle):
            if handle == watch._handle:  # the folder itself: answered normally
                return real_info(handle)
            raise KeyboardInterrupt  # while an entry handle is open

        monkeypatch.setattr(wsb, "_attribute_tag", interrupted)
        with pytest.raises(KeyboardInterrupt):
            watch.usage(max_files=20)
        monkeypatch.setattr(wsb, "_attribute_tag", real_info)
        assert len(closed) == 2  # the entry opened by usage() was closed too


@pytest.mark.parametrize("failure", ["attributes", "fstat"])
def test_fd_conversion_cleans_up_on_failure(tmp_path, monkeypatch, failure) -> None:
    path = tmp_path / "f.bin"
    path.write_bytes(b"f")
    handle = wsb._open_nofollow(path, wsb.GENERIC_READ, directory=True)
    closed_handles: list[int] = []
    closed_fds: list[int] = []
    real_close, real_os_close = wsb._close_handle, os.close
    monkeypatch.setattr(wsb, "_close_handle", lambda h: (closed_handles.append(h), real_close(h)))
    monkeypatch.setattr(os, "close", lambda fd: (closed_fds.append(fd), real_os_close(fd)))
    if failure == "attributes":
        monkeypatch.setattr(
            wsb, "_attribute_tag", lambda h: (_ for _ in ()).throw(KeyboardInterrupt)
        )
    else:
        real_fstat = os.fstat
        monkeypatch.setattr(
            os,
            "fstat",
            lambda fd: (_ for _ in ()).throw(OSError("fstat")) if fd > 2 else real_fstat(fd),
        )
    with pytest.raises((KeyboardInterrupt, OSError)):
        wsb._fd_of_regular(handle, path)
    if failure == "attributes":
        assert closed_handles == [handle] and closed_fds == []
    else:
        assert closed_handles == [] and len(closed_fds) == 1


def test_entries_are_opened_relative_to_the_held_folder(tmp_path, fs) -> None:
    # A path swap of the folder after the listing cannot redirect the per-entry opens.
    target = _secret(tmp_path)
    out = tmp_path / "out"
    out.mkdir()
    (out / "result.json").write_text(json.dumps(GOOD), "utf-8")
    (out / "done").write_text("done", "utf-8")
    with wsb.OutputWatch.open(out) as watch:
        out.rename(tmp_path / "moved")
        _junction(out, target)
        fs.start()
        state = watch.usage(max_files=20)
        assert state.violation == "" and state.done  # the held object, not the junction
        assert watch.final_audit(max_files=20, max_bytes=10_000).violation == (
            "output folder was replaced"
        )
    assert fs.inside(target) == [] and fs.through(out) == []


@pytest.mark.parametrize("second", ["violation", "done", "clean"])
def test_the_look_after_a_failed_client_is_judged_at_once(
    root, project, monkeypatch, second
) -> None:
    # WSB11-2 counter-check: a clean/violating alternation looped past the deadline.
    looks: list[int] = []
    real = wsb.OutputWatch.usage

    def usage(self, *, max_files, strict=False):
        looks.append(1)
        state = real(self, max_files=max_files, strict=strict)
        if len(looks) == 3:  # the look right after the failed client (1: pre-start, 2: loop)
            if second == "violation":
                return wsb.OutputState(0, 1, "link or junction in the output")
            if second == "done":
                return wsb.OutputState(state.bytes, state.files, "", True)
        return state

    monkeypatch.setattr(wsb.OutputWatch, "usage", usage)
    run = _run(_staged(root, project), FakeLauncher(exec_code=1))
    expected = {
        "violation": ("output_violation", "link or junction in the output"),
        "done": ("output_violation", "completion marker gone after the stop"),
        "clean": ("launch_error", "wsb exec failed (1)"),
    }[second]
    assert (run.status, run.problem) == expected
    assert len(looks) <= 4  # pre-start, loop, after the failed client, final audit


def test_a_result_symlink_to_a_regular_file_is_never_opened_through(tmp_path, fs) -> None:
    # WSB11-5: a regular-file target, so refusing "because it is a folder" cannot pass.
    target = tmp_path / "elsewhere.json"
    target.write_text(json.dumps(GOOD), "utf-8")
    out = tmp_path / "out"
    out.mkdir()
    try:
        os.symlink(target, out / "result.json")
    except OSError:
        pytest.skip("creating symbolic links is not permitted here")
    fs.start()
    assert read_guest_result(out, "r1", 4096) == (None, "result is not a regular file")
    with wsb.OutputWatch.open(out) as watch:
        # WSB14-4: without a passing audit nothing is read; the audit itself refuses the link.
        assert watch.read_result("r1", 4096)[0] is None
        assert watch.final_audit(max_files=20, max_bytes=1 << 20).violation
        assert watch.read_result("r1", 4096)[0] is None
        watch._audited = True  # test only: the reader's own refusal, without the audit gate
        assert watch.read_result("r1", 4096) == (None, "result is not a regular file")
    assert fs.through(out / "result.json") == [] and fs.inside(target) == []


def test_build_tools_refuses_a_linked_manifest_before_copying(tmp_path, env, monkeypatch, fs):
    pilot = tmp_path / "pilot"
    pilot.mkdir()
    target = _secret(tmp_path)
    _junction(pilot / "tools-manifest.json", target)
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setattr(wsb_pilot, "REPO", tmp_path / "repository-stand-in")
    fs.start()
    with pytest.raises(WsbError, match="link or junction"):
        wsb_pilot.build_tools(pilot)
    assert not (pilot / "tools").exists()
    assert fs.inside(target) == []


def _cancel_script():
    import importlib.util

    path = (
        Path(__file__).resolve().parents[1]
        / "docs/evidence/wsb-pilot-20261030/wsb9-live-plan/wsb_cancel_live.py"
    )
    spec = importlib.util.spec_from_file_location("wsb_cancel_live_under_test", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("linked", ["tools-manifest.json", "reports"])
def test_the_cancel_script_never_reads_or_writes_through_a_link(
    tmp_path, env, monkeypatch, fs, linked
) -> None:
    # WSB11-4 counter-check: the prepared live script read the manifest/wrote reports by path.
    pilot = tmp_path / "pilot"
    (pilot / "tools").mkdir(parents=True)
    target = _secret(tmp_path)
    if linked == "reports":
        (pilot / "tools-manifest.json").write_text(json.dumps({"digest": "differs"}), "utf-8")
    _junction(pilot / linked, target)
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    script = _cancel_script()
    monkeypatch.setattr(script.wsb_pilot, "REPO", tmp_path / "repository-stand-in")
    fs.start()
    with pytest.raises(WsbError, match="link or junction"):
        script.main(root=pilot, launcher=FakeLauncher())
    assert fs.inside(target) == [] and fs.through(pilot / linked) == []


def test_a_stop_failure_never_audits_or_reads_the_output(root, project, fs) -> None:
    class Sticky(FakeLauncher):
        def __init__(self, guest):
            super().__init__(guest, sticky=True)

        def stop(self, handle):
            fs.mark("STOP")
            super().stop(handle)

    def guest(out: Path) -> None:
        with fs.paused():
            _result(out, GOOD)
            (out / "done").write_text("done", "utf-8")

    staged = _staged(root, project)
    fs.start()
    run = _run(staged, Sticky(guest))
    assert run.status == "stop_failed" and run.guest is None and not run.stopped
    out = _norm(staged.output_dir)
    assert [c for c in fs.after("STOP") if c[1].startswith(out)] == []


def test_the_output_watch_lists_without_opening_entries(tmp_path, fs) -> None:
    target = _secret(tmp_path)
    out = tmp_path / "out"
    out.mkdir()
    (out / "a.txt").write_text("a", "utf-8")
    (out / "done").write_text("done", "utf-8")
    with wsb.OutputWatch.open(out) as watch:
        fs.start()
        state = watch.usage(max_files=20)
        assert state.violation == "" and state.done and state.files == 2
        with fs.paused():
            _junction(out / "j", target)
        state = watch.usage(max_files=20)
        assert state.violation == "link or junction in the output" and not state.done
    assert [c for c in fs.calls if c[1].startswith(_norm(out))] == []
    assert fs.inside(target) == []


# --- WSB10-3: stop accounting in every reconciliation branch -------------------------------


class _ListsFail(FakeLauncher):
    """After our start every ``wsb list`` fails; ``stop`` fails per ``stop_fails``."""

    def __init__(self, stop_fails):
        super().__init__(sticky=True)
        self.stop_fails = stop_fails
        self.calls = 0

    def ids(self):
        if self.staged is not None:
            raise wsb.LauncherError("wsb list failed (1)")
        return super().ids()

    def stop(self, handle):
        self.calls += 1
        if self.stop_fails(self.calls):
            raise wsb.LauncherError("wsb stop failed (1)")
        super().stop(handle)


@pytest.mark.parametrize(
    ("stop_fails", "ok_ids"),
    [(lambda n: True, []), (lambda n: False, ["fake"]), (lambda n: n % 2 == 0, ["fake"])],
    ids=["all-stops-fail", "all-stops-return", "alternating"],
)
def test_failed_lists_count_every_stop_exactly(root, project, stop_fails, ok_ids) -> None:
    # counter-check: b84926a suppressed these errors (stop_errors stayed 0).
    launcher = _ListsFail(stop_fails)
    run = _run(_staged(root, project), launcher)
    assert run.status == "stop_failed" and not run.stopped and run.guest is None
    calls = sum(c["stop_calls"] for c in run.stop_checks)
    errors = sum(c["stop_errors"] for c in run.stop_checks)
    failed = sum(1 for n in range(1, launcher.calls + 1) if stop_fails(n))
    assert calls == launcher.calls > 0 and errors == failed
    assert run.events.count("stop error LauncherError") == failed
    assert run.stop_checks[-1]["stopped_ids"] == ok_ids
    assert all(not c["verified"] for c in run.stop_checks)


def test_a_non_zero_wsb_stop_is_an_error_not_a_success(monkeypatch) -> None:
    import subprocess as sp

    launcher = wsb.WindowsSandboxLauncher()
    monkeypatch.setattr(type(launcher), "wsb", property(lambda self: Path("C:/fake/wsb.exe")))
    monkeypatch.setattr(launcher, "_run", lambda argv, timeout: sp.CompletedProcess(argv, 1))
    with pytest.raises(wsb.LauncherError, match="stop failed"):
        launcher.stop("22222222-2222-2222-2222-222222222222")
    monkeypatch.setattr(launcher, "_run", lambda argv, timeout: sp.CompletedProcess(argv, 0))
    launcher.stop("22222222-2222-2222-2222-222222222222")


def test_stop_calls_that_return_are_never_a_verified_stop(root, project) -> None:
    class NeverGone(FakeLauncher):
        def __init__(self):
            super().__init__(sticky=True)

    run = _run(_staged(root, project), NeverGone())
    check = run.stop_checks[-1]
    assert check["stopped_ids"] == ["fake"] and check["stop_errors"] == 0
    assert not check["verified"] and not run.stopped and run.status == "stop_failed"


# --- pilot driver --------------------------------------------------------------------------


def _old_digest(folder: Path) -> str:
    import hashlib

    digest = hashlib.sha256()
    for path in sorted(p for p in folder.rglob("*") if p.is_file()):
        digest.update(str(path.relative_to(folder)).encode())
        digest.update(hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()


def test_tree_digest_is_unchanged_for_plain_trees(tmp_path) -> None:
    tree = tmp_path / "tree"
    (tree / "b" / "c").mkdir(parents=True)
    (tree / "a.txt").write_text("a", "utf-8")
    (tree / "B" / "c" / "Z.py").write_bytes(b"z" * 3000)
    (tree / "b" / "y.py").write_bytes(b"")
    assert wsb_pilot.tree_digest(tree) == _old_digest(tree)


def test_tree_digest_refuses_links_without_following(tmp_path, fs) -> None:
    # counter-check: rglob/is_file/read_bytes followed the junction.
    target = _secret(tmp_path)
    tree = tmp_path / "tree"
    tree.mkdir()
    (tree / "a.txt").write_text("a", "utf-8")
    _junction(tree / "j", target)
    fs.start()
    with pytest.raises(WsbError, match="link or junction"):
        wsb_pilot.tree_digest(tree)
    assert fs.through(tree / "j") == [] and fs.inside(target) == []


def test_mapped_folders_are_not_digested_before_a_verified_stop(root, project, monkeypatch):
    # counter-check: run_case digested input and tools although the stop was not verified.
    monkeypatch.setattr(wsb_pilot, "REPO", root.parent / "repository-stand-in")
    (root / "tools" / "t.txt").write_text("t", "utf-8")
    digests: list[str] = []
    real_digest = wsb_pilot.tree_digest

    def counting(folder):
        digests.append(str(folder))
        return real_digest(folder)

    clock = Clock()
    real_run = wsb_pilot.run_staged
    monkeypatch.setattr(wsb_pilot, "tree_digest", counting)
    monkeypatch.setattr(
        wsb_pilot,
        "run_staged",
        lambda staged, **kw: real_run(
            staged, clock=clock, sleep=clock.sleep, free_mb=lambda: 8000, **kw
        ),
    )
    result = wsb_pilot.run_case(
        "fail",
        root,
        "20261102-000000",
        settings=SETTINGS,
        launcher=FakeLauncher(sticky=True),
        probes=None,
        tools_digest="x",
        log=lambda _: None,
    )
    assert result["run"]["status"] == "stop_failed" and not result["as_expected"]
    assert result["input_unchanged"] is None and result["tools_unchanged"] is None
    assert len(digests) == 2  # input and source before the start; nothing after


def test_the_link_probe_case_is_synthetic_opt_in_and_judged_safely() -> None:
    compile(wsb_pilot.LINK_PROBE, "link-probe", "exec")
    assert "link-probe" in wsb_pilot.CASES and "link-probe" not in wsb_pilot.DEFAULT_CASES
    assert "C:\\\\aido\\\\in" in wsb_pilot.LINK_PROBE or "C:\\aido\\in" in wsb_pilot.LINK_PROBE
    for forbidden in ("192.168.", "\\\\\\\\", "Users", "Z:", "DevShare"):
        assert forbidden not in wsb_pilot.LINK_PROBE
    run = wsb.SandboxRun

    def outcome(**kw):
        kw.setdefault("cleanup_complete", kw.get("stopped"))
        return wsb_pilot.link_probe_outcome(run("r", **kw))

    assert (
        outcome(status="output_violation", problem="link or junction in the output", stopped=True)
        == "link_probe_safe"
    )
    assert (
        outcome(status="output_violation", problem="link or junction in the output", stopped=False)
        == "output_violation"
    )
    passed = {"pytest": {"status": "passed"}}
    assert outcome(status="completed", guest=passed, stopped=True) == "link_probe_safe"
    failed = {"pytest": {"status": "failed"}}
    assert outcome(status="completed", guest=failed, stopped=True) == "completed:failed"
    assert outcome(status="stop_failed", stopped=False) == "stop_failed"
    # WSB13-3/2: a VM stop alone is not enough - the client and the inspection must be settled.
    refused = {"status": "output_violation", "problem": "link or junction in the output"}
    assert outcome(**refused, stopped=True, cleanup_complete=False) == "output_violation"
    assert outcome(**refused, stopped=True, io_stalled=True) == "output_violation"


def test_the_host_baseline_never_follows_a_link_to_a_share(tmp_path, fs) -> None:
    stand_in = _secret(tmp_path)
    link = tmp_path / "docs-link"
    _junction(link, stand_in)
    fs.readlink_override[_norm(link)] = "\\\\?\\UNC\\fileserver.invalid\\share"
    spec = {
        "token": "t",
        "host_canaries": [],
        "host_paths": [str(tmp_path), str(link / "child")],
        "tcp_targets": {},
        "dns_names": [],
    }
    fs.start()
    out = wsb_pilot.host_baseline(spec)
    assert out == {"host_path_exists_0": "allowed", "host_path_exists_1": "skipped_unverifiable"}
    assert fs.through(link) == [] and fs.inside(stand_in) == []


def test_the_check_command_never_touches_a_share_root(fs) -> None:
    fs.start()
    ready = wsb_pilot._tools_ready(Path("\\\\fileserver.invalid\\share\\pilot"))
    assert isinstance(ready, str) and ready.startswith("refused")
    assert not any("fileserver" in c[1] for c in fs.calls)


def test_an_existing_runs_junction_is_refused_before_mkdir_looks_at_it(
    root, project, tmp_path, fs
) -> None:
    target = _secret(tmp_path)
    _junction(root / "runs", target)
    fs.start()
    with pytest.raises(WsbError, match="link or junction"):
        _staged(root, project)
    assert fs.through(root / "runs") == [] and fs.inside(target) == []


def test_host_canaries_are_never_created_through_a_junction(root, tmp_path, fs) -> None:
    target = _secret(tmp_path)
    _junction(root / "host-canary", target)
    fs.start()
    with pytest.raises(WsbError, match="link or junction"), wsb_pilot.canaries(root, "t" * 32):
        pass
    assert fs.through(root / "host-canary") == [] and fs.inside(target) == []
