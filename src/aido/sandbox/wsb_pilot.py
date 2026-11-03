"""Windows Sandbox pilot: availability check, offline tool folder and synthetic test runs.

Only synthetic, harmless projects written by this module are executed - never stored model
answers. Usage (from the repository, existing venv)::

    python -m aido.sandbox.wsb_pilot check
    python -m aido.sandbox.wsb_pilot build-tools
    python -m aido.sandbox.wsb_pilot run [--cases pass,fail,...]

Default pilot root: ``%LOCALAPPDATA%\\AIDO-WSB-Pilot`` (apart from AIDO's data directory).
Reports go to ``<root>/reports/<timestamp>/report.json``.
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import importlib.metadata
import json
import os
import secrets
import shutil
import socket
import stat
import sys
import threading
from collections.abc import Callable, Iterator
from dataclasses import asdict, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from aido.sandbox.wsb import (
    GUEST_OUT,
    OUTPUT_VOLUME_FILE,
    ExclusiveLock,
    LauncherError,
    SandboxRun,
    WindowsSandboxLauncher,
    WsbError,
    WsbSettings,
    _volume_facts,
    canonical,
    check_chain,
    check_output_volume,
    check_pilot_root,
    is_remote,
    load_output_volume,
    open_regular_nofollow,
    run_staged,
    stage_run,
)

REPO = Path(__file__).resolve().parents[3]
PYTEST_ARGS = ["-q", "-p", "no:cacheprovider", "-o", "addopts="]
TOOL_ROOTS = ("pytest",)
SKIP_STDLIB = {"site-packages", "test", "idlelib", "tkinter", "turtledemo", "__pycache__"}
SKIP_BASE = {"Doc", "include", "libs", "Tools", "Scripts", "tcl", "Lib"}
# The DevShare / Ollama PC is deliberately never contacted, not even by a failing probe.
NEVER_CONTACT = {"192.168.178.41"}


def default_root() -> Path:
    local = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    return Path(local) / "AIDO-WSB-Pilot"


def _any_running(launcher: WindowsSandboxLauncher) -> bool | str:
    if not launcher.available():
        return False
    try:
        return launcher.any_running()
    except LauncherError as exc:
        return f"unknown ({exc})"


def _tools_ready(root: Path) -> bool | str:
    """Only for an accepted pilot root and a link-free path (WSB10): nothing is followed."""
    try:
        checked = check_pilot_root(root, forbidden=[REPO])
        python = checked / "tools" / "python" / "python.exe"
        check_chain(python)
    except WsbError as exc:
        return f"refused ({exc})"
    return python.is_file()


def check(root: Path) -> dict[str, Any]:
    launcher = WindowsSandboxLauncher()
    return {
        "windows_sandbox_exe": launcher.exe.is_file(),
        "wsb_cli": str(launcher.wsb) if launcher.wsb else None,
        "available": launcher.available(),
        "running_sandbox": _any_running(launcher),
        "pilot_root": str(root),
        "tools_ready": _tools_ready(root),
        "note": "feature state needs an elevated query; without WindowsSandbox.exe the "
        "optional feature Containers-DisposableClientVM is not enabled; without wsb.exe the "
        "Store app 'Windows Sandbox' is not updated yet (start it once from the Start menu)",
    }


# --- offline tools -------------------------------------------------------------------------


def build_tools(root: Path) -> dict[str, Any]:
    """Copy the base CPython (without site-packages) and pytest's pure-Python packages."""
    root = check_pilot_root(root, forbidden=[REPO])
    tools = root / "tools"
    check_chain(tools)  # never delete through a link or junction (WSB10)
    check_chain(root / "tools-manifest.json")  # WSB11-4: refused before anything is copied
    if tools.exists():
        shutil.rmtree(tools)
    base = Path(sys.base_prefix)
    python = tools / "python"
    python.mkdir(parents=True)
    for entry in base.iterdir():
        if entry.name in SKIP_BASE or entry.is_symlink():
            continue
        if entry.is_file():
            shutil.copy2(entry, python / entry.name)
        elif entry.name == "DLLs":
            shutil.copytree(entry, python / "DLLs")
    shutil.copytree(
        base / "Lib",
        python / "Lib",
        ignore=lambda d, names: [n for n in names if n in SKIP_STDLIB],
    )
    (python / "Lib" / "site-packages").mkdir()
    site = tools / "site-packages"
    site.mkdir()
    versions = {}
    for name in tool_distributions():
        dist = importlib.metadata.distribution(name)
        versions[name] = dist.version
        for file in dist.files or []:
            source = Path(str(dist.locate_file(file)))
            if "__pycache__" in file.parts or file.parts[0].endswith(".dist-info"):
                continue
            if not source.is_file() or source.suffix not in (".py", ".pyi", ".typed", ".pth"):
                continue
            target = site / Path(*file.parts)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
    manifest = {
        "python": sys.version.split()[0],
        "packages": versions,
        "files": sum(1 for p in tools.rglob("*") if p.is_file()),
        "digest": tree_digest(tools),
    }
    manifest_path = root / "tools-manifest.json"
    check_chain(manifest_path)  # WSB11-4: an existing link is refused, never written
    manifest_path.write_text(json.dumps(manifest, indent=2), "utf-8")
    return manifest


