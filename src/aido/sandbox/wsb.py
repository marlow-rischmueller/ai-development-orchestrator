"""Windows Sandbox as a disposable test backend (pilot, 30.10.2026).

One run = one fresh Windows Sandbox VM. The host stages a *copy* of the test project and a
small guest runner into a per-run input folder, maps it read-only together with a
read-only offline Python/pytest folder, and maps one empty per-run output folder writable.
The guest copies the project to its own disk, runs pytest with a timeout, writes a bounded
``result.json`` and shuts down. The host waits with its own hard timeout, watches the size of
the output folder, always stops the VM and reads only ``result.json`` - as untrusted data.

Hard rules enforced here (see docs/WINDOWS_SANDBOX_PILOT.md):

- networking, vGPU, clipboard, audio/video input and printer redirection disabled,
  protected client enabled, memory fixed (default 4 GB);
- only folders strictly inside the dedicated pilot root are mapped; the root must be a
  local path outside the repository, AIDO's config/data directories, private profile
  folders and network drives; no reparse points anywhere in mapped trees;
- never start while another Windows Sandbox is running (only one can run, and a sandbox we
  did not start is never stopped);
- the original project/benchmark data is never mapped, only a copy.

Not wired into AIDO's runtime test selection yet; ``aido.sandbox.wsb_pilot`` drives it.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import stat
import subprocess
import time
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path, PureWindowsPath
from typing import Any, Protocol
from xml.sax.saxutils import escape

GUEST_IN = r"C:\aido\in"
GUEST_TOOLS = r"C:\aido\tools"
GUEST_OUT = r"C:\aido\out"
GUEST_RUNNER = "wsb_guest.py"
RESULT_FILE = "result.json"
DONE_FILE = "done"
RUN_ID = re.compile(r"^[a-z0-9][a-z0-9-]{1,62}$")
GUID = re.compile(r"[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}")
STATUSES = frozenset({"passed", "failed", "timeout", "error"})
PYTEST_ARGS = re.compile(r"^[A-Za-z0-9_.:=/\\-]{1,200}$")
SANDBOX_PROCESSES = (
    "WindowsSandbox.exe",
    "WindowsSandboxClient.exe",
    "WindowsSandboxRemoteSession.exe",
    "WindowsSandboxServer.exe",
)


class WsbError(RuntimeError):
    """Configuration or staging refused; nothing was started."""


@dataclass(frozen=True)
class WsbSettings:
    memory_mb: int = 4096
    start_timeout: float = 240.0  # until the guest has written its result, beyond the test
    test_timeout: float = 300.0  # pytest inside the guest
    stop_timeout: float = 90.0
    poll_interval: float = 2.0
    output_limit_bytes: int = 16 * 1024 * 1024
    output_file_limit: int = 200
    result_limit_bytes: int = 256 * 1024
    stage_limit_bytes: int = 64 * 1024 * 1024
    stage_file_limit: int = 5000

    def __post_init__(self) -> None:
        if not 2048 <= self.memory_mb <= 8192:
            raise WsbError("memory_mb must be between 2048 and 8192")


# --- paths ---------------------------------------------------------------------------------


def _is_reparse(path: Path) -> bool:
    info = os.lstat(path)
    attributes = getattr(info, "st_file_attributes", 0)
    return stat.S_ISLNK(info.st_mode) or bool(attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def _inside(child: Path, parent: Path) -> bool:
    return child == parent or parent in child.parents


def private_roots(env: os._Environ[str] | dict[str, str] | None = None) -> list[Path]:
    """Folders that must neither contain nor be inside a mapped folder."""
    env = os.environ if env is None else env
    home = Path(env.get("USERPROFILE") or Path.home())
    roaming = Path(env.get("APPDATA") or home / "AppData" / "Roaming")
    local = Path(env.get("LOCALAPPDATA") or home / "AppData" / "Local")
    names = ("Desktop", "Documents", "Downloads", "Pictures", "Music", "Videos", "OneDrive")
    hidden = (".ssh", ".codex", ".claude", ".config", ".aws", ".azure", ".docker", ".git")
    roots = [home / n for n in names + hidden] + [roaming, local / "AIDO"]
    return [Path(os.path.abspath(r)) for r in roots]


def check_pilot_root(
    root: Path,
    *,
    forbidden: Iterable[Path] = (),
    env: dict[str, str] | None = None,
) -> Path:
    """The pilot root must be local, absolute and apart from repository and user data."""
    raw = str(root)
    if raw.startswith(("\\\\", "//")):
        raise WsbError("pilot root must not be a network (UNC) path")
    if not root.is_absolute():
        raise WsbError("pilot root must be absolute")
    resolved = Path(os.path.abspath(root))
    drive = PureWindowsPath(resolved).drive
    if not drive or resolved == Path(drive + "\\"):
        raise WsbError("pilot root must be a folder below a drive root")
    if os.name == "nt":
        import ctypes

        drive_type = ctypes.windll.kernel32.GetDriveTypeW(drive + "\\")
        if drive_type != 3:  # DRIVE_FIXED; network, removable and RAM disks are refused
            raise WsbError(f"pilot root must be on a local fixed drive, {drive} is not")
    home = Path(os.path.abspath((env or os.environ).get("USERPROFILE") or Path.home()))
    for other in [*private_roots(env), *(Path(os.path.abspath(f)) for f in forbidden)]:
        if _inside(resolved, other) or _inside(other, resolved):
            raise WsbError(f"pilot root overlaps a protected folder: {other}")
    if _inside(home, resolved):
        raise WsbError("pilot root must not contain the user profile")
    probe = resolved
    while True:
        if probe.exists() and _is_reparse(probe):
            raise WsbError(f"pilot root path contains a link or junction: {probe}")
        if probe.parent == probe:
            break
        probe = probe.parent
    return resolved


def copy_tree_safe(source: Path, target: Path, *, max_bytes: int, max_files: int) -> int:
    """Copy regular files and folders only; any link/junction/device aborts the copy."""
    if _is_reparse(source) or not source.is_dir():
        raise WsbError(f"source must be a plain folder: {source}")
    target.mkdir(parents=True, exist_ok=False)
    total = files = 0
    for current, dirs, names in os.walk(source, followlinks=False):
        base = Path(current)
        relative = base.relative_to(source)
        for name in [*dirs, *names]:
            if _is_reparse(base / name):
                raise WsbError(f"link or junction refused: {relative / name}")
        dirs[:] = [d for d in dirs if d not in ("__pycache__", ".pytest_cache")]
        for name in dirs:
            (target / relative / name).mkdir()
        for name in names:
            path = base / name
            info = os.lstat(path)
            if not stat.S_ISREG(info.st_mode):
                raise WsbError(f"not a regular file: {relative / name}")
            total += info.st_size
            files += 1
            if total > max_bytes or files > max_files:
                raise WsbError("project copy exceeds the staging limits")
            shutil.copyfile(path, target / relative / name, follow_symlinks=False)
    return files


# --- configuration -------------------------------------------------------------------------


def render_config(
    *, input_dir: Path, tools_dir: Path, output_dir: Path, settings: WsbSettings
) -> str:
    """The ``.wsb`` XML. Every sharing feature is off; three mapped folders, two read-only."""

    def folder(host: Path, guest: str, read_only: bool) -> str:
        return (
            "    <MappedFolder>\n"
            f"      <HostFolder>{escape(str(host))}</HostFolder>\n"
            f"      <SandboxFolder>{escape(guest)}</SandboxFolder>\n"
            f"      <ReadOnly>{'true' if read_only else 'false'}</ReadOnly>\n"
            "    </MappedFolder>\n"
        )

    command = f"{GUEST_TOOLS}\\python\\python.exe -I -X utf8 {GUEST_IN}\\{GUEST_RUNNER}"
    return (
        "<Configuration>\n"
        "  <VGpu>Disable</VGpu>\n"
        "  <Networking>Disable</Networking>\n"
        "  <AudioInput>Disable</AudioInput>\n"
        "  <VideoInput>Disable</VideoInput>\n"
        "  <ProtectedClient>Enable</ProtectedClient>\n"
        "  <PrinterRedirection>Disable</PrinterRedirection>\n"
        "  <ClipboardRedirection>Disable</ClipboardRedirection>\n"
        f"  <MemoryInMB>{int(settings.memory_mb)}</MemoryInMB>\n"
        "  <MappedFolders>\n"
        + folder(input_dir, GUEST_IN, True)
        + folder(tools_dir, GUEST_TOOLS, True)
        + folder(output_dir, GUEST_OUT, False)
        + "  </MappedFolders>\n"
        "  <LogonCommand>\n"
        f"    <Command>{escape(command)}</Command>\n"
        "  </LogonCommand>\n"
        "</Configuration>\n"
    )


REQUIRED_SETTINGS = {
    "VGpu": "Disable",
    "Networking": "Disable",
    "AudioInput": "Disable",
    "VideoInput": "Disable",
    "ProtectedClient": "Enable",
    "PrinterRedirection": "Disable",
    "ClipboardRedirection": "Disable",
}


def audit_config(xml_text: str, *, allowed_root: Path) -> list[str]:
    """Independent re-check of a rendered configuration; returns the problems found."""
    import xml.etree.ElementTree as ET  # noqa: N817 - own generated XML, no external input

    problems = []
    root = ET.fromstring(xml_text)  # noqa: S314 - our own rendered XML, not external
    for name, value in REQUIRED_SETTINGS.items():
        if (root.findtext(name) or "").strip() != value:
            problems.append(f"{name} is not {value}")
    writable = []
    for mapped in root.iter("MappedFolder"):
        host = Path(os.path.abspath(mapped.findtext("HostFolder") or ""))
        if not _inside(host, allowed_root) or host == allowed_root:
            problems.append(f"mapped folder outside the pilot root: {host}")
        if (mapped.findtext("ReadOnly") or "").strip().lower() != "true":
            writable.append(host)
    if len(writable) != 1:
        problems.append(f"expected exactly one writable mapping, found {len(writable)}")
    return problems


# --- staging -------------------------------------------------------------------------------


@dataclass(frozen=True)
class StagedRun:
    run_id: str
    run_dir: Path
    input_dir: Path
    output_dir: Path
    config_path: Path
    config_xml: str


def stage_run(
    *,
    root: Path,
    tools_dir: Path,
    run_id: str,
    project: Path,
    pytest_args: Sequence[str],
    settings: WsbSettings,
    probes: dict[str, Any] | None = None,
    forbidden: Iterable[Path] = (),
) -> StagedRun:
    """Fresh per-run folders below ``root/runs``; the project is copied, never mapped."""
    root = check_pilot_root(root, forbidden=forbidden)
    if not RUN_ID.match(run_id):
        raise WsbError("run id must be lowercase letters, digits and dashes")
    if not _inside(Path(os.path.abspath(tools_dir)), root) or _is_reparse(tools_dir):
        raise WsbError("tools folder must be a plain folder inside the pilot root")
    for arg in pytest_args:
        if not PYTEST_ARGS.match(arg):
            raise WsbError(f"pytest argument refused: {arg!r}")
    run_dir = root / "runs" / run_id
    if run_dir.exists():
        raise WsbError(f"run folder already exists: {run_dir}")
    input_dir, output_dir = run_dir / "in", run_dir / "out"
    run_dir.mkdir(parents=True)
    output_dir.mkdir()
    copy_tree_safe(
        project,
        input_dir / "project",
        max_bytes=settings.stage_limit_bytes,
        max_files=settings.stage_file_limit,
    )
    shutil.copyfile(Path(__file__).with_name(GUEST_RUNNER), input_dir / GUEST_RUNNER)
    job = {
        "run_id": run_id,
        "pytest_args": list(pytest_args),
        "timeout_seconds": settings.test_timeout,
        "probes": probes,
    }
    (input_dir / "job.json").write_text(json.dumps(job, indent=2), encoding="utf-8")
    xml_text = render_config(
        input_dir=input_dir, tools_dir=tools_dir, output_dir=output_dir, settings=settings
    )
    problems = audit_config(xml_text, allowed_root=root)
    if problems:
        raise WsbError("generated configuration failed its audit: " + "; ".join(problems))
    config_path = run_dir / "sandbox.wsb"
    config_path.write_text(xml_text, encoding="utf-8")
    return StagedRun(run_id, run_dir, input_dir, output_dir, config_path, xml_text)


# --- untrusted output ----------------------------------------------------------------------


def output_usage(output_dir: Path) -> tuple[int, int, bool]:
    """(bytes, files, link_found) of the writable folder, without following anything."""
    total = files = 0
    link = False
    stack = [output_dir]
    while stack:
        with os.scandir(stack.pop()) as entries:
            for entry in entries:
                files += 1
                if entry.is_symlink() or _is_reparse(Path(entry.path)):
                    link = True
                    continue
                if entry.is_dir(follow_symlinks=False):
                    stack.append(Path(entry.path))
                else:
                    total += entry.stat(follow_symlinks=False).st_size
    return total, files, link


def _bounded_str(value: Any, limit: int) -> bool:
    return isinstance(value, str) and len(value) <= limit


def read_guest_result(output_dir: Path, run_id: str, limit: int) -> tuple[dict | None, str]:
    """Read ``result.json`` as untrusted data. Returns (result, problem); problem is ''."""
    path = output_dir / RESULT_FILE
    try:
        before = os.lstat(path)
    except FileNotFoundError:
        return None, "no result file"
    if _is_reparse(path) or not stat.S_ISREG(before.st_mode):
        return None, "result is not a regular file"
    if before.st_size > limit:
        return None, "result file too large"
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_BINARY", 0))
    try:
        after = os.fstat(fd)
        if (after.st_ino, after.st_dev) != (before.st_ino, before.st_dev):
            return None, "result file changed while opening"
        raw = os.read(fd, limit + 1)
    finally:
        os.close(fd)
    if len(raw) > limit:
        return None, "result file too large"
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return None, "result is not valid JSON"
    if not isinstance(data, dict) or data.get("schema") != 1 or data.get("run_id") != run_id:
        return None, "result schema or run id mismatch"
    if "guest_error" in data:
        if not _bounded_str(data["guest_error"], 8000):
            return None, "guest error malformed"
        return {"guest_error": data["guest_error"], "pytest": None}, ""
    pytest_part = data.get("pytest")
    if (
        not isinstance(pytest_part, dict)
        or pytest_part.get("status") not in STATUSES
        or not (pytest_part.get("exit_code") is None or type(pytest_part["exit_code"]) is int)
        or type(pytest_part.get("timed_out")) is not bool
        or not isinstance(pytest_part.get("seconds"), int | float)
        or not _bounded_str(pytest_part.get("output_tail"), 8000)
    ):
        return None, "pytest result malformed"
    clean: dict[str, Any] = {
        "pytest": {
            k: pytest_part[k]
            for k in ("status", "exit_code", "timed_out", "seconds", "output_tail")
        },
        "stale_markers": [m for m in data.get("stale_markers", []) if _bounded_str(m, 260)][:10],
    }
    boundary = data.get("boundary")
    if boundary is not None:
        text = json.dumps(boundary)
        if not isinstance(boundary, dict) or len(text) > 64 * 1024:
            return None, "boundary report malformed"
        clean["boundary"] = boundary
    return clean, ""


# --- launching -----------------------------------------------------------------------------


class Launcher(Protocol):
    def available(self) -> bool: ...
    def any_running(self) -> bool: ...
    def start(self, staged: StagedRun) -> str: ...
    def running(self, handle: str) -> bool: ...
    def stop(self, handle: str) -> None: ...


def _system32() -> Path:
    return Path(os.environ.get("SYSTEMROOT", r"C:\Windows")) / "System32"


def _tasklist() -> str:
    done = subprocess.run(  # noqa: S603 - fixed system executable
        [str(_system32() / "tasklist.exe"), "/FO", "CSV", "/NH"],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    return done.stdout


class WindowsSandboxLauncher:
    """Uses ``wsb.exe`` (start/list/stop by id) when present, else ``WindowsSandbox.exe``.

    Without ``wsb.exe`` the started VM is identified as "the only running sandbox"; that is
    sound only because we refuse to start while any sandbox runs.
    """

    def __init__(self, system32: Path | None = None) -> None:
        self.system32 = system32 or _system32()

    @property
    def wsb(self) -> Path | None:
        candidates = [
            self.system32 / "wsb.exe",
            Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "WindowsApps" / "wsb.exe",
        ]
        return next((c for c in candidates if c.is_file()), None)

    @property
    def exe(self) -> Path:
        return self.system32 / "WindowsSandbox.exe"

    def available(self) -> bool:
        return self.wsb is not None or self.exe.is_file()

    def _wsb(self, *args: str, timeout: float = 120) -> subprocess.CompletedProcess[str]:
        if self.wsb is None:
            raise WsbError("wsb.exe is not available")
        return subprocess.run(  # noqa: S603 - fixed executable, argument list
            [str(self.wsb), *args], capture_output=True, text=True, timeout=timeout, check=False
        )

    def _ids(self) -> list[str]:
        if self.wsb is None:
            return []
        return GUID.findall(self._wsb("list").stdout)

    def any_running(self) -> bool:
        listing = _tasklist().lower()
        return bool(self._ids()) or any(f'"{p.lower()}"' in listing for p in SANDBOX_PROCESSES)

    def start(self, staged: StagedRun) -> str:
        if self.wsb is not None:
            done = self._wsb("start", "--config", staged.config_xml, timeout=300)
            ids = GUID.findall(done.stdout + done.stderr)
            if done.returncode != 0 or not ids:
                raise WsbError(f"wsb start failed ({done.returncode}): {done.stderr[-400:]}")
            return ids[0]
        subprocess.Popen([str(self.exe), str(staged.config_path)])  # noqa: S603 - fixed exe
        return "exe"

    def running(self, handle: str) -> bool:
        if handle != "exe":
            return handle.lower() in (i.lower() for i in self._ids())
        listing = _tasklist().lower()
        return any(f'"{p.lower()}"' in listing for p in SANDBOX_PROCESSES)

    def stop(self, handle: str) -> None:
        if handle != "exe":
            self._wsb("stop", "--id", handle)
            return
        for name in SANDBOX_PROCESSES:
            subprocess.run(  # noqa: S603 - fixed system executable
                [str(self.system32 / "taskkill.exe"), "/F", "/T", "/IM", name],
                capture_output=True,
                timeout=60,
                check=False,
            )


# --- one run -------------------------------------------------------------------------------


@dataclass
class SandboxRun:
    run_id: str
    status: str  # completed, host_timeout, output_limit, link_in_output, invalid_result,
    #             launch_error, busy, unavailable, cancelled
    guest: dict | None = None
    problem: str = ""
    seconds: float = 0.0
    output_bytes: int = 0
    output_files: int = 0
    stopped: bool = False
    host_min_free_mb: int | None = None
    events: list[str] = field(default_factory=list)


def _free_mb() -> int | None:
    if os.name != "nt":
        return None
    import ctypes

    class Status(ctypes.Structure):
        _fields_ = [
            ("dwLength", ctypes.c_ulong),
            ("dwMemoryLoad", ctypes.c_ulong),
            ("ullTotalPhys", ctypes.c_ulonglong),
            ("ullAvailPhys", ctypes.c_ulonglong),
            ("ullTotalPageFile", ctypes.c_ulonglong),
            ("ullAvailPageFile", ctypes.c_ulonglong),
            ("ullTotalVirtual", ctypes.c_ulonglong),
            ("ullAvailVirtual", ctypes.c_ulonglong),
            ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
        ]

    status = Status()
    status.dwLength = ctypes.sizeof(Status)
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status))
    return int(status.ullAvailPhys // (1024 * 1024))


def run_staged(
    staged: StagedRun,
    *,
    launcher: Launcher,
    settings: WsbSettings,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
    cancelled: Callable[[], bool] = lambda: False,
    free_mb: Callable[[], int | None] = _free_mb,
) -> SandboxRun:
    """Start, watch, always stop, then read the result as untrusted data."""
    run = SandboxRun(staged.run_id, "launch_error")
    if not launcher.available():
        run.status, run.problem = "unavailable", "Windows Sandbox is not installed"
        return run
    if launcher.any_running():
        run.status, run.problem = "busy", "another Windows Sandbox is running; not touched"
        return run
    started = clock()
    deadline = started + settings.test_timeout + settings.start_timeout
    handle: str | None = None
    try:
        handle = launcher.start(staged)
        run.events.append(f"started {handle}")
        while True:
            free = free_mb()
            if free is not None:
                run.host_min_free_mb = min(free, run.host_min_free_mb or free)
            size, files, link = output_usage(staged.output_dir)
            run.output_bytes, run.output_files = size, files
            if link:
                run.status, run.problem = "link_in_output", "guest created a link in the output"
                break
            if size > settings.output_limit_bytes or files > settings.output_file_limit:
                run.status, run.problem = "output_limit", f"{size} bytes / {files} files"
                break
            if (staged.output_dir / DONE_FILE).exists():
                run.status = "completed"
                break
            if cancelled():
                run.status, run.problem = "cancelled", "cancelled by the host"
                break
            if clock() >= deadline:
                run.status, run.problem = "host_timeout", "no result before the host deadline"
                break
            if not launcher.running(handle):
                run.status, run.problem = "invalid_result", "sandbox ended without a result"
                break
            sleep(settings.poll_interval)
    except (WsbError, OSError, subprocess.SubprocessError) as exc:
        run.status, run.problem = "launch_error", str(exc)[:400]
    finally:
        if handle is not None:
            run.stopped = _stop(launcher, handle, settings, clock, sleep, run)
        run.seconds = round(clock() - started, 1)
    if run.status == "completed":
        guest, problem = read_guest_result(
            staged.output_dir, staged.run_id, settings.result_limit_bytes
        )
        if guest is None:
            run.status, run.problem = "invalid_result", problem
        else:
            run.guest = guest
    if not run.stopped and handle is not None:
        run.events.append("WARNING: sandbox did not stop within the stop timeout")
    return run


def _stop(
    launcher: Launcher,
    handle: str,
    settings: WsbSettings,
    clock: Callable[[], float],
    sleep: Callable[[float], None],
    run: SandboxRun,
) -> bool:
    end = clock() + settings.stop_timeout
    # Give a guest that is shutting itself down a short moment, then stop it in any case.
    grace = clock() + min(20.0, settings.stop_timeout / 3)
    while clock() < grace and launcher.running(handle):
        sleep(settings.poll_interval)
    while clock() < end:
        if not launcher.running(handle):
            run.events.append("stopped")
            return True
        try:
            launcher.stop(handle)
        except (OSError, subprocess.SubprocessError) as exc:
            run.events.append(f"stop error {type(exc).__name__}")
        sleep(settings.poll_interval)
    return not launcher.running(handle)