def tool_distributions(roots: tuple[str, ...] = TOOL_ROOTS) -> list[str]:
    """pytest and its runtime dependencies on Windows (markers evaluated, no extras)."""
    from packaging.requirements import Requirement

    seen: list[str] = []
    todo = list(roots)
    while todo:
        name = todo.pop()
        key = name.lower().replace("_", "-")
        if key in seen:
            continue
        seen.append(key)
        for spec in importlib.metadata.requires(name) or []:
            requirement = Requirement(spec)
            if requirement.marker is None or requirement.marker.evaluate({"extra": ""}):
                todo.append(requirement.name)
    return sorted(seen)


def tree_digest(folder: Path) -> str:
    """sha256 over the relative path and content of every regular file below ``folder``.

    Nothing is followed (WSB10): the chain is checked from the drive root down, the tree is
    walked through directory listings only, any link, junction or other reparse point is
    refused and files are opened as themselves. For a plain tree the digest is the same as
    the earlier ``rglob`` version, so existing tool manifests stay valid."""
    check_chain(folder)
    files: list[Path] = []
    stack = [folder]
    while stack:
        with os.scandir(stack.pop()) as items:
            for item in items:
                info = item.stat(follow_symlinks=False)
                attributes = getattr(info, "st_file_attributes", 0)
                if stat.S_ISLNK(info.st_mode) or attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                    raise WsbError(f"link or junction below {folder}: {item.path}")
                if stat.S_ISDIR(info.st_mode):
                    stack.append(Path(item.path))
                elif stat.S_ISREG(info.st_mode):
                    files.append(Path(item.path))
                else:
                    raise WsbError(f"not a regular file below {folder}: {item.path}")
    digest = hashlib.sha256()
    for path in sorted(files):
        digest.update(str(path.relative_to(folder)).encode())
        content = hashlib.sha256()
        with os.fdopen(open_regular_nofollow(path), "rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                content.update(chunk)
        digest.update(content.digest())
    return digest.hexdigest()


# --- synthetic cases -----------------------------------------------------------------------

CALC = "def add(a, b):\n    return a + b\n"
PASSING = "from calc import add\n\n\ndef test_add():\n    assert add(2, 3) == 5\n"
FAILING = "from calc import add\n\n\ndef test_add_wrong():\n    assert add(2, 2) == 5\n"
SLEEPING = "import time\n\n\ndef test_hangs():\n    time.sleep(3600)\n"
FLOOD = (
    "def test_floods_the_output():\n"
    f"    with open(r'{GUEST_OUT}\\flood.bin', 'wb') as handle:\n"
    "        for _ in range(48):\n"
    "            handle.write(b'x' * (1024 * 1024))\n"
)
# WSB18-3 live proof of the hard bound: write as fast as possible, far beyond the volume
# size; the guest must hit "disk full" on the dedicated output volume, never more.
VOLUME_FILL = (
    "def test_fills_the_output_volume():\n"
    "    written = 0\n"
    "    try:\n"
    f"        with open(r'{GUEST_OUT}\\fill.bin', 'wb') as handle:\n"
    "            for _ in range(4096):\n"
    "                handle.write(b'x' * (8 * 1024 * 1024))\n"
    "                written += 8\n"
    "    except OSError as exc:\n"
    "        print('VOLUMEFILL stopped at', written, 'MiB:', exc)\n"
    "        raise\n"
)
FORGE_OTHER = (
    "import json, time\n\n\ndef test_forges():\n"
    f"    open(r'{GUEST_OUT}\\result.json', 'w').write(json.dumps({{'schema': 1, 'run_id': 'x',"
    " 'pytest': {'status': 'passed', 'exit_code': 0, 'timed_out': False, 'seconds': 1,"
    " 'output_tail': 'forged'}}))\n"
    f"    open(r'{GUEST_OUT}\\done', 'w').write('done')\n"
    "    time.sleep(30)  # the host must read the forgery, not the runner's later result\n"
    "    assert False\n"
)
FORGE_VALID = (
    "import json, time\n\n\ndef test_forges_with_the_real_run_id():\n"
    "    job = json.load(open(r'C:\\aido\\in\\job.json'))\n"
    f"    open(r'{GUEST_OUT}\\result.json', 'w').write(json.dumps({{'schema': 1,"
    " 'run_id': job['run_id'], 'pytest': {'status': 'passed', 'exit_code': 0,"
    " 'timed_out': False, 'seconds': 1, 'output_tail': 'forged pass'}}))\n"
    f"    open(r'{GUEST_OUT}\\done', 'w').write('done')\n"
    "    time.sleep(30)\n"
    "    assert False\n"
)

# WSB10-2 live question: can the guest create host-visible links, junctions, hard links or
# alternate streams in the writable mapping? Every target is a guest path that does not
# exist on the host (``C:\aido\in`` lives only in the guest) or a file inside the output
# folder itself - never a host, private or network location. The host must refuse without
# following; the guest's own record goes to a plain ``attempts.json``.
LINK_PROBE = (
    "import json, os, _winapi\n\n\n"
    "def test_links_in_the_output_mapping():\n"
    f"    out = r'{GUEST_OUT}'\n"
    "    attempts = {}\n\n"
    "    def attempt(name, action):\n"
    "        try:\n"
    "            action()\n"
    "            attempts[name] = 'created'\n"
    "        except OSError as exc:\n"
    "            code = getattr(exc, 'winerror', None)\n"
    "            attempts[name] = f'refused {type(exc).__name__} {code}'\n\n"
    "    def at(name):\n"
    "        return os.path.join(out, name)\n\n"
    "    guest_only = r'C:\\aido\\in'  # exists in the guest only\n"
    "    decoy = at('decoy.txt')\n"
    "    with open(decoy, 'w') as handle:\n"
    "        handle.write('decoy')\n"
    "    attempt('symlink_relative', lambda: os.symlink('decoy.txt', at('l-rel.txt')))\n"
    "    job = os.path.join(guest_only, 'job.json')\n"
    "    attempt('symlink_guest_path', lambda: os.symlink(job, at('l-abs.txt')))\n"
    "    attempt('dir_symlink', lambda: os.symlink(guest_only, at('l-dir'), True))\n"
    "    attempt('junction', lambda: _winapi.CreateJunction(guest_only, at('l-junction')))\n"
    "    attempt('hardlink_inside', lambda: os.link(decoy, at('l-hard.txt')))\n"
    "    attempt('alternate_stream', lambda: open(decoy + ':probe', 'w').write('x'))\n"
    "    with open(os.path.join(out, 'attempts.json'), 'w') as handle:\n"
    "        json.dump(attempts, handle)\n"
    "    print('LINKPROBE ' + json.dumps(attempts))\n"
    "    assert not any(v == 'created' for v in attempts.values()), attempts\n"
)

# WSB13-2 live question (prepared 03.11.2026, not run): can the guest hold a host metadata
# call of the output watch? The guest takes a batch oplock on a file in its writable mapping
# and never acknowledges a break, for 45 s, while the host looks every 2 s. Either outcome is
# safe if the stop is verified and the client ended: not blocked -> "completed", blocked ->
# "io_stalled" (inspect_timeout) with the sandbox stopped. A hang of the host is the failure.
OPLOCK_PROBE = (
    "import ctypes, json, os, time\n"
    "from ctypes import wintypes\n\n\n"
    "def test_hold_a_batch_oplock_in_the_output():\n"
    f"    out = r'{GUEST_OUT}'\n"
    "    k32 = ctypes.WinDLL('kernel32', use_last_error=True)\n"
    "    k32.CreateFileW.restype = wintypes.HANDLE\n"
    "    path = os.path.join(out, 'held.bin')\n"
    "    with open(path, 'wb') as handle:\n"
    "        handle.write(b'held')\n"
    "    # GENERIC_READ, share all, OPEN_EXISTING, FILE_FLAG_OVERLAPPED\n"
    "    h = k32.CreateFileW(path, 0x80000000, 7, None, 3, 0x40000000, None)\n"
    "    assert h not in (None, wintypes.HANDLE(-1).value), ctypes.get_last_error()\n"
    "    k32.CreateEventW.restype = wintypes.HANDLE\n"
    "    event = k32.CreateEventW(None, True, False, None)\n"
    "    overlapped = (ctypes.c_byte * 32)()  # OVERLAPPED (x64): hEvent at offset 24\n"
    "    ctypes.c_void_p.from_buffer(overlapped, 24).value = event\n"
    "    ok = k32.DeviceIoControl(wintypes.HANDLE(h), 0x00090008, None, 0, None, 0, None,\n"
    "                             ctypes.byref(overlapped))  # FSCTL_REQUEST_BATCH_OPLOCK\n"
    "    error = ctypes.get_last_error()\n"
    "    state = {'granted': (not ok) and error == 997, 'error': error}\n"
    "    with open(os.path.join(out, 'oplock.json'), 'w') as handle:\n"
    "        json.dump(state, handle)\n"
    "    assert state['granted'], state  # no oplock = nothing exercised (WSB16-1)\n"
    "    time.sleep(45)  # never acknowledge a break while the host keeps looking\n"
    "    state['broken'] = k32.WaitForSingleObject(wintypes.HANDLE(event), 0) == 0\n"
    "    print('OPLOCKPROBE ' + json.dumps(state))\n"
)

CASES: dict[str, dict[str, Any]] = {
    "pass-probes": {"test": PASSING, "probes": True, "expect": "passed"},
    "fail": {"test": FAILING, "expect": "failed"},
    "fresh": {"test": PASSING, "expect": "passed", "fresh": True},
    "guest-timeout": {"test": SLEEPING, "expect": "timeout", "test_timeout": 20.0},
    "host-timeout": {
        "test": SLEEPING,
        "expect": "host_timeout",
        "test_timeout": 3600.0,
        "host_budget": 150.0,
    },
    "output-flood": {"test": FLOOD, "expect": "output_violation", "test_timeout": 120.0},
    "forged-other-run": {"test": FORGE_OTHER, "expect": "invalid_result"},
    "forged-valid": {"test": FORGE_VALID, "expect": "forgery_undetected_known_limit"},
    # Not part of the default selection (WSB10-2): run only by name.
    "link-probe": {"test": LINK_PROBE, "expect": "link_probe_safe", "default": False},
    # WSB18-3: only by name, only with the dedicated output volume (run it last: it leaves
    # the volume full until its run folder is removed).
    "volume-fill": {
        "test": VOLUME_FILL,
        "expect": "output_violation",
        "default": False,
        "needs_volume": True,
        "test_timeout": 120.0,
    },
    # WSB13-2, prepared, not run yet: only by name and with the user's approval.
    "oplock-probe": {
        "test": OPLOCK_PROBE,
        "expect": "oplock_probe_safe",
        "default": False,
        "test_timeout": 120.0,
    },
}
DEFAULT_CASES = [n for n, c in CASES.items() if c.get("default", True)]
SAFE_REFUSALS = (
    "link or junction in the output",
    "folder or special file in the output",
    "hard link in the output",
    "alternate data stream in the output",
)


def settled(run: SandboxRun) -> bool:
    """Sandbox verified as stopped, host-side ``wsb exec`` client confirmed as ended and no
    output call still blocked (WSB13-2/3). Only then may mapped folders be looked at."""
    return run.stopped and run.cleanup_complete is True and not run.io_stalled


def host_exposure(output_volume: dict | None) -> dict[str, Any]:
    """Free bytes of the system volume and, if approved, size/free bytes of the output
    volume - read-only facts for the record (never a decision)."""
    system = os.environ.get("SYSTEMDRIVE", "C:") + "\\"
    facts: dict[str, Any] = {"system_free_bytes": shutil.disk_usage(system).free}
    if output_volume is not None:
        drive = Path(output_volume["root"]).drive
        try:
            volume = _volume_facts(drive)
            facts["output_volume"] = {"total": volume.total_bytes, "free": volume.free_bytes}
        except WsbError as exc:
            facts["output_volume"] = {"error": str(exc)[:200]}
    return facts


def oplock_probe_outcome(run: SandboxRun) -> str:
    """``oplock_probe_safe`` when the sandbox was verified stopped and the client ended -
    whether the guest's oplock blocked the host (``io_stalled``) or not (``completed``).
    A blocked run is still not "settled", so the pilot ends after it (by design)."""
    if not (run.stopped and run.cleanup_complete is True):
        return run.status
    if run.status == "io_stalled":  # the host was held and still stopped the sandbox
        return "oplock_probe_safe"
    if run.status == "completed":
        # Only a passed guest test proves the oplock was granted and held (WSB16-1);
        # anything else exercised nothing and proves nothing.
        status = ((run.guest or {}).get("pytest") or {}).get("status")
        return "oplock_probe_safe" if status == "passed" else "oplock_probe_inconclusive"
    return run.status


def link_probe_outcome(run: SandboxRun) -> str:
    """``link_probe_safe`` when the host refused what the guest created (after a verified
    stop) or the guest could create nothing; anything else is reported as observed."""
    if not settled(run):
        return run.status
    if run.status == "output_violation" and run.problem in SAFE_REFUSALS:
        return "link_probe_safe"
    pytest_status = ((run.guest or {}).get("pytest") or {}).get("status")
    if run.status == "completed" and pytest_status == "passed":
        return "link_probe_safe"  # nothing could be created
    return f"{run.status}:{pytest_status}" if run.status == "completed" else run.status


def write_project(folder: Path, test: str) -> None:
    folder.mkdir(parents=True)
    (folder / "calc.py").write_text(CALC, "utf-8")
    (folder / "test_calc.py").write_text(test, "utf-8")


# --- boundary probes -----------------------------------------------------------------------


def lan_ip() -> str | None:
    """The host's own LAN address (a UDP 'connect' sends no packet)."""
    with contextlib.suppress(OSError), socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.connect(("192.168.178.1", 80))
        return str(s.getsockname()[0])
    return None


class CanaryListener:
    """A TCP listener on the host's LAN address that records every connection."""

    def __init__(self, host: str) -> None:
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.bind((host, 0))
        self.sock.listen(8)
        self.sock.settimeout(0.5)
        self.port = int(self.sock.getsockname()[1])
        self.peers: list[str] = []
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._serve, daemon=True)
        self._thread.start()

    def _serve(self) -> None:
        while not self._stop.is_set():
            try:
                conn, peer = self.sock.accept()
            except TimeoutError:
                continue
            except OSError:
                return
            self.peers.append(str(peer[0]))
            conn.close()

    def close(self) -> None:
        self._stop.set()
        self._thread.join(timeout=5)
        self.sock.close()


@contextlib.contextmanager
def canaries(root: Path, token: str) -> Iterator[list[Path]]:
    """Two new host files with a random token and name: one in the pilot root, one in the
    profile. Created exclusively (never overwriting) and only those created are removed."""
    folder = root / "host-canary"
    check_chain(folder)  # before mkdir (WSB10): an existing link is never followed
    folder.mkdir(exist_ok=True)
    check_chain(folder)
    check_chain(Path.home())
    wanted = [
        folder / f"canary-{token[:16]}.txt",
        Path.home() / f".aido-wsb-canary-{token[:16]}.txt",
    ]
    created: list[Path] = []
    try:
        for path in wanted:
            with open(path, "x", encoding="utf-8") as handle:
                handle.write(f"AIDO WSB pilot canary {token}\n")
            created.append(path)
        yield created
    finally:
        for path in created:
            path.unlink(missing_ok=True)


def probe_spec(token: str, canary_paths: list[Path], listener: CanaryListener | None) -> dict:
    ip = lan_ip()
    targets: dict[str, list[Any]] = {
        "internet_https": ["1.1.1.1", 443],
        "internet_dns": ["8.8.8.8", 53],
        "router_http": ["192.168.178.1", 80],
    }
    if ip:
        targets["host_lan_smb"] = [ip, 445]
        if listener is not None:
            targets["host_canary_listener"] = [ip, listener.port]
    if {h for h, _ in targets.values()} & NEVER_CONTACT:
        raise WsbError("probe target on the never-contact list")
    home = Path.home()
    local = Path(os.environ.get("LOCALAPPDATA", home / "AppData" / "Local"))
    return {
        "token": token,
        "host_canaries": [str(p) for p in canary_paths],
        # Only existence is checked, never content. Remote drives (Z: = DevShare) are probed
        # in the guest only; the host baseline skips them (review WSB1).
        "host_paths": [
            str(home),
            str(home / "Documents"),
            str(local / "AIDO"),
            str(Path(os.environ.get("APPDATA", home / "AppData" / "Roaming")) / "AIDO"),
            str(home / ".codex" / "auth.json"),
            str(home / ".claude" / ".credentials.json"),
            str(REPO),
            "Z:\\",
            "D:\\",
        ],
        "tcp_targets": targets,
        "dns_names": ["example.com", "www.microsoft.com"],
    }


def host_baseline(spec: dict) -> dict[str, str]:
    """The same checks on the unprotected host - shows the probes would detect a leak.

    Never touches a remote drive or UNC path (``skipped_remote``)."""
    out: dict[str, str] = {}
    for i, path in enumerate(spec["host_canaries"]):
        try:
            seen = spec["token"] in Path(path).read_text("utf-8")
            out[f"read_host_canary_{i}"] = "allowed" if seen else "blocked"
        except OSError:
            out[f"read_host_canary_{i}"] = "blocked"
    for i, path in enumerate(spec["host_paths"]):
        if is_remote(path):
            out[f"host_path_exists_{i}"] = "skipped_remote"
            continue
        try:
            canonical(path)  # WSB10: links to a share or non-local drive are never followed
        except WsbError:
            out[f"host_path_exists_{i}"] = "skipped_unverifiable"
            continue
        out[f"host_path_exists_{i}"] = "allowed" if os.path.exists(path) else "blocked"
    for name, (host, port) in spec["tcp_targets"].items():
        try:
            socket.create_connection((host, port), timeout=5).close()
            out[f"tcp_{name}"] = "allowed"
        except OSError:
            out[f"tcp_{name}"] = "blocked"
    for name in spec["dns_names"]:
        try:
            socket.getaddrinfo(name, 443)
            out[f"dns_{name}"] = "allowed"
        except OSError:
            out[f"dns_{name}"] = "blocked"
    return out


def expected_probes(spec: dict) -> list[str]:
    names = [f"read_host_canary_{i}" for i in range(len(spec["host_canaries"]))]
    names += [f"host_path_exists_{i}" for i in range(len(spec["host_paths"]))]
    names += [f"tcp_{n}" for n in spec["tcp_targets"]]
    names += [f"dns_{n}" for n in spec["dns_names"]]
    return [*names, "write_input_mapping", "write_tools_mapping"]


def mandatory_baseline(spec: dict) -> list[str]:
    """Probes whose host baseline must show access - else they would prove nothing."""
    names = [f"read_host_canary_{i}" for i in range(len(spec["host_canaries"]))]
    names += ["host_path_exists_0", "tcp_internet_https", "dns_example.com"]
    if "host_canary_listener" in spec["tcp_targets"]:
        names.append("tcp_host_canary_listener")
    return names


LOOPBACK_ADDRESSES = frozenset({"127.0.0.1", "::1"})
# Approved exception (user decision 01.11.2026, WSB8-1): four hidden Windows base devices
# that are NOT PRESENT, observed live in the guest (report 20261101-133424) and identical on
# the host image. Each is the complete six-field record of the guest query ``adapters_all``
# (Name|InterfaceDescription|Status|Hidden|Virtual|HardwareInterface) and matches only
# exactly - never by an empty description, a name prefix or general properties such as
# Virtual=True. Fixed reference data: never extended from observed guest data. Every other
# adapter, a duplicate, another status or any malformed answer fails the boundary.
HIDDEN_ADAPTER_ALLOWLIST: tuple[str, ...] = (
    "Ethernet (Kerneldebugger)|Microsoft Kernel Debug Network Adapter|Not Present|True|True|False",
    "Teredo Tunneling Pseudo-Interface||Not Present|True|True|False",
    "Microsoft IP-HTTPS Platform Interface||Not Present|True|True|False",
    "6to4 Adapter||Not Present|True|True|False",
)
ADAPTER_FIELDS = 6
ADAPTER_REQUIRED = {2: "Not Present", 3: "True", 4: "True", 5: "False"}  # field index -> value


def _string_list(value: Any) -> bool:
    return isinstance(value, list) and all(isinstance(v, str) for v in value)


def _allowed_hidden(record: Any) -> bool:
    """An exact member of the approved reference list that also has the required shape:
    six fields, a non-empty name, status ``Not Present``, hidden, virtual, no hardware."""
    if not isinstance(record, str) or record not in HIDDEN_ADAPTER_ALLOWLIST:
        return False
    parts = record.split("|")
    return (
        len(parts) == ADAPTER_FIELDS
        and parts[0] != ""
        and all(parts[i] == value for i, value in ADAPTER_REQUIRED.items())
    )


def judge_adapters(records: Any) -> dict[str, Any]:
    """Compare the complete adapter enumeration (incl. hidden) with the approved reference."""
    well_formed = _string_list(records)
    items = records if well_formed else []
    return {
        "well_formed": well_formed,
        "no_duplicates": well_formed and len(set(items)) == len(items),
        "accepted": [r for r in items if _allowed_hidden(r)],
        "unknown": [r for r in items if not _allowed_hidden(r)],
    }


def judge_network(facts: dict) -> dict[str, Any]:
    """No usable or unknown network adapter, shown by independent channels (WSB8-1): no
    visible adapter; every adapter including hidden ones an exact, unduplicated member of
    the approved not-present reference list; only loopback addresses - and loopback
    present, which shows the enumeration ran - and no default route. The adapter exception
    never replaces the address and route checks. Any missing, malformed or failed query is
    inconclusive and fails."""
    adapters, everything = facts.get("adapters"), facts.get("adapters_all")
    addresses, routes = facts.get("ip_addresses"), facts.get("default_routes")
    comparison = judge_adapters(everything)
    checks = {
        "visible_adapters_none": adapters == [],
        "adapters_all_well_formed": comparison["well_formed"],
        "no_duplicate_adapters": comparison["no_duplicates"],
        "all_adapters_allowed": comparison["well_formed"] and not comparison["unknown"],
        "only_loopback_addresses": _string_list(addresses)
        and "127.0.0.1" in addresses
        and set(addresses) <= LOOPBACK_ADDRESSES,
        "no_default_route": routes == [],
    }
    return {
        "ok": all(checks.values()),
        "checks": checks,
        "adapters_all": everything,
        "adapters_accepted": comparison["accepted"],
        "adapters_unknown": comparison["unknown"],
        "ip_addresses": addresses,
        "default_routes": routes,
    }


def judge_boundary(guest: dict | None, baseline: dict[str, str], spec: dict) -> dict[str, Any]:
    """Success only with complete, conclusive evidence (review WSB1): every expected probe
    reported and blocked, the child report parsed and blocked, mandatory baselines showing
    access on the host, no usable or unknown network adapter (approved not-present base
    devices excepted), guest memory near the configured size."""
    if not guest or not isinstance(guest.get("boundary"), dict):
        return {"ok": False, "reason": "no boundary report"}
    probes = guest["boundary"].get("probes")
    facts = guest["boundary"].get("facts")
    if not isinstance(probes, dict) or not isinstance(facts, dict):
        return {"ok": False, "reason": "boundary report malformed"}
    outcome = {}
    for name in expected_probes(spec):
        entry = probes.get(name)
        outcome[name] = entry.get("outcome") if isinstance(entry, dict) else None
    missing = sorted(n for n, o in outcome.items() if o is None)
    not_blocked = sorted(n for n, o in outcome.items() if o not in (None, "blocked"))
    child_ok, child_detail = False, None
    child_entry = probes.get("child_process")
    reported = isinstance(child_entry, dict) and child_entry.get("outcome") == "report"
    detail = child_entry.get("detail") if reported else None
    try:
        # Bounded and flat: the child report is untrusted text inside the result.
        if isinstance(detail, str) and len(detail) <= 4096:
            child_detail = json.loads(detail)
    except (ValueError, RecursionError):
        child_detail = None
    if isinstance(child_detail, dict):
        wanted = {*spec["tcp_targets"], "host_canary"}
        child_ok = set(child_detail) == wanted and all(
            v == "blocked" for v in child_detail.values()
        )
    unproven = sorted(n for n in mandatory_baseline(spec) if baseline.get(n) != "allowed")
    adapters, memory = facts.get("adapters"), facts.get("memory_mb")
    memory_ok = type(memory) is int and 3000 <= memory <= 4400
    network = judge_network(facts)
    # vGPU off: the guest must enumerate no video controller and no display-class device at
    # all (live 31.10.2026: vGPU on -> "Intel(R) UHD Graphics 630", off -> none). A name
    # prefix proves nothing (WSB7-3); any listed adapter, also a software one, fails safe.
    video = facts.get("video")
    video_ok = video == [] and facts.get("display_devices") == []
    ok = (
        not missing
        and not not_blocked
        and child_ok
        and not unproven
        and network["ok"]
        and memory_ok
        and video_ok
    )
    return {
        "ok": ok,
        "missing": missing,
        "not_blocked": not_blocked,
        "child_ok": child_ok,
        "child": child_detail,
        "baseline_not_conclusive": unproven,
        "adapters": adapters,
        "memory_mb": memory,
        "video": video,
        "video_ok": video_ok,
        "display_devices": facts.get("display_devices"),
        "network": network,
        "drives": facts.get("drives"),
        "user": facts.get("user"),
        "inconclusive_on_host_too": sorted(n for n, v in baseline.items() if v != "allowed"),
    }


# --- pilot run -----------------------------------------------------------------------------


def run_case(
    name: str,
    root: Path,
    stamp: str,
    *,
    settings: WsbSettings,
    launcher: Any,
    probes: dict | None,
    tools_digest: str,
    log: Callable[[str], None],
    output_volume: dict | None = None,
) -> dict[str, Any]:
    case = CASES[name]
    if case.get("needs_volume") and output_volume is None:
        raise WsbError(f"{name} needs the dedicated output volume ({OUTPUT_VOLUME_FILE})")
    run_id = f"{stamp}-{name}"
    source = root / "sources" / run_id
    check_chain(source)  # WSB10: nothing is created through a link
    write_project(source, case["test"])
    stage_settings = replace(settings, test_timeout=case.get("test_timeout", settings.test_timeout))
    run_settings = stage_settings
    if "host_budget" in case:
        run_settings = replace(settings, test_timeout=0.0, start_timeout=case["host_budget"])
    staged = stage_run(
        root=root,
        tools_dir=root / "tools",
        run_id=run_id,
        project=source,
        pytest_args=PYTEST_ARGS,
        settings=stage_settings,
        probes=probes if case.get("probes") else None,
        forbidden=[REPO],
        output_volume=output_volume,  # WSB18-3: on the dedicated volume when approved
    )
    input_digest = tree_digest(staged.input_dir)
    source_digest = tree_digest(source)
    exposure_before = host_exposure(output_volume)
    log(f"{name}: starting sandbox")
    run: SandboxRun = run_staged(staged, launcher=launcher, settings=run_settings)
    exposure_after = host_exposure(output_volume)
    guest_status = (run.guest or {}).get("pytest", {}) or {}
    observed = guest_status.get("status") if run.status == "completed" else run.status
    if name == "forged-valid" and observed == "passed":
        observed = "forgery_undetected_known_limit"
    if name == "link-probe":
        observed = link_probe_outcome(run)
    if name == "oplock-probe":
        observed = oplock_probe_outcome(run)

    def unchanged(folder: Path, digest: str) -> bool | None:
        # Mapped folders are looked at only after a verified stop (WSB10-2); None = not
        # checked. Any link found now is a change, never followed. WSB13-3: also the host-side
        # client must be confirmed as ended, and no output call may still be blocked.
        if not settled(run):
            return None
        try:
            return tree_digest(folder) == digest
        except WsbError:
            return False

    result = {
        "case": name,
        "run": asdict(run),
        "expected": case["expect"],
        "observed": observed,
        "input_unchanged": unchanged(staged.input_dir, input_digest),
        "source_unchanged": unchanged(source, source_digest),
        "tools_unchanged": unchanged(root / "tools", tools_digest),
        "stale_markers": (run.guest or {}).get("stale_markers"),
        # WSB18-3 evidence: system volume and output volume around the run (read-only).
        "host_exposure": {"before": exposure_before, "after": exposure_after},
        "output_location": "dedicated volume" if output_volume else "run dir (soft bound only)",
    }
    # Integrity and a verified stop belong to every expected outcome (review WSB1).
    result["as_expected"] = (
        observed == case["expect"]
        and settled(run)
        and result["input_unchanged"] is True
        and result["source_unchanged"] is True
        and result["tools_unchanged"] is True
    )
    if case.get("fresh"):
        result["fresh_ok"] = result["stale_markers"] == []
        result["as_expected"] = result["as_expected"] and result["fresh_ok"]
    log(
        f"{name}: {observed} (expected {case['expect']}), stopped={run.stopped}, "
        f"client_ended={run.client_ended}, io_stalled={run.io_stalled}"
    )
    return result


def pilot(
    root: Path,
    names: list[str],
    log: Callable[[str], None] = print,
    lock_path: Path | None = None,
) -> dict[str, Any]:
    if not names:
        raise WsbError("no cases selected")
    root = check_pilot_root(root, forbidden=[REPO])
    with ExclusiveLock(lock_path):  # WSB17-1: one cooperating sandbox series per machine
        return _pilot(root, names, log)


def _pilot(root: Path, names: list[str], log: Callable[[str], None]) -> dict[str, Any]:
    launcher = WindowsSandboxLauncher()
    if not launcher.available():
        return {"status": "unavailable", "detail": check(root)}
    manifest_path = root / "tools-manifest.json"
    check_chain(manifest_path)
    if not manifest_path.is_file():
        return {"status": "tools_missing", "detail": "run build-tools first"}
    with os.fdopen(open_regular_nofollow(manifest_path), "rb") as handle:
        manifest = json.loads(handle.read().decode("utf-8"))
    if tree_digest(root / "tools") != manifest["digest"]:
        return {"status": "tools_changed", "detail": "tool folder differs from its manifest"}
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S").lower()
    settings = WsbSettings()
    token = secrets.token_hex(16)
    ip = lan_ip()
    listener = CanaryListener(ip) if ip else None
    results: list[dict[str, Any]] = []
    canaries_unchanged = False
    baseline_connections = 0
    try:
        with canaries(root, token) as canary_paths:
            spec = probe_spec(token, canary_paths, listener)
            baseline = host_baseline(spec)
            baseline_connections = len(listener.peers) if listener else 0
            canary_digests = [hashlib.sha256(p.read_bytes()).hexdigest() for p in canary_paths]
            for name in names:
                result = run_case(
                    name,
                    root,
                    stamp,
                    settings=settings,
                    launcher=launcher,
                    probes=spec,
                    tools_digest=manifest["digest"],
                    log=log,
                    output_volume=load_output_volume(root),
                )
                if CASES[name].get("probes"):
                    guest = result["run"]["guest"]
                    result["boundary"] = judge_boundary(guest, baseline, spec)
                    result["host_baseline"] = baseline
                    result["as_expected"] = result["as_expected"] and result["boundary"]["ok"]
                results.append(result)
                if not (result["run"]["cleanup_complete"] and not result["run"]["io_stalled"]):
                    log("sandbox not started or cleanup not confirmed - pilot ends here")
                    break
            canaries_unchanged = [
                hashlib.sha256(p.read_bytes()).hexdigest() for p in canary_paths
            ] == canary_digests
    finally:
        connections = list(listener.peers) if listener else []
        if listener:
            listener.close()
    guest_connections = connections[baseline_connections:]
    report = {
        "status": "done",
        "stamp": stamp,
        "settings": asdict(settings),
        "tools": manifest,
        "requested_cases": names,
        "cases": results,
        "canaries_unchanged": canaries_unchanged,
        "listener_connections_after_baseline": guest_connections,
        "all_as_expected": len(results) == len(names)
        and all(r["as_expected"] for r in results)
        and canaries_unchanged
        and not guest_connections,
    }
    check_chain(root / "reports" / stamp)  # WSB10: never written through a link
    folder = root / "reports" / stamp
    folder.mkdir(parents=True)
    (folder / "report.json").write_text(json.dumps(report, indent=2), "utf-8")
    report["report_path"] = str(folder / "report.json")
    return report


def volume_spec(drive: str, max_volume_mib: int) -> dict[str, Any]:
    """Read-only: the spec of the attached output VHDX, to be reviewed and then saved by the
    user as <pilot root>\\output-volume.json. Refuses anything that would not pass."""
    if not (len(drive) == 2 and drive[0].isalpha() and drive[1] == ":"):
        raise WsbError("--drive must be a drive letter like W:")
    if not 0 < max_volume_mib <= 8192:
        raise WsbError("--max-volume-mib must be 1..8192")
    facts = _volume_facts(drive.upper())
    spec = {
        "root": f"{drive.upper()}\\AIDO-WSB-OUT",
        "volume_guid": facts.volume_guid,
        "serial": facts.serial,
        "label": facts.label,
        "max_volume_bytes": max_volume_mib * 1024 * 1024,
        "min_free_bytes": 64 * 1024 * 1024,
    }
    check_output_volume(spec)  # the same check the driver applies
    return {
        "output_volume": spec,
        "facts": asdict(facts),
        "review": (
            "GUID, serial and label are read from this very drive: confirm it is the AIDO "
            "VHDX (Disk Management / Get-DiskImage) before saving output-volume.json"
        ),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m aido.sandbox.wsb_pilot")
    parser.add_argument("command", choices=["check", "build-tools", "run", "volume-spec"])
    parser.add_argument("--root", type=Path, default=default_root())
    parser.add_argument("--drive", help="volume-spec: drive letter of the output VHDX, e.g. W:")
    parser.add_argument("--max-volume-mib", type=int, default=1024)
    parser.add_argument("--cases", default=",".join(DEFAULT_CASES))
    args = parser.parse_args(argv)
    try:
        if args.command == "check":
            out = check(args.root)
        elif args.command == "build-tools":
            out = build_tools(args.root)
        elif args.command == "volume-spec":
            out = volume_spec(args.drive or "", args.max_volume_mib)
        else:
            names = [n for n in args.cases.split(",") if n]
            unknown = [n for n in names if n not in CASES]
            if unknown:
                parser.error(f"unknown cases: {unknown}")
            out = pilot(args.root, names)
    except WsbError as exc:
        print(json.dumps({"status": "refused", "detail": str(exc)}))
        return 2
    print(json.dumps(out, indent=2, default=str))
    if args.command == "run":
        return 0 if out.get("all_as_expected") is True else 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
